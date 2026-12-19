param(
    [ValidateSet("float16", "int8", "float32")]
    [string]$Quantization = "float16",
    [string]$Variants = "600M,1.3B,3.3B",
    [switch]$SkipGlotLid,
    [switch]$SkipNllb,
    [switch]$UseCurl
)
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot

# Для больших весов (1.3B/3.3B) при зависании HF hub:
#   scripts\download_nllb_curl.ps1 -Variant 1.3B
#   scripts\download_nllb_curl.ps1 -Variant 3.3B
if ($UseCurl) {
    foreach ($v in ($Variants -split ",")) {
        $v = $v.Trim()
        if ($v -eq "") { continue }
        & powershell -ExecutionPolicy Bypass -File (Join-Path $PSScriptRoot "download_nllb_curl.ps1") -Variant $v -Quantization $Quantization
        if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    }
    if (-not $SkipGlotLid) {
        $pyScript = Join-Path $PSScriptRoot "download_models.py"
        $pyArgs = @($pyScript, "--root", $Root, "--skip-nllb")
        $py = Get-Command py -ErrorAction SilentlyContinue
        if ($py) { & py -3 @pyArgs } else { & python @pyArgs }
    }
    exit $LASTEXITCODE
}

$pyScript = Join-Path $PSScriptRoot "download_models.py"
$args = @($pyScript, "--root", $Root, "--quantization", $Quantization, "--variants", $Variants)
if ($SkipGlotLid) { $args += "--skip-glotlid" }
if ($SkipNllb) { $args += "--skip-nllb" }
$py = Get-Command py -ErrorAction SilentlyContinue
if ($py) { & py -3 @args } else { & python @args }
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
