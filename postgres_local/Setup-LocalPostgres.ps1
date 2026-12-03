#requires -Version 5.1
<#
.SYNOPSIS
Prepares a local (installed, not Docker) PostgreSQL for Oracle Sentinel: role, database, pgvector when available,
every application table, and the APP_DB_* settings in .env.

.EXAMPLE
.\postgres_local\Setup-LocalPostgres.ps1 -CheckOnly
.EXAMPLE
.\postgres_local\Setup-LocalPostgres.ps1 -GeneratePassword
.EXAMPLE
.\postgres_local\Setup-LocalPostgres.ps1 -DbHost dbserver01 -Port 5433 -Database sentinel -AppUser sentinel_app
.EXAMPLE
.\postgres_local\Setup-LocalPostgres.ps1 -ExportSql .\sentinel_schema.sql
.EXAMPLE
.\postgres_local\Setup-LocalPostgres.ps1 -EnableVectors

.DESCRIPTION
Run from the project root or this folder. Steps:
 1. Find psql.exe (-PsqlPath, PATH, or the newest C:\Program Files\PostgreSQL\<n>\bin).
 2. Read values from parameters, else the root .env APP_DB_* keys, else defaults.
 3. Ask for the PostgreSQL superuser password (hidden). It is given to psql through PGPASSWORD for the child
    process only, and is never printed or saved.
 4. Check the server (version 13 or later) and whether pgvector is available.
 5. Create the application role (LOGIN, no superuser, no CREATEDB, no CREATEROLE) when it is missing.
 6. Create the application database, owned by that role, when it is missing.
 7. Create the vector extension when pgvector is available (unless -NoVectors); otherwise APP_DB_VECTORS=off.
 8. Create every table with the app's own migrations (alembic upgrade head) as the application role.
 9. Write APP_DB_LOC_POSTGRES=local and the APP_DB_* keys to .env (password encrypted with SECRET_KEY; the old
    file is kept as .env.bak-<time>). -EnvFile chooses another file (settings are also read from it); -NoEnv skips writing.
10. Verify: version, pgvector, schema version and table count.

The script never drops, empties or overwrites a database, a role's password (unless -ResetPassword) or a table.
For an unattended run, the passwords may be given in the environment variables SENTINEL_PG_SUPERUSER_PASSWORD and
SENTINEL_APP_DB_PASSWORD instead of the hidden prompts; clear them afterwards.
SQL is sent to psql on standard input, so no password appears on a command line.
#>
[CmdletBinding()]
param(
    [string]$PsqlPath,
    [string]$DbHost,
    [int]$Port = 0,
    [string]$Database,
    [string]$AppUser,
    [string]$SuperUser = 'postgres',
    [switch]$GeneratePassword,
    [switch]$ResetPassword,
    [switch]$NoVectors,
    [switch]$EnableVectors,
    [switch]$CheckOnly,
    [string]$ExportSql,
    [string]$EnvFile,
    [switch]$NoEnv,
    [switch]$AllowPlainPassword
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

$Root = Split-Path -Parent $PSScriptRoot
$Tool = Join-Path $PSScriptRoot 'app_db_tool.py'
$Python = Join-Path $Root '.venv\Scripts\python.exe'
$RootEnv = Join-Path $Root '.env'
if (-not $EnvFile) { $EnvFile = $RootEnv }

function Read-EnvValue([string]$Path, [string]$Key) {
    if (-not (Test-Path -LiteralPath $Path)) { return $null }
    foreach ($Line in Get-Content -LiteralPath $Path) {
        if ($Line -match "^\s*$Key\s*=(.*)$") { return $Matches[1].Trim().Trim('"').Trim("'") }
    }
    return $null
}

function Test-Identifier([string]$Name, [string]$What) {
    if ($Name -notmatch '^[A-Za-z_][A-Za-z0-9_]{0,62}$') {
        throw "$What '$Name' must be 1 to 63 letters, digits or underscores, starting with a letter or underscore."
    }
}

function Get-PlainText([Security.SecureString]$Secure) {
    $Pointer = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($Secure)
    try { return [Runtime.InteropServices.Marshal]::PtrToStringBSTR($Pointer) }
    finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($Pointer) }
}

function New-RandomPassword {
    $Bytes = New-Object byte[] 18
    [Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($Bytes)
    return ([Convert]::ToBase64String($Bytes) -replace '[+/=]', 'x')
}

function Invoke-Psql([string]$Sql, [string]$Db = 'postgres') {
    # SQL on standard input; -X ignores psqlrc; -t -A gives bare values; ON_ERROR_STOP makes errors fatal.
    # Notices go to stderr; PowerShell 5.1 would treat them as errors, so the exit code decides instead.
    $Previous = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    $Output = ("SET client_min_messages = warning;`n" + $Sql) |
        & $Psql -X -q -t -A -v ON_ERROR_STOP=1 -h $DbHost -p $Port -U $SuperUser -d $Db -f - 2>&1
    $ErrorActionPreference = $Previous
    if ($LASTEXITCODE -ne 0) {
        $Text = ($Output | ForEach-Object { "$_" }) -join ' '
        throw "psql failed: $Text"
    }
    return (($Output | ForEach-Object { "$_" }) -join "`n").Trim()
}

function Invoke-Tool([string[]]$Arguments) {
    $Common = @('--host', $DbHost, '--port', "$Port", '--database', $Database, '--user', $AppUser, '--vectors', $Vectors)
    $Previous = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    $Output = & $Python $Tool @Arguments @Common 2>&1
    $Code = $LASTEXITCODE
    $ErrorActionPreference = $Previous
    if ($Code -ne 0) { throw (($Output | ForEach-Object { "$_" }) -join "`n") }
    return (($Output | ForEach-Object { "$_" }) -join "`n").Trim()
}

function Quote-Literal([string]$Value) { return "'" + $Value.Replace("'", "''") + "'" }

function Get-Secret([string]$Prompt, [string]$EnvName) {
    # Unattended runs may pass the value in an environment variable instead of the hidden prompt.
    $Given = [Environment]::GetEnvironmentVariable($EnvName)
    if ($Given) { return $Given }
    return Get-PlainText (Read-Host $Prompt -AsSecureString)
}

Write-Host "`n1. Finding psql.exe and the project's Python" -ForegroundColor Cyan
if (-not (Test-Path -LiteralPath $Python)) { throw "The project's Python is missing: $Python. Create .venv first (see README)." }
if (-not $ExportSql) {
    if (-not $PsqlPath) {
        $Found = Get-Command psql.exe -ErrorAction SilentlyContinue
        if ($Found) { $PsqlPath = $Found.Source }
    }
    if (-not $PsqlPath) {
        $Bins = Get-ChildItem 'C:\Program Files\PostgreSQL' -Directory -ErrorAction SilentlyContinue |
            Sort-Object { [int]($_.Name -replace '\D', '') } -Descending |
            ForEach-Object { Join-Path $_.FullName 'bin\psql.exe' } | Where-Object { Test-Path -LiteralPath $_ }
        $PsqlPath = @($Bins) | Select-Object -First 1
    }
    if (-not $PsqlPath -or -not (Test-Path -LiteralPath $PsqlPath)) {
        throw 'psql.exe was not found. Install PostgreSQL for Windows, or pass -PsqlPath "C:\Program Files\PostgreSQL\16\bin\psql.exe".'
    }
    $Psql = $PsqlPath
    Write-Host "psql: $Psql"
}

Write-Host "`n2. Reading the settings" -ForegroundColor Cyan
if (-not $DbHost) { $DbHost = Read-EnvValue $EnvFile 'APP_DB_HOST' }
if (-not $DbHost) { $DbHost = 'localhost' }
if ($Port -eq 0) { $Value = Read-EnvValue $EnvFile 'APP_DB_PORT'; $Port = if ($Value) { [int]$Value } else { 5432 } }
if (-not $Database) { $Database = Read-EnvValue $EnvFile 'APP_DB_NAME' }
if (-not $Database) { $Database = 'sentinel' }
if (-not $AppUser) { $AppUser = Read-EnvValue $EnvFile 'APP_DB_USER' }
if (-not $AppUser -or $AppUser -eq 'postgres') { $AppUser = 'sentinel_app' }
Test-Identifier $Database 'Database'
Test-Identifier $AppUser 'Application user'
Test-Identifier $SuperUser 'Superuser'
$Vectors = if ($NoVectors) { 'off' } else { 'auto' }
Write-Host "Server $DbHost`:$Port, database $Database, application user $AppUser, superuser $SuperUser"

if ($ExportSql) {
    Write-Host "`nWriting the full DDL (no connection is made)" -ForegroundColor Cyan
    Invoke-Tool @('export-sql', '--output', $ExportSql) | Write-Host
    Write-Host "Give $ExportSql to the DBA. Run it in the application database as its owner after creating the role and database." -ForegroundColor Green
    return
}

$env:PGPASSWORD = Get-Secret "PostgreSQL password for superuser $SuperUser" 'SENTINEL_PG_SUPERUSER_PASSWORD'
try {
    Write-Host "`n3. Checking the server" -ForegroundColor Cyan
    $VersionNumber = [int](Invoke-Psql 'SHOW server_version_num;')
    $Version = Invoke-Psql 'SHOW server_version;'
    if ($VersionNumber -lt 130000) { throw "PostgreSQL $Version is too old. Version 13 or later is needed (16 is tested)." }
    $VectorAvailable = (Invoke-Psql "SELECT count(*) FROM pg_available_extensions WHERE name = 'vector';") -eq '1'
    $RoleExists = (Invoke-Psql "SELECT count(*) FROM pg_roles WHERE rolname = $(Quote-Literal $AppUser);") -eq '1'
    $DatabaseExists = (Invoke-Psql "SELECT count(*) FROM pg_database WHERE datname = $(Quote-Literal $Database);") -eq '1'
    Write-Host "PostgreSQL $Version"
    Write-Host ("pgvector: " + $(if ($VectorAvailable) { 'available' } else { 'NOT available - knowledge search will use keywords only' }))
    Write-Host ("Role ${AppUser}: " + $(if ($RoleExists) { 'exists' } else { 'will be created' }))
    Write-Host ("Database ${Database}: " + $(if ($DatabaseExists) { 'exists' } else { 'will be created' }))
    if (-not $VectorAvailable) { $Vectors = 'off' }
    if ($CheckOnly) { Write-Host "`nCheck only: nothing was changed." -ForegroundColor Green; return }

    if ($EnableVectors) {
        if (-not $VectorAvailable) { throw 'pgvector is not installed on this server. Install it first (see postgres_local\README.md).' }
        Write-Host "`nTurning on pgvector for knowledge search" -ForegroundColor Cyan
        Invoke-Psql 'CREATE EXTENSION IF NOT EXISTS vector;' $Database | Out-Null
        $env:SENTINEL_DB_PASSWORD = Get-Secret "Password of $AppUser" 'SENTINEL_APP_DB_PASSWORD'
        $Vectors = 'auto'
        Invoke-Tool @('enable-vectors') | Write-Host
        if (-not $NoEnv) {
            $Extra = if ($AllowPlainPassword) { @('--allow-plain-password') } else { @() }
            Invoke-Tool (@('write-env', '--env-file', $EnvFile) + $Extra) | Out-Null
            Write-Host "APP_DB_VECTORS=auto written to $EnvFile. Restart the API." -ForegroundColor Green
        }
        return
    }

    Write-Host "`n4. Application role" -ForegroundColor Cyan
    $AppPassword = $null
    if (-not $RoleExists -or $ResetPassword) {
        if ($GeneratePassword) {
            $AppPassword = New-RandomPassword
            Write-Host "A random password was generated for $AppUser. It is stored encrypted in .env and not shown."
        } else {
            $First = Get-Secret "New password for $AppUser" 'SENTINEL_APP_DB_PASSWORD'
            $Second = if ($env:SENTINEL_APP_DB_PASSWORD) { $First } else { Get-PlainText (Read-Host "Repeat the password" -AsSecureString) }
            if ($First -ne $Second) { throw 'The two passwords differ.' }
            if ($First.Length -lt 12) { throw 'Use at least 12 characters for the application password.' }
            $AppPassword = $First
        }
        $Verb = if ($RoleExists) { 'ALTER' } else { 'CREATE' }
        $Options = if ($RoleExists) { 'PASSWORD' } else { 'LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD' }
        Invoke-Psql "$Verb ROLE `"$AppUser`" $Options $(Quote-Literal $AppPassword);" | Out-Null
        Write-Host ("Role $AppUser " + $(if ($RoleExists) { 'password changed' } else { 'created' }))
    } else {
        $AppPassword = Get-Secret "Password of the existing role $AppUser" 'SENTINEL_APP_DB_PASSWORD'
        Write-Host "Role $AppUser kept as it is."
    }

    Write-Host "`n5. Application database" -ForegroundColor Cyan
    if (-not $DatabaseExists) {
        Invoke-Psql "CREATE DATABASE `"$Database`" OWNER `"$AppUser`" ENCODING 'UTF8' TEMPLATE template0;" | Out-Null
        Write-Host "Database $Database created, owned by $AppUser"
    } else {
        Write-Host "Database $Database kept as it is."
    }
    Invoke-Psql "GRANT ALL ON SCHEMA public TO `"$AppUser`";" $Database | Out-Null

    Write-Host "`n6. pgvector" -ForegroundColor Cyan
    if ($Vectors -eq 'auto') {
        Invoke-Psql 'CREATE EXTENSION IF NOT EXISTS vector;' $Database | Out-Null
        Write-Host 'Extension vector created in the database (knowledge search by meaning).'
    } else {
        Write-Host 'Skipped: knowledge search will use keywords only (APP_DB_VECTORS=off).'
    }
}
finally {
    Remove-Item Env:\PGPASSWORD -ErrorAction SilentlyContinue
}

$env:SENTINEL_DB_PASSWORD = $AppPassword
try {
    Write-Host "`n7. Creating the application tables (alembic upgrade head, as $AppUser)" -ForegroundColor Cyan
    Invoke-Tool @('migrate') | Write-Host

    if (-not $NoEnv) {
        Write-Host "`n8. Writing APP_DB_* settings to $EnvFile" -ForegroundColor Cyan
        $Extra = if ($AllowPlainPassword) { @('--allow-plain-password') } else { @() }
        $Written = Invoke-Tool (@('write-env', '--env-file', $EnvFile) + $Extra) | ConvertFrom-Json
        if ($Written.backup) { Write-Host "Previous file kept as $($Written.backup)" }
        if (-not $Written.encrypted) { Write-Warning 'The password is stored in plain text because SECRET_KEY is not an encryption key.' }
    }

    Write-Host "`n9. Verifying" -ForegroundColor Cyan
    $Facts = Invoke-Tool @('verify') | ConvertFrom-Json
    if (-not $Facts.ok) { throw "Verification failed: $($Facts.message)" }
    Write-Host "[PASS] PostgreSQL $($Facts.server_version), schema $($Facts.schema_version) (head $($Facts.schema_head)), $($Facts.tables) tables" -ForegroundColor Green
    Write-Host "[PASS] Knowledge search: $(if ($Facts.search_mode -eq 'vectors') { 'by meaning (pgvector)' } else { 'keywords only' })" -ForegroundColor Green
    if ($Facts.schema_version -ne $Facts.schema_head) { Write-Warning 'The schema is not at the expected head.' }
    Write-Host "`nDone. Restart the API (uvicorn) so it connects to $DbHost`:$Port/$Database as $AppUser." -ForegroundColor Green
}
finally {
    Remove-Item Env:\SENTINEL_DB_PASSWORD -ErrorAction SilentlyContinue
}
