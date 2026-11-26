<#
.SYNOPSIS
  Restarts ACBS Sentinel: stops what runs on its ports, starts the API (8020) and the portal (5190),
  each in its own window, waits until both answer, and opens the portal in the default browser.
  Oracle Sentinel (8000/5173) is not touched.

.PARAMETER Synthetic
  Use made-up data instead of Oracle, with a separate store (data\acbs_synthetic.db).

.PARAMETER Stop
  Only stop ACBS Sentinel.

.PARAMETER NoBrowser
  Do not open the portal.

.EXAMPLE
  .\ACBSEOD\Start-AcbsSentinel.ps1
  .\ACBSEOD\Start-AcbsSentinel.ps1 -Synthetic
  .\ACBSEOD\Start-AcbsSentinel.ps1 -Stop
#>
param([switch]$Synthetic, [switch]$Stop, [switch]$NoBrowser)

$ErrorActionPreference = 'Stop'
$app = $PSScriptRoot
$root = Split-Path $app -Parent
$python = Join-Path $root '.venv\Scripts\python.exe'
$apiPort = 8020
$portalPort = 5190
$portalUrl = "http://localhost:$portalPort"

function Get-PortOwners([int]$Port) {
    $ids = @(Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue |
        Select-Object -ExpandProperty OwningProcess -Unique | Where-Object { $_ -gt 0 })
    foreach ($id in $ids) { Get-Process -Id $id -ErrorAction SilentlyContinue }
}

function Stop-Port([int]$Port, [string]$Name) {
    $owners = @(Get-PortOwners $Port)
    if ($owners.Count -eq 0) { Write-Host "$Name (port $Port): not running"; return }
    foreach ($process in $owners) {
        # Only the processes ACBS Sentinel starts. Anything else on the port is left alone.
        if ($process.ProcessName -notmatch '^(python|pythonw|node|uvicorn)$') {
            throw "Port $Port is used by $($process.ProcessName) (PID $($process.Id)), not by ACBS Sentinel. Stop it yourself, then run this again."
        }
        Write-Host "$Name (port $Port): stopping $($process.ProcessName) PID $($process.Id)"
        # The whole tree: uvicorn and vite may run a child process.
        & taskkill.exe /PID $process.Id /T /F | Out-Null
    }
    for ($i = 0; $i -lt 20 -and @(Get-PortOwners $Port).Count -gt 0; $i++) { Start-Sleep -Milliseconds 250 }
    if (@(Get-PortOwners $Port).Count -gt 0) { throw "Port $Port is still in use." }
}

function Wait-Url([string]$Url, [string]$Name, [int]$Seconds = 60) {
    $deadline = (Get-Date).AddSeconds($Seconds)
    while ((Get-Date) -lt $deadline) {
        try {
            $response = Invoke-WebRequest -Uri $Url -UseBasicParsing -TimeoutSec 3
            if ($response.StatusCode -eq 200) { Write-Host "$Name is up: $Url"; return $true }
        } catch { Start-Sleep -Milliseconds 700 }
    }
    Write-Warning "$Name did not answer within $Seconds seconds. Check its window."
    return $false
}

Stop-Port $apiPort 'ACBS Sentinel API'
Stop-Port $portalPort 'ACBS Sentinel portal'
if ($Stop) { return }

if (-not (Test-Path $python)) { throw "Python virtual environment not found at $python" }
if (-not (Test-Path (Join-Path $app '.env'))) {
    Write-Warning 'ACBSEOD\.env is missing. Copy ACBSEOD\.env.example to ACBSEOD\.env and fill in the passwords.'
}
if (-not (Test-Path (Join-Path $app 'frontend\node_modules'))) {
    Push-Location (Join-Path $app 'frontend'); npm install; Pop-Location
}

$backendEnv = ''
if ($Synthetic) {
    $store = (Join-Path $app 'data\acbs_synthetic.db') -replace '\\', '/'
    $backendEnv = "`$env:SYNTHETIC_MODE='true'; `$env:DATABASE_URL='sqlite:///$store'; "
}
$backend = "`$Host.UI.RawUI.WindowTitle = 'ACBS Sentinel API ($apiPort)'; $backendEnv& '$python' -m uvicorn acbs_sentinel.main:app --app-dir '$app\backend\src' --host 127.0.0.1 --port $apiPort"
$portal = "`$Host.UI.RawUI.WindowTitle = 'ACBS Sentinel portal ($portalPort)'; npm run dev -- --port $portalPort --strictPort"
Start-Process powershell -ArgumentList '-NoExit', '-NoProfile', '-Command', $backend -WorkingDirectory $root
Start-Process powershell -ArgumentList '-NoExit', '-NoProfile', '-Command', $portal -WorkingDirectory (Join-Path $app 'frontend')

$apiUp = Wait-Url "http://127.0.0.1:$apiPort/api/v1/health" 'ACBS Sentinel API'
$portalUp = Wait-Url $portalUrl 'ACBS Sentinel portal'
if ($portalUp -and -not $NoBrowser) { Start-Process $portalUrl }
if ($apiUp -and $portalUp) { Write-Host "ACBS Sentinel is running: $portalUrl" }
