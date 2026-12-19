# Download Telegram models (tinyasr + tinylid) from Hugging Face / GitHub.
#   powershell -ExecutionPolicy Bypass -File scripts\download_model.ps1
#   powershell -ExecutionPolicy Bypass -File scripts\download_model.ps1 -Models uz,ru,lid
# Каждый файл проверяется по SHA256 (см. models\README.txt).
param(
    [string[]]$Models = @("uz", "ru", "lid"),
    [string]$OutDir = ""
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
if (-not $OutDir) { $OutDir = Join-Path $Root "models" }
New-Item -ItemType Directory -Force -Path $OutDir | Out-Null

$Files = @{
    "uz"  = @{ Name = "uz.tzf";       Url = "https://huggingface.co/LifeAi-dev/tinyasr/resolve/main/uz.tzf";       Size = 39151265; Sha = "1D792A998E99F902E9FB5222EFCBF9C0672BCD933F7B547F796DC5E29586058A" }
    "ru"  = @{ Name = "en-ru-uk.tzf"; Url = "https://huggingface.co/LifeAi-dev/tinyasr/resolve/main/en-ru-uk.tzf"; Size = 38257705; Sha = "78AB8BFDF294829DCC804EC9403283BB9CE4E69483EA59812C49EA5934B7EE69" }
}
$LidGz = "https://raw.githubusercontent.com/dkaraush/tinyasr/main/models/tinylid.bin.gz"
$LidHf = "https://huggingface.co/LifeAi-dev/tinyasr/resolve/main/tinylid.bin"
$LidSize = 4443098
$LidSha = "FD4535843D26625A3267B5CA269E145007C62188DA718672930BB409653E64BC"
$LidSizeV15 = 4438743
$LidShaV15 = "866DCBC28E0C02DF2EF06BED564D0B94CCB7C680BAA835FCC3F06AB01E7C123B"

function Test-Hash([string]$Path, [string]$Want) {
    if (-not (Test-Path $Path)) { return $false }
    $got = (Get-FileHash -Algorithm SHA256 -Path $Path).Hash.ToUpperInvariant()
    return $got -eq $Want.ToUpperInvariant()
}

foreach ($m in $Models) {
    $key = $m.ToLower()
    if ($key -eq "lid") {
        $dest = Join-Path $OutDir "tinylid.bin"
        if (Test-Hash $dest $LidSha) {
            Write-Host "OK (already present, SHA256 matches): tinylid.bin $LidSize bytes"
            continue
        }
        $gz = Join-Path $env:TEMP "tinylid.bin.gz"
        $got = $false
        try {
            Write-Host "Downloading $LidGz"
            Invoke-WebRequest -Uri $LidGz -OutFile $gz -UseBasicParsing
            $got = $true
        } catch {
            Write-Warning "Failed: $($_.Exception.Message)"
        }
        $wantSha = $LidSha
        $wantSize = $LidSize
        if ($got) {
            Write-Host "Unpacking tinylid.bin.gz ..."
            $in = [System.IO.File]::OpenRead($gz)
            try {
                $gzip = New-Object System.IO.Compression.GZipStream($in, [System.IO.Compression.CompressionMode]::Decompress)
                try {
                    $out = [System.IO.File]::Create($dest)
                    try { $gzip.CopyTo($out) } finally { $out.Dispose() }
                } finally { $gzip.Dispose() }
            } finally { $in.Dispose() }
            Remove-Item $gz -Force -ErrorAction SilentlyContinue
        } else {
            Write-Warning "GitHub is unavailable, trying Hugging Face (59 languages, v15)"
            Invoke-WebRequest -Uri $LidHf -OutFile $dest -UseBasicParsing
            $wantSha = $LidShaV15
            $wantSize = $LidSizeV15
        }
        $len = (Get-Item $dest).Length
        if (-not (Test-Hash $dest $wantSha)) {
            throw "SHA256 mismatch for tinylid.bin ($len bytes, expected $wantSize bytes / $wantSha). Delete the file and retry."
        }
        Write-Host "OK: tinylid.bin $len bytes, SHA256 matches"
        continue
    }
    if (-not $Files.ContainsKey($key)) {
        Write-Host "SKIP: unknown model '$m' (available: uz, ru, lid)"
        continue
    }
    $f = $Files[$key]
    $dest = Join-Path $OutDir $f.Name
    if (Test-Hash $dest $f.Sha) {
        Write-Host "OK (already present, SHA256 matches): $($f.Name) $($f.Size) bytes"
        continue
    }
    Write-Host "Downloading $($f.Name) ..."
    Invoke-WebRequest -Uri $f.Url -OutFile $dest -UseBasicParsing
    $len = (Get-Item $dest).Length
    if (-not (Test-Hash $dest $f.Sha)) {
        throw "SHA256 mismatch for $($f.Name) ($len bytes, expected $($f.Size) bytes / $($f.Sha)). Delete the file and retry."
    }
    Write-Host "OK: $($f.Name) $len bytes, SHA256 matches"
}

Write-Host ""
Write-Host "Done. Run one of:"
Write-Host "  scripts\run_container_lid.cmd   (LID, port 8012)"
Write-Host "  scripts\run_container_uz.cmd    (ASR uz, port 9004)"
Write-Host "  scripts\run_container_ru.cmd    (ASR ru/uk/en, port 9005)"
Write-Host "  scripts\run_both.cmd            (ASR 9004 + LID 8012 в одном контейнере)"
