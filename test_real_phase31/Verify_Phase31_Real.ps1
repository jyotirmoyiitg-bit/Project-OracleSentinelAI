#requires -Version 5.1
<#
.SYNOPSIS
Phase 31 live check of the ACBS EOD tab's readings against one real database, as GSYSTEM.
.EXAMPLE
.\test_real_phase31\Verify_Phase31_Real.ps1 -TnsAlias MY19C
.EXAMPLE
.\test_real_phase31\Verify_Phase31_Real.ps1 -TnsAlias MY19C -Batch ACBSSTDEOD -Expect acbs
.DESCRIPTION
Run from the project root or this folder. The root .env supplies ORACLE_USERNAME, ORACLE_PASSWORD, SECRET_KEY and
TNS_ADMIN, as for Oracle Sentinel itself. Nothing is copied or printed from it.

The check does not start the portal and does not touch PostgreSQL. It opens read-only GSYSTEM sessions and runs the
tab's fixed statements: the ACBS check (BSDTADLS schema, version in BSDTADLS.J_SYSPF, which ACBS tables GSYSTEM can
read), then Query01, Query02, Query03 and Current EOD for one batch. Only states, the version, counts and step
statuses are printed.

GSYSTEM needs READ on BSDTADLS.J_SYSPF, J_SYRB, J_SYRL, J_SYRS and J_CTDE: run
scripts\oracle\05_grant_acbs_gsystem.sql as SYSDBA in the ACBS PDB first. Without it the check reports which grant
is missing. Nothing is changed in Oracle.
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][string]$TnsAlias,
    [string]$Batch = '',
    [ValidateSet('acbs', 'no_access', 'not_acbs', 'any')][string]$Expect = 'any'
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root '.venv\Scripts\python.exe'
if (-not (Test-Path $python)) { throw "The project virtual environment was not found at $python" }
if (-not (Test-Path (Join-Path $root '.env'))) { throw 'The root .env was not found. It holds the GSYSTEM settings.' }

$arguments = @((Join-Path $PSScriptRoot 'real_check.py'), '--alias', $TnsAlias, '--expect', $Expect)
if ($Batch) { $arguments += @('--batch', $Batch) }

Push-Location $root
try {
    # The driver logs to stderr; that must not stop the script before the exit code is read.
    $ErrorActionPreference = 'Continue'
    & $python @arguments
    $code = $LASTEXITCODE
} finally {
    Pop-Location
}
if ($code -ne 0) { Write-Host "Phase 31 live check failed (exit $code)." -ForegroundColor Red; exit $code }
Write-Host 'Phase 31 live check passed.' -ForegroundColor Green
