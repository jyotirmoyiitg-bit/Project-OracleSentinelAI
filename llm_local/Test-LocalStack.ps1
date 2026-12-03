#requires -Version 5.1
<#
.SYNOPSIS
Tests Oracle Sentinel's offline stack on this computer: the local PostgreSQL and the copilot's local CPU model.
It gets the model files (download -> a copied folder such as an FTP drop -> what is already in models\), checks
every file's SHA-256, and when no good copy exists falls back to code answers only (CODE_LLM_RUNTIME=none).

.EXAMPLE
.\llm_local\Test-LocalStack.ps1
.EXAMPLE
.\llm_local\Test-LocalStack.ps1 -ImportFrom D:\ftp\sentinel-cpu-model -TnsAlias MY19C
.EXAMPLE
.\llm_local\Test-LocalStack.ps1 -NoDownload -KeepSettings
.EXAMPLE
.\llm_local\Test-LocalStack.ps1 -CodeOnly

.DESCRIPTION
Run from the project root or this folder, with the API stopped or running: it does not start or stop the portal or
the API, and it does not use ports 8000 or 5173. The CPU model runs inside this script on 127.0.0.1:8091 (and 8092)
and is stopped at the end; if the API has already started its own CPU model on those ports, stop it in Admin first.

 1. Tools: the project's Python (.venv).
 2. Application database: connects with the settings in the root .env (APP_DB_* or DATABASE_URL) and reports the
    server version, pgvector, knowledge search mode and schema version. With -SetupPostgres it first runs
    postgres_local\Setup-LocalPostgres.ps1 (role, database, tables, .env) when the database does not answer.
 3. Model files, first good source wins:
      a. models\ already holds files whose SHA-256 match models\manifest.json;
      b. -ImportFrom <folder>: copy from a folder (USB, share, FTP drop) and check every SHA-256;
      c. the internet answers: download about 2.1 GB with Prepare-CpuModel.ps1 straight into models\ (asks first,
         unless -Yes);
      d. otherwise: CODE_LLM_RUNTIME=none, the copilot answers in code only.
    -DefenderScan scans the model folder with Microsoft Defender before it is used.
 4. Settings: stores local_llm=code, code_llm_runtime (llama_cpp or none), ai_enabled=true and ai_provider=local in
    app_config (where Admin keeps them; .env alone would be overridden). They are audited as "test-local-stack".
 5. Copilot: starts the CPU model, times a short prompt (tokens per second), asks five fleet questions (and three
    database questions with -TnsAlias), and prints for each whether code or the CPU model answered, and how long
    it took. Database questions read Oracle with the usual fixed read-only SELECTs.
 6. Stops the CPU model and puts the settings back as they were, unless -KeepSettings.

FTP: transfer the folder in BINARY mode. A file damaged on the way fails its SHA-256 check and is not used; the
check proves the bytes are those the prepare script downloaded from the publisher, not that they are free of
viruses, hence -DefenderScan. Passwords are never printed.
#>
[CmdletBinding()]
param(
    [string]$ImportFrom,
    [switch]$NoDownload,
    [switch]$Yes,
    [switch]$CodeOnly,
    [switch]$SetupPostgres,
    [switch]$DefenderScan,
    [string]$TnsAlias,
    [ValidateRange(0, 600)]
    [int]$AnswerSeconds = 60,
    [ValidateRange(10, 1800)]
    [int]$LoadSeconds = 180,
    [switch]$KeepSettings,
    [string]$EnvFile
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

$Root = Split-Path -Parent $PSScriptRoot
$Python = Join-Path $Root '.venv\Scripts\python.exe'
$Helper = Join-Path $PSScriptRoot 'local_stack.py'
$Prepare = Join-Path $PSScriptRoot 'Prepare-CpuModel.ps1'
$Models = Join-Path $Root 'models'
$Common = if ($EnvFile) { @('--env-file', $EnvFile) } else { @() }

function Invoke-Helper([string[]]$Arguments) {
    $Previous = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    $Output = & $Python $Helper @Arguments @Common 2>&1
    $Code = $LASTEXITCODE
    $ErrorActionPreference = $Previous
    $Lines = @($Output | ForEach-Object { "$_" })
    $Json = $Lines | Where-Object { $_.TrimStart().StartsWith('{') } | Select-Object -Last 1
    if (-not $Json) { throw ("The helper failed (exit $Code):`n" + (($Lines | Select-Object -Last 8) -join "`n")) }
    $Result = $Json | ConvertFrom-Json
    if ($Code -ne 0 -and $Result.PSObject.Properties.Name -contains 'error') { throw $Result.error }
    return $Result
}

function Test-Internet {
    foreach ($Url in @('https://huggingface.co', 'https://api.github.com')) {
        try {
            $null = Invoke-WebRequest -Uri $Url -Method Head -UseBasicParsing -TimeoutSec 8
        } catch {
            if (-not $_.Exception.Response) { return $false }  # no answer at all; an HTTP error still means online
        }
    }
    return $true
}

function Test-Files {
    $Files = Invoke-Helper @('files')
    $Good = $Files.manifest -and $Files.ready.runtime -and $Files.ready.model
    if ($Files.manifest) {
        Write-Host ("Model folder {0}: {1} file(s). {2}" -f $Files.folder, $Files.count, $Files.message)
        if (@($Files.bad_files).Count -gt 0) { Write-Warning ('Not usable (missing or damaged): ' + (@($Files.bad_files) -join ', ')) }
    } else {
        Write-Host "Model folder $($Files.folder): $($Files.message)"
    }
    return [bool]$Good
}

if (-not (Test-Path -LiteralPath $Python)) { throw "The project's Python is missing: $Python. Create .venv first." }
$Restore = $false
try {
    Write-Host "`n1. Application database" -ForegroundColor Cyan
    try {
        $Db = Invoke-Helper @('dbcheck')
    } catch {
        if (-not $SetupPostgres) { throw "The application database did not answer: $($_.Exception.Message)`nRun with -SetupPostgres, or postgres_local\Setup-LocalPostgres.ps1 -CheckOnly." }
        Write-Host 'The database did not answer; running postgres_local\Setup-LocalPostgres.ps1' -ForegroundColor Yellow
        & (Join-Path $Root 'postgres_local\Setup-LocalPostgres.ps1')
        $Db = Invoke-Helper @('dbcheck')
    }
    if (-not $Db.ok) { throw "Application database: $($Db.message)" }
    Write-Host ("[PASS] PostgreSQL {0} at {1}:{2}/{3} as {4} ({5}, settings from {6})" -f $Db.server_version, $Db.host, $Db.port, $Db.database, $Db.user, $Db.location, $Db.source) -ForegroundColor Green
    Write-Host ("[PASS] Schema {0}, {1} tables; pgvector: {2}; knowledge search: {3}" -f $Db.schema_version, $Db.tables, $Db.pgvector, $Db.search_mode) -ForegroundColor Green
    if ($Db.location -ne 'local') { Write-Warning 'APP_DB_LOC_POSTGRES is docker, so this run uses the Docker PostgreSQL. Run postgres_local\Setup-LocalPostgres.ps1 for a local one.' }
    if ($Db.schema_version -ne $Db.schema_head) { Write-Warning "The schema is $($Db.schema_version), expected $($Db.schema_head). Run: .\.venv\Scripts\python.exe -m alembic -c backend\alembic.ini upgrade head" }

    Write-Host "`n2. Model files" -ForegroundColor Cyan
    $Source = 'none'
    if ($CodeOnly) {
        Write-Host 'Skipped (-CodeOnly): the copilot will answer in code only.'
    } else {
        if (Test-Files) { $Source = 'models folder' }
        if ($Source -eq 'none' -and $ImportFrom) {
            Write-Host "Importing from $ImportFrom (copy, then SHA-256 of every file)"
            $Import = Invoke-Helper @('import', $ImportFrom)
            if ($Import.state -eq 'done') { Write-Host $Import.message } else { Write-Warning "Import failed: $($Import.message)" }
            if (Test-Files) { $Source = "imported from $ImportFrom" }
        }
        if ($Source -eq 'none' -and -not $NoDownload) {
            if (Test-Internet) {
                $Go = $Yes
                if (-not $Go) {
                    # An unattended run cannot answer the prompt; that counts as "no".
                    try { $Go = (Read-Host 'The internet answers. Download about 2.1 GB (llama.cpp and Qwen2.5-Coder 3B) into models\? [y/N]') -match '^(y|yes)$' }
                    catch { $Go = $false; Write-Host 'No answer possible (unattended run): no download. Use -Yes to allow it.' }
                }
                if ($Go) {
                    try {
                        & $Prepare -OutDir $Models
                        if (Test-Files) { $Source = 'downloaded' }
                    } catch {
                        Write-Warning "Download failed: $($_.Exception.Message)"
                    }
                }
            } else {
                Write-Host 'No internet answer (expected on the target): no download.'
            }
        }
        if ($Source -ne 'none' -and $DefenderScan) {
            $Scan = Get-Command Start-MpScan -ErrorAction SilentlyContinue
            if ($Scan) {
                Write-Host "Scanning $Models with Microsoft Defender"
                Start-MpScan -ScanType CustomScan -ScanPath $Models
                $Threats = @(Get-MpThreatDetection -ErrorAction SilentlyContinue | Where-Object { $_.Resources -match [regex]::Escape($Models) })
                if ($Threats.Count -gt 0) { Write-Warning 'Defender reported a threat in the model folder; it will not be used.'; $Source = 'none' }
                else { Write-Host '[PASS] Defender found nothing in the model folder' -ForegroundColor Green }
            } else {
                Write-Warning 'Microsoft Defender cmdlets are not available; no virus scan was made.'
            }
        }
    }
    $Runtime = if ($Source -ne 'none') { 'llama_cpp' } else { 'none' }
    if ($Runtime -eq 'none') {
        Write-Host 'Fallback: CODE_LLM_RUNTIME=none. The copilot answers from the evidence in code, without any model.' -ForegroundColor Yellow
    } else {
        Write-Host "[PASS] CPU model files ready ($Source)" -ForegroundColor Green
    }

    Write-Host "`n3. Settings for this test (stored in app_config, put back at the end)" -ForegroundColor Cyan
    $Set = Invoke-Helper @('settings-set', 'local_llm=code', "code_llm_runtime=$Runtime", 'ai_enabled=true', 'ai_provider=local')
    $Restore = -not $KeepSettings
    foreach ($Name in $Set.changed.PSObject.Properties.Name) {
        Write-Host ("{0} = {1} (was {2})" -f $Name, $Set.changed.$Name, $Set.previous.$Name)
    }

    Write-Host "`n4. Copilot test" -ForegroundColor Cyan
    if ($Runtime -eq 'llama_cpp') { Write-Host "Starting the CPU model (up to $LoadSeconds s to load), then asking the questions; each waits up to $AnswerSeconds s for it." }
    $Arguments = @('copilot', '--wait', "$AnswerSeconds", '--load-seconds', "$LoadSeconds")
    if ($TnsAlias) { $Arguments += @('--tns-alias', $TnsAlias) }
    $Test = Invoke-Helper $Arguments
    if ($Runtime -eq 'llama_cpp') {
        if ($Test.PSObject.Properties.Name -contains 'model_error') { Write-Warning "The CPU model did not start: $($Test.model_error)" }
        elseif (-not $Test.model_ready) {
            Write-Warning "The CPU model was not ready after $LoadSeconds s. Its last lines:"
            @($Test.model_log) | ForEach-Object { Write-Host "  $_" }
        } else {
            $Prompt = $Test.test_prompt
            Write-Host ("[PASS] CPU model ready: short prompt in {0} s, {1} tokens per second, {2} MB RAM" -f $Prompt.seconds, $Prompt.tokens_per_second, $Test.memory_mb) -ForegroundColor Green
        }
    }
    if ($TnsAlias -and -not $Test.target_found) { Write-Warning "No registered database has the TNS alias $TnsAlias; only fleet questions were asked." }
    Write-Host ('{0,-46}{1,-11}{2,8}{3,7}  {4}' -f 'Question', 'answer', 'seconds', 'words', 'first line')
    $Failed = 0
    foreach ($Row in @($Test.rows)) {
        $Kind = if ($Row.cpu_model) { 'CPU model' } elseif ($Row.status -eq 'code') { 'code' } else { $Row.status }
        Write-Host ('{0,-46}{1,-11}{2,8:N1}{3,7}  {4}' -f $Row.question, $Kind, [double]$Row.seconds, $Row.words, $Row.first_line)
        if ($Row.says_model_missing -or $Row.words -lt 5) { $Failed += 1 }
    }
    if ($Failed -gt 0) { throw "$Failed answer(s) were empty or said the model is not answering." }
    $ByModel = @($Test.rows | Where-Object { $_.cpu_model }).Count
    Write-Host ("[PASS] {0} questions answered without Ollama: {1} by the CPU model, {2} in code" -f @($Test.rows).Count, $ByModel, (@($Test.rows).Count - $ByModel)) -ForegroundColor Green
}
finally {
    if ($Restore) {
        Write-Host "`n5. Putting the settings back" -ForegroundColor Cyan
        try {
            $Back = Invoke-Helper @('settings-restore')
            foreach ($Name in $Back.restored.PSObject.Properties.Name) { Write-Host ("{0} = {1}" -f $Name, $Back.restored.$Name) }
        } catch {
            Write-Warning "Could not put the settings back: $($_.Exception.Message). Run: .\.venv\Scripts\python.exe llm_local\local_stack.py settings-restore"
        }
    } elseif ($KeepSettings) {
        Write-Host "`nSettings kept (-KeepSettings): restart the API to use them. Put them back later with: .\.venv\Scripts\python.exe llm_local\local_stack.py settings-restore"
    }
}
