#requires -Version 5.1
<#
.SYNOPSIS
Prepares and starts Oracle Sentinel without any language model, on the local (installed) PostgreSQL. The copilot
answers in code (LOCAL_LLM=code, CODE_LLM_RUNTIME=none); Ollama and llama.cpp are never started or called.

.EXAMPLE
.\llm_local\Start-NoLlmRun.ps1 -Interactive
.EXAMPLE
.\llm_local\Start-NoLlmRun.ps1 -Interactive -Synthetic
.EXAMPLE
.\llm_local\Start-NoLlmRun.ps1 -Interactive -Scheduler -TestCopilot -TnsAlias MY19C
.EXAMPLE
.\llm_local\Start-NoLlmRun.ps1 -StopOnly

.DESCRIPTION
Run from the project root or this folder. Steps:
 1. Stops any running instance of this application: the API (uvicorn sentinel.main:app), the portal (vite in
    frontend\), the CPU model (llama-server from models\), and whatever still listens on 8000 or 5173. ACBS Sentinel
    (ACBSEOD, ports 8020/5190) is left alone.
 2. Tools: the project's Python (.venv) with the backend installed (installs it if missing), Node and npm with the
    portal's packages (npm ci if missing).
 3. .env: created from .env.example if missing; SECRET_KEY generated only while it is still the placeholder (never
    when values are already encrypted with it); the no-model keys, sign-in and the administrator written. The
    administrator password is asked for (hidden) only when .env has none; SENTINEL_ADMIN_PASSWORD may give it instead.
 4. Oracle: checks that the GSYSTEM password and tns\tnsnames.ora exist (skipped with -Synthetic). Read-only checks.
 5. Application database: runs postgres_local\Setup-LocalPostgres.ps1 when .env does not point at a local
    PostgreSQL yet, or when the database does not answer. Then brings the schema to head, writes the .env values of
    the AI, sign-in, scheduler and synthetic settings into app_config (values stored there win over .env at start-up),
    and checks the administrator account (-ResetAdminPassword sets it to the .env password).
 6. -TestCopilot: llm_local\Test-LocalStack.ps1 -CodeOnly (asks the copilot questions without the portal).
 7. -Interactive: starts the API and the portal in two new windows, waits until both answer, and opens the portal
    in the default browser.

Passwords are never printed. .env is backed up as .env.bak-<time> before any change.
#>
[CmdletBinding()]
param(
    [switch]$Interactive,
    [switch]$Synthetic,
    [switch]$Scheduler,
    [string]$AdminUser,
    [switch]$ResetAdminPassword,
    [switch]$ResetDbPassword,
    [switch]$TestCopilot,
    [string]$TnsAlias,
    [switch]$SkipInstall,
    [switch]$NoBrowser,
    [switch]$StopOnly,
    [ValidateRange(20, 600)]
    [int]$StartSeconds = 120
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

$Root = Split-Path -Parent $PSScriptRoot
$Python = Join-Path $Root '.venv\Scripts\python.exe'
$Helper = Join-Path $PSScriptRoot 'no_llm_run.py'
$EnvPath = Join-Path $Root '.env'
$Frontend = Join-Path $Root 'frontend'
$ApiPort = 8000
$PortalPort = 5173
$PortalUrl = "http://localhost:$PortalPort/"

function Write-Step([string]$Text) { Write-Host "`n$Text" -ForegroundColor Cyan }
function Write-Pass([string]$Text) { Write-Host "[PASS] $Text" -ForegroundColor Green }

function Invoke-Helper([string[]]$Arguments) {
    $Previous = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    $Output = & $Python $Helper @Arguments --env-file $EnvPath 2>&1
    $Code = $LASTEXITCODE
    $ErrorActionPreference = $Previous
    $Lines = @($Output | ForEach-Object { "$_" })
    $Json = $Lines | Where-Object { $_.TrimStart().StartsWith('{') } | Select-Object -Last 1
    if ($Code -ne 0 -or -not $Json) {
        $Reason = if ($Json) { ($Json | ConvertFrom-Json).error } else { ($Lines | Select-Object -Last 6) -join "`n" }
        throw "no_llm_run.py $($Arguments[0]) failed: $Reason"
    }
    return ($Json | ConvertFrom-Json)
}

function Get-PlainText([Security.SecureString]$Secure) {
    $Pointer = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($Secure)
    try { return [Runtime.InteropServices.Marshal]::PtrToStringBSTR($Pointer) }
    finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($Pointer) }
}

function Get-AppProcesses {
    # Processes of this application only, found by their command line. ACBS Sentinel runs acbs_sentinel.main:app
    # and ACBSEOD\frontend, which these patterns do not match.
    $FrontendPattern = [regex]::Escape($Frontend + '\')
    $ModelsPattern = [regex]::Escape((Join-Path $Root 'models') + '\')
    @(Get-CimInstance Win32_Process -ErrorAction SilentlyContinue | Where-Object {
        $Line = $_.CommandLine
        $_.ProcessId -ne $PID -and $Line -and (
            $Line -match '(?<![\w.])sentinel\.main:app' -or
            ($_.Name -eq 'node.exe' -and $Line -match $FrontendPattern -and $Line -match 'vite') -or
            ($_.Name -like 'llama-server*' -and $Line -match $ModelsPattern)
        )
    })
}

function Get-PortOwners([int]$Port) {
    @(Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue |
        Select-Object -ExpandProperty OwningProcess -Unique | Where-Object { $_ -and $_ -ne $PID })
}

function Stop-Tree([int]$ProcessId) {
    # taskkill /T takes the children too (uvicorn's worker, vite's esbuild). Its messages are not errors here:
    # PowerShell 5.1 would turn redirected stderr into a terminating error under 'Stop'.
    $Previous = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    & taskkill.exe /PID $ProcessId /T /F 2>&1 | Out-Null
    $ErrorActionPreference = $Previous
}

function Test-PortFree([int]$Port) {
    return (@(Get-PortOwners $Port).Count -eq 0)
}

function Stop-RunningInstance {
    $Found = Get-AppProcesses
    foreach ($Process in $Found) {
        Write-Host ("Stopping {0} (PID {1})" -f $Process.Name, $Process.ProcessId)
        Stop-Tree $Process.ProcessId
    }
    foreach ($Port in @($ApiPort, $PortalPort)) {
        foreach ($Owner in Get-PortOwners $Port) {
            $Name = (Get-Process -Id $Owner -ErrorAction SilentlyContinue).ProcessName
            Write-Host "Stopping $Name (PID $Owner), still listening on port $Port"
            Stop-Tree $Owner
        }
    }
    $Deadline = (Get-Date).AddSeconds(15)
    while (-not ((Test-PortFree $ApiPort) -and (Test-PortFree $PortalPort))) {
        if ((Get-Date) -gt $Deadline) { throw "Port $ApiPort or $PortalPort is still in use. Close that program and run again." }
        Start-Sleep -Milliseconds 300
    }
    if (@($Found).Count -eq 0) { Write-Pass 'No running instance found; ports 8000 and 5173 are free' }
    else { Write-Pass 'Running instance stopped; ports 8000 and 5173 are free' }
}

function Wait-Http([string]$Url, [int]$Seconds, [System.Diagnostics.Process]$Window, [string]$What) {
    $Deadline = (Get-Date).AddSeconds($Seconds)
    while ((Get-Date) -lt $Deadline) {
        if ($Window -and $Window.HasExited) { throw "The $What window closed before it answered. Run again and read its messages." }
        try {
            $Response = Invoke-WebRequest $Url -UseBasicParsing -TimeoutSec 3
            if ($Response.StatusCode -eq 200) { return }
        } catch {
            Write-Verbose "Waiting for $Url"
        }
        Start-Sleep -Milliseconds 700
    }
    throw "$What did not answer at $Url within $Seconds s. Read the messages in its window."
}

function Start-Window([string]$Title, [string]$Folder, [string]$Command) {
    $Script = "`$Host.UI.RawUI.WindowTitle = '$Title'; Set-Location -LiteralPath '$Folder'; $Command"
    return Start-Process powershell.exe -ArgumentList @('-NoExit', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-Command', $Script) -PassThru
}

# ---------------------------------------------------------------------------------------------------------------
Write-Step '1. Stopping any running instance of Oracle Sentinel'
Stop-RunningInstance
if ($StopOnly) { return }

Write-Step '2. Tools'
if (-not (Test-Path -LiteralPath $Python)) {
    throw "The project's Python is missing: $Python. Create it with: py -3.14 -m venv .venv"
}
$Previous = $ErrorActionPreference; $ErrorActionPreference = 'Continue'
& $Python -c "import sentinel.main, uvicorn" 2>&1 | Out-Null
$Installed = ($LASTEXITCODE -eq 0); $ErrorActionPreference = $Previous
if (-not $Installed) {
    if ($SkipInstall) { throw 'The backend is not installed in .venv. Run without -SkipInstall.' }
    Write-Host 'Installing the backend into .venv (pip install -e .\backend[dev])'
    & $Python -m pip install -e "$Root\backend[dev]"
    if ($LASTEXITCODE -ne 0) { throw 'pip install failed.' }
}
Write-Pass "Python $((& $Python --version) -replace 'Python ', '') with the backend installed"
$Npm = Get-Command npm.cmd -ErrorAction SilentlyContinue
if (-not $Npm) { throw 'npm was not found. Install Node.js LTS and open a new PowerShell window.' }
if (-not (Test-Path -LiteralPath (Join-Path $Frontend 'node_modules\.bin\vite.cmd'))) {
    if ($SkipInstall) { throw 'The portal packages are missing. Run without -SkipInstall.' }
    Write-Host 'Installing the portal packages (npm ci)'
    Push-Location $Frontend
    try { & $Npm.Source ci; if ($LASTEXITCODE -ne 0) { throw 'npm ci failed.' } } finally { Pop-Location }
}
Write-Pass "Node $((& node --version)) with the portal packages installed"

Write-Step '3. .env settings'
if (-not (Test-Path -LiteralPath $EnvPath)) {
    Copy-Item -LiteralPath (Join-Path $Root '.env.example') -Destination $EnvPath
    Write-Host '.env created from .env.example'
}
$Status = Invoke-Helper @('env-status')
if ($Status.secret_key_placeholder -or -not $Status.secret_key_valid) {
    if (-not $Status.secret_key_placeholder -and @($Status.encrypted_keys).Count -gt 0) {
        throw "SECRET_KEY is not a Fernet key, and these values depend on it: $(@($Status.encrypted_keys) -join ', '). Fix SECRET_KEY by hand."
    }
    $Written = Invoke-Helper @('env-write', '--new-secret-key')
    Write-Host 'SECRET_KEY generated (not shown).'
}
if (-not $AdminUser) { $AdminUser = if ($Status.admin_user) { $Status.admin_user } else { 'admin' } }
if (-not $Status.admin_password_ok -and -not $env:SENTINEL_ADMIN_PASSWORD) {
    Write-Host "Choose a password for the portal administrator '$AdminUser' (at least 8 characters; kept in .env)."
    $First = Get-PlainText (Read-Host 'Administrator password' -AsSecureString)
    $Second = Get-PlainText (Read-Host 'Repeat the password' -AsSecureString)
    if ($First -ne $Second) { throw 'The two passwords differ.' }
    if ($First.Length -lt 8) { throw 'Use at least 8 characters.' }
    $env:SENTINEL_ADMIN_PASSWORD = $First
    $First = $null; $Second = $null
}
$Pairs = @(
    'AI_ENABLED=true', 'AI_PROVIDER=local', 'LOCAL_LLM=code', 'CODE_LLM_RUNTIME=none', 'CODE_LLM_AUTOSTART=false',
    'AUTH_REQUIRED=true', "AUTH_BOOTSTRAP_USERNAME=$AdminUser", 'AUTH_BOOTSTRAP_ROLE=admin'
)
if ($Synthetic) { $Pairs += 'SYNTHETIC_MODE=true' }
if ($Scheduler) { $Pairs += 'SCHEDULER_ENABLED=true' }
try {
    $Written = Invoke-Helper (@('env-write') + $Pairs)
} finally {
    Remove-Item Env:\SENTINEL_ADMIN_PASSWORD -ErrorAction SilentlyContinue
}
if (@($Written.changed).Count -gt 0) {
    Write-Host ("Changed in .env: {0} (previous file kept as {1})" -f (@($Written.changed) -join ', '), $Written.backup)
}
Write-Pass 'No-model settings in .env: AI_PROVIDER=local, LOCAL_LLM=code, CODE_LLM_RUNTIME=none, CODE_LLM_AUTOSTART=false'
$Status = Invoke-Helper @('env-status')

Write-Step '4. Oracle'
if ($Status.synthetic_mode) {
    Write-Pass 'SYNTHETIC_MODE=true: no Oracle connection is needed (synthetic readings)'
} else {
    if ($Status.oracle_password_set) { Write-Pass 'GSYSTEM password is set in .env' }
    else { Write-Warning 'ORACLE_PASSWORD is empty in .env: database tabs will fail. Set it, or rerun with -Synthetic.' }
    if ($Status.tnsnames_exists) { Write-Pass "tnsnames.ora found in $($Status.tns_admin)" }
    else { Write-Warning "No tnsnames.ora in $($Status.tns_admin): registering a database by TNS alias will fail." }
}

Write-Step '5. Application database (local PostgreSQL)'
$Setup = Join-Path $Root 'postgres_local\Setup-LocalPostgres.ps1'
$SetupArguments = @{ GeneratePassword = $true }
if ($ResetDbPassword) { $SetupArguments.ResetPassword = $true }
if ($Status.app_db_loc_postgres -ne 'local' -or -not $Status.app_db_host_set -or $ResetDbPassword) {
    Write-Host '.env does not point at a local PostgreSQL yet (or -ResetDbPassword): running Setup-LocalPostgres.ps1' -ForegroundColor Yellow
    & $Setup @SetupArguments
}
$Align = @('ai_enabled', 'ai_provider', 'local_llm', 'code_llm_runtime', 'code_llm_autostart', 'scheduler_enabled',
    'auth_required', 'auth_bootstrap_username', 'auth_bootstrap_role', 'synthetic_mode')
$PrepareArguments = @('prepare', '--align') + $Align
if ($ResetAdminPassword) { $PrepareArguments += '--reset-admin-password' }
try {
    $Prep = Invoke-Helper $PrepareArguments
} catch {
    Write-Warning "The application database did not answer: $($_.Exception.Message)"
    Write-Host 'Running Setup-LocalPostgres.ps1 (it keeps existing data; if it asks for the password of an existing role you do not know, stop it and rerun this script with -ResetDbPassword)' -ForegroundColor Yellow
    & $Setup @SetupArguments
    $Prep = Invoke-Helper $PrepareArguments
}
$Db = $Prep.database; $Facts = $Prep.facts
if ($Db.location -ne 'local') { Write-Warning 'APP_DB_LOC_POSTGRES is not local: this run uses the Docker PostgreSQL.' }
Write-Pass ("PostgreSQL {0} at {1}:{2}/{3} as {4}" -f $Facts.server_version, $Db.host, $Db.port, $Db.database, $Db.user)
Write-Pass ("Schema {0} (head {1}), {2} tables{3}; knowledge search: {4}" -f $Facts.schema_version, $Facts.schema_head, $Facts.tables,
    $(if ($Prep.migrated) { ', brought up to date now' } else { '' }), $(if ($Facts.search_mode -eq 'vectors') { 'pgvector' } else { 'keywords only' }))
# Under StrictMode, .Properties.Name fails on an empty object, so walk the properties themselves.
foreach ($Property in @($Prep.aligned.PSObject.Properties)) {
    Write-Host ("app_config {0}: {1} -> {2} (stored values win over .env, so it was aligned)" -f $Property.Name, $Property.Value.was, $Property.Value.now)
}
$Effective = $Prep.effective
Write-Host ("Effective: ai_enabled={0}, ai_provider={1}, local_llm={2}, code_llm_runtime={3}, autostart={4}, scheduler={5}, sign-in={6}, synthetic={7}" -f
    $Effective.ai_enabled, $Effective.ai_provider, $Effective.local_llm, $Effective.code_llm_runtime, $Effective.code_llm_autostart,
    $Effective.scheduler_enabled, $Effective.auth_required, $Effective.synthetic_mode)
if (-not $Prep.no_model) { throw 'The effective settings would still use a language model. Check Admin -> Configuration.' }
Write-Pass 'No language model will be started or called'
$Admin = $Prep.admin
if (-not $Admin.exists) {
    Write-Pass "Administrator '$($Admin.username)' will be created by the API at start-up with the .env password"
} elseif ($Admin.password_matches -and $Admin.enabled -and $Admin.role -eq 'admin') {
    Write-Pass ("Administrator '{0}' exists and matches the .env password{1}" -f $Admin.username, $(if (@($Admin.PSObject.Properties | Where-Object { $_.Name -eq 'password_reset' }).Count -gt 0) { ' (password reset now)' } else { '' }))
} else {
    Write-Warning ("Account '{0}' exists (role {1}, enabled {2}) but its password differs from .env. Sign in with its own password, or rerun with -ResetAdminPassword." -f $Admin.username, $Admin.role, $Admin.enabled)
}

if ($TestCopilot) {
    Write-Step '6. Copilot test without any model'
    $TestArguments = @{ CodeOnly = $true }
    if ($TnsAlias) { $TestArguments.TnsAlias = $TnsAlias }
    & (Join-Path $PSScriptRoot 'Test-LocalStack.ps1') @TestArguments
}

if (-not $Interactive) {
    Write-Host "`nPrepared. Start it with -Interactive, or by hand in two windows:" -ForegroundColor Green
    Write-Host "  .\.venv\Scripts\python.exe -m uvicorn sentinel.main:app --host 127.0.0.1 --port $ApiPort"
    Write-Host '  cd frontend; npm run dev'
    return
}

Write-Step '7. Starting the API and the portal'
$ApiWindow = Start-Window 'Oracle Sentinel API (no LLM) :8000' $Root "& '$Python' -m uvicorn sentinel.main:app --host 127.0.0.1 --port $ApiPort"
Write-Host "API starting in a new window (PID $($ApiWindow.Id)); waiting for /health/ready"
Wait-Http "http://127.0.0.1:$ApiPort/health/ready" $StartSeconds $ApiWindow 'The API'
Write-Pass "API ready on http://127.0.0.1:$ApiPort (docs: /docs)"
$PortalWindow = Start-Window 'Oracle Sentinel portal :5173' $Frontend 'npm run dev'
Write-Host "Portal starting in a new window (PID $($PortalWindow.Id))"
Wait-Http $PortalUrl $StartSeconds $PortalWindow 'The portal'
$Session = Invoke-RestMethod "http://localhost:$PortalPort/api/v1/auth/session" -TimeoutSec 10
if (-not $Session.required) { Write-Warning 'The API reports sign-in as off; Admin pages will not open.' }
Write-Pass "Portal ready on $PortalUrl (sign-in required: $($Session.required))"

if (-not $NoBrowser) { Start-Process $PortalUrl }
Write-Host "`nSign in with 'Local account' as '$AdminUser' and the administrator password from .env." -ForegroundColor Green
Write-Host 'Check: Admin -> Application database (local), Admin -> Local CPU model (runtime none), Copilot answers labelled "Code answer".'
Write-Host 'Stop everything with: .\llm_local\Start-NoLlmRun.ps1 -StopOnly'
