<#
.SYNOPSIS
  Encrypts a password the way ACBS Sentinel (and Oracle Sentinel) decrypt it: Fernet, with SECRET_KEY.
  Pure PowerShell. Python is not needed.

.DESCRIPTION
  A Fernet token holds a random IV and the time it was made, so each run prints a different token.
  Every token made with the same SECRET_KEY decrypts to the same password, so any of them can go in .env.
  The password is never printed.

.PARAMETER Password
  The password as a SecureString. Without it, the script asks for it.

.PARAMETER SecretKey
  The Fernet key. Defaults to SECRET_KEY in the .env file.

.PARAMETER EnvFile
  Defaults to ACBSEOD\.env.

.PARAMETER EnvName
  For example ACBS_PASSWORD: writes the token to that line of the .env file instead of printing it.

.PARAMETER NewKey
  Prints a new Fernet key for SECRET_KEY and stops. Passwords encrypted with the old key must be encrypted again.

.EXAMPLE
  .\ACBSEOD\scripts\Protect-AcbsPassword.ps1
  Asks for the password and prints the token.

.EXAMPLE
  .\ACBSEOD\scripts\Protect-AcbsPassword.ps1 -EnvName ACBS_PASSWORD
  Asks for the password and writes the token to ACBS_PASSWORD in ACBSEOD\.env.
#>
param(
    [securestring]$Password,
    [string]$SecretKey,
    [string]$EnvFile = (Join-Path (Split-Path $PSScriptRoot -Parent) '.env'),
    [ValidatePattern('^[A-Z][A-Z0-9_]*$')][string]$EnvName,
    [switch]$NewKey
)

$ErrorActionPreference = 'Stop'

function ConvertTo-Base64Url([byte[]]$Bytes) {
    return [Convert]::ToBase64String($Bytes).Replace('+', '-').Replace('/', '_')
}

function ConvertFrom-Base64Url([string]$Text) {
    $value = $Text.Trim().Replace('-', '+').Replace('_', '/')
    while ($value.Length % 4) { $value += '=' }
    return [Convert]::FromBase64String($value)
}

function Get-RandomBytes([int]$Count) {
    $bytes = New-Object byte[] $Count
    $rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    try { $rng.GetBytes($bytes) } finally { $rng.Dispose() }
    return $bytes
}

if ($NewKey) {
    ConvertTo-Base64Url (Get-RandomBytes 32)
    return
}

if (-not $SecretKey) {
    if (-not (Test-Path $EnvFile)) { throw "No -SecretKey given and $EnvFile does not exist." }
    $line = Get-Content $EnvFile | Where-Object { $_ -match '^SECRET_KEY=' } | Select-Object -First 1
    if (-not $line) { throw "SECRET_KEY is not set in $EnvFile." }
    $SecretKey = $line.Substring('SECRET_KEY='.Length).Trim()
}

try { $key = ConvertFrom-Base64Url $SecretKey } catch { throw 'SECRET_KEY is not valid base64url.' }
if ($key.Length -ne 32) { throw 'SECRET_KEY must be a Fernet key: 32 bytes, base64url-encoded.' }
$signingKey = [byte[]]$key[0..15]
$encryptionKey = [byte[]]$key[16..31]

if (-not $Password) { $Password = Read-Host 'Password to encrypt' -AsSecureString }
$pointer = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($Password)
try {
    $plain = [Text.Encoding]::UTF8.GetBytes([Runtime.InteropServices.Marshal]::PtrToStringBSTR($pointer))
} finally {
    [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($pointer)
}
if ($plain.Length -eq 0) { throw 'The password is empty.' }

# Fernet: 0x80 | time (8 bytes, big-endian) | IV (16) | AES-128-CBC ciphertext | HMAC-SHA256 of all before it
$time = [BitConverter]::GetBytes([long][DateTimeOffset]::UtcNow.ToUnixTimeSeconds())
if ([BitConverter]::IsLittleEndian) { [Array]::Reverse($time) }

$aes = [System.Security.Cryptography.Aes]::Create()
try {
    $aes.Mode = [System.Security.Cryptography.CipherMode]::CBC
    $aes.Padding = [System.Security.Cryptography.PaddingMode]::PKCS7
    $aes.Key = $encryptionKey
    $aes.GenerateIV()
    $iv = $aes.IV
    $encryptor = $aes.CreateEncryptor()
    try { $cipher = $encryptor.TransformFinalBlock($plain, 0, $plain.Length) } finally { $encryptor.Dispose() }
} finally {
    $aes.Dispose()
    [Array]::Clear($plain, 0, $plain.Length)
}

$body = New-Object System.Collections.Generic.List[byte]
$body.Add([byte]0x80)
$body.AddRange([byte[]]$time)
$body.AddRange([byte[]]$iv)
$body.AddRange([byte[]]$cipher)
$hmac = New-Object System.Security.Cryptography.HMACSHA256 (, $signingKey)
try { $signature = $hmac.ComputeHash($body.ToArray()) } finally { $hmac.Dispose() }
$body.AddRange([byte[]]$signature)
$token = ConvertTo-Base64Url $body.ToArray()

if (-not $EnvName) {
    $token
    return
}

if (-not (Test-Path $EnvFile)) { throw "$EnvFile does not exist." }
$lines = [System.Collections.Generic.List[string]](Get-Content $EnvFile)
$index = -1
for ($i = 0; $i -lt $lines.Count; $i++) {
    if ($lines[$i] -match "^$EnvName=") { $index = $i; break }
}
if ($index -ge 0) { $lines[$index] = "$EnvName=$token" } else { $lines.Add("$EnvName=$token") }
# UTF-8 without a byte-order mark, as the backend reads it.
[System.IO.File]::WriteAllLines((Resolve-Path $EnvFile), $lines, (New-Object System.Text.UTF8Encoding $false))
Write-Host "$EnvName in $EnvFile now holds the encrypted password. Restart the ACBS Sentinel API to use it."
