#requires -Version 5.1
<#
.SYNOPSIS
Run on a computer WITH internet: downloads the llama.cpp CPU program and the GGUF model files for Oracle Sentinel's
local CPU model (LOCAL_LLM=code), checks each against the publisher's SHA-256, and writes a folder with
manifest.json to copy to the target (which has no internet).

.EXAMPLE
.\llm_local\Prepare-CpuModel.ps1 -ListOnly
.EXAMPLE
.\llm_local\Prepare-CpuModel.ps1
.EXAMPLE
.\llm_local\Prepare-CpuModel.ps1 -Model 1.5b -NoEmbed -OutDir E:\sentinel-cpu-model

.DESCRIPTION
Sources (HTTPS only):
  - llama.cpp Windows CPU build: GitHub release asset *-bin-win-cpu-x64.zip of ggml-org/llama.cpp. By default the
    newest build (tag bNNNNN, published as a pre-release) that is at least -MinAgeDays (14) old, so a build that was
    just published is not used; -LlamaTag bNNNNN picks one exactly. GitHub publishes a sha256 digest for each asset;
    it is compared.
  - Chat model: Qwen's own repository Qwen/Qwen2.5-Coder-<size>-Instruct-GGUF on Hugging Face, quantisation Q4_K_M
    (all parts, if the file is split). Hugging Face publishes a sha256 for each large file; it is compared.
  - Embedding model (unless -NoEmbed): nomic-ai/nomic-embed-text-v1.5-GGUF, file nomic-embed-text-v1.5.Q8_0.gguf.
The script stops on any hash mismatch. -ListOnly shows what would be downloaded (names, sizes, hashes) and
downloads nothing. Then copy the output folder to the target and use Admin > Local CPU model > Import from folder.
#>
[CmdletBinding()]
param(
    [ValidateSet('1.5b', '3b', '7b')]
    [string]$Model = '3b',
    [switch]$NoEmbed,
    [string]$LlamaTag = 'latest',
    [ValidateRange(0, 365)]
    [int]$MinAgeDays = 14,
    [string]$OutDir = (Join-Path (Get-Location) 'sentinel-cpu-model'),
    [switch]$ListOnly
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
$Headers = @{ 'User-Agent' = 'sentinel-cpu-model-prepare' }

function Get-Json([string]$Url) { return Invoke-RestMethod -Uri $Url -Headers $Headers -UseBasicParsing }

function Get-HfFiles([string]$Repo, [string]$Like) {
    $Tree = Get-Json "https://huggingface.co/api/models/$Repo/tree/main"
    $Found = @($Tree | Where-Object { $_.type -eq 'file' -and $_.path -like $Like })
    if ($Found.Count -eq 0) { throw "No file like $Like in $Repo." }
    return $Found | ForEach-Object {
        $Sha = if ($_.PSObject.Properties.Name -contains 'lfs' -and $_.lfs) { [string]$_.lfs.oid } else { '' }
        [pscustomobject]@{
            Name = $_.path; Size = [int64]$_.size; Sha256 = $Sha.ToLower()
            Url = "https://huggingface.co/$Repo/resolve/main/$($_.path)"
        }
    } | Sort-Object Name
}

function Save-Checked($Item, [string]$Path) {
    Write-Host ("Downloading {0} ({1:N0} MB)" -f $Item.Name, ($Item.Size / 1MB))
    Invoke-WebRequest -Uri $Item.Url -OutFile $Path -Headers $Headers -UseBasicParsing
    $Actual = (Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash.ToLower()
    if ($Item.Sha256 -and $Actual -ne $Item.Sha256) {
        Remove-Item -LiteralPath $Path -Force
        throw "SHA-256 of $($Item.Name) differs from the publisher's. The file was removed."
    }
    if (-not $Item.Sha256) { Write-Warning "$($Item.Name): the publisher shows no SHA-256; recorded $Actual" }
    return $Actual
}

Write-Host "`n1. Resolving the files" -ForegroundColor Cyan
if ($LlamaTag -eq 'latest') {
    $Cutoff = (Get-Date).ToUniversalTime().AddDays(-$MinAgeDays)
    $Release = $null
    foreach ($Page in 1..10) {
        # Windows PowerShell returns a JSON array as one object; assigning it without @() keeps it a flat array.
        $Batch = Get-Json "https://api.github.com/repos/ggml-org/llama.cpp/releases?per_page=100&page=$Page"
        if (@($Batch).Count -eq 0) { break }
        $Release = $Batch | Where-Object {
            $_.tag_name -match '^b\d+$' -and ([datetime]$_.published_at).ToUniversalTime() -le $Cutoff -and
            @($_.assets | Where-Object { $_.name -like '*bin-win-cpu-x64.zip' }).Count -gt 0
        } | Select-Object -First 1
        if ($Release) { break }
    }
    if (-not $Release) { throw "No llama.cpp build older than $MinAgeDays days with a Windows CPU zip was found." }
} else {
    $Release = Get-Json "https://api.github.com/repos/ggml-org/llama.cpp/releases/tags/$LlamaTag"
}
$Asset = @($Release.assets | Where-Object { $_.name -like '*bin-win-cpu-x64.zip' }) | Select-Object -First 1
if (-not $Asset) { throw "Release $($Release.tag_name) has no *bin-win-cpu-x64.zip asset. Choose another -LlamaTag." }
$AssetSha = if ($Asset.PSObject.Properties.Name -contains 'digest' -and $Asset.digest) { ([string]$Asset.digest -replace '^sha256:', '').ToLower() } else { '' }
$Runtime = [pscustomobject]@{ Name = $Asset.name; Size = [int64]$Asset.size; Sha256 = $AssetSha; Url = $Asset.browser_download_url }

$Repo = @{ '1.5b' = 'Qwen/Qwen2.5-Coder-1.5B-Instruct-GGUF'; '3b' = 'Qwen/Qwen2.5-Coder-3B-Instruct-GGUF'; '7b' = 'Qwen/Qwen2.5-Coder-7B-Instruct-GGUF' }[$Model]
$ChatFiles = @(Get-HfFiles $Repo '*q4_k_m*.gguf')
$EmbedFiles = if ($NoEmbed) { @() } else { @(Get-HfFiles 'nomic-ai/nomic-embed-text-v1.5-GGUF' 'nomic-embed-text-v1.5.Q8_0.gguf') }

Write-Host ("llama.cpp {0} ({4:yyyy-MM-dd}): {1} ({2:N0} MB) sha256 {3}" -f $Release.tag_name, $Runtime.Name, ($Runtime.Size / 1MB), $(if ($Runtime.Sha256) { $Runtime.Sha256 } else { 'not published' }), [datetime]$Release.published_at)
foreach ($Item in @($ChatFiles + $EmbedFiles)) {
    Write-Host ("{0} ({1:N0} MB) sha256 {2}" -f $Item.Name, ($Item.Size / 1MB), $(if ($Item.Sha256) { $Item.Sha256 } else { 'not published' }))
}
$Total = ($Runtime.Size + (@($ChatFiles + $EmbedFiles) | Measure-Object -Property Size -Sum).Sum) / 1GB
Write-Host ("Total download: {0:N2} GB" -f $Total)
$FirstChat = $ChatFiles[0].Name
if ($ListOnly) {
    Write-Host "`nList only: nothing was downloaded." -ForegroundColor Green
    $EmbedNote = if ($NoEmbed) { ' and CODE_LLM_EMBED_FILE= (empty)' } else { '' }
    Write-Host "On the target set CODE_LLM_MODEL_FILE=$FirstChat$EmbedNote"
    return
}

Write-Host "`n2. Downloading and checking" -ForegroundColor Cyan
# A full path, so the names written to manifest.json are relative to the folder whatever -OutDir looked like.
if (-not [IO.Path]::IsPathRooted($OutDir)) { $OutDir = Join-Path (Get-Location).Path $OutDir }
$OutDir = [IO.Path]::GetFullPath($OutDir).TrimEnd('\')
New-Item -ItemType Directory -Force -Path $OutDir | Out-Null
$Manifest = New-Object System.Collections.ArrayList
$Zip = Join-Path ([IO.Path]::GetTempPath()) $Runtime.Name
Save-Checked $Runtime $Zip | Out-Null
$Unpacked = Join-Path ([IO.Path]::GetTempPath()) ('llama-' + [guid]::NewGuid())
Expand-Archive -LiteralPath $Zip -DestinationPath $Unpacked
$Server = Get-ChildItem -LiteralPath $Unpacked -Recurse -Filter 'llama-server.exe' | Select-Object -First 1
if (-not $Server) { throw 'The llama.cpp zip has no llama-server.exe.' }
$RuntimeDir = Join-Path $OutDir 'llama.cpp'
New-Item -ItemType Directory -Force -Path $RuntimeDir | Out-Null
Copy-Item -Path (Join-Path $Server.DirectoryName '*') -Destination $RuntimeDir -Recurse -Force
Remove-Item -LiteralPath $Zip, $Unpacked -Recurse -Force
foreach ($File in Get-ChildItem -LiteralPath $RuntimeDir -Recurse -File) {
    $Relative = 'llama.cpp/' + ($File.FullName.Substring($RuntimeDir.Length + 1) -replace '\\', '/')
    [void]$Manifest.Add([ordered]@{
        name = $Relative; role = 'runtime'; size = $File.Length
        sha256 = (Get-FileHash -LiteralPath $File.FullName -Algorithm SHA256).Hash.ToLower()
        source = "$($Runtime.Url) ($($Release.tag_name))"
    })
}
foreach ($Item in $ChatFiles) {
    $Sha = Save-Checked $Item (Join-Path $OutDir $Item.Name)
    [void]$Manifest.Add([ordered]@{ name = $Item.Name; role = 'model'; size = $Item.Size; sha256 = $Sha; source = $Item.Url })
}
foreach ($Item in $EmbedFiles) {
    $Sha = Save-Checked $Item (Join-Path $OutDir $Item.Name)
    [void]$Manifest.Add([ordered]@{ name = $Item.Name; role = 'embed'; size = $Item.Size; sha256 = $Sha; source = $Item.Url })
}
$Document = [ordered]@{
    created = (Get-Date).ToString('o'); llama_tag = $Release.tag_name; model = $Model; files = $Manifest
}
# UTF-8 without a byte-order mark (Set-Content -Encoding UTF8 adds one in Windows PowerShell 5.1).
$ManifestPath = Join-Path (Resolve-Path -LiteralPath $OutDir).Path 'manifest.json'
[IO.File]::WriteAllText($ManifestPath, ($Document | ConvertTo-Json -Depth 5), (New-Object Text.UTF8Encoding $false))

$Resolved = (Resolve-Path -LiteralPath $OutDir).Path
Write-Host "`nDone: $Resolved" -ForegroundColor Green
if ($Resolved -eq (Join-Path (Split-Path -Parent $PSScriptRoot) 'models')) {
    Write-Host "The files are in the project's models folder: copy the project (with models\) to the target, then run"
    Write-Host ".\llm_local\Test-LocalStack.ps1 -NoDownload, or use Admin > Local CPU model > Check files > Start."
} else {
    Write-Host "Copy the folder to the target, then Admin > Local CPU model > Import from folder."
}
$EmbedNote = if ($NoEmbed) { ', CODE_LLM_EMBED_FILE= (empty)' } else { '' }
Write-Host "Target settings: LOCAL_LLM=code, CODE_LLM_MODEL_FILE=$FirstChat$EmbedNote"
