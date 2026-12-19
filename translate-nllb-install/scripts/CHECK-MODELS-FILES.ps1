$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
$ok = $true

function Check-File([string]$Path, [long]$MinBytes) {
    if (-not (Test-Path $Path)) {
        Write-Host "MISSING: $Path"
        return $false
    }
    $len = (Get-Item $Path).Length
    if ($len -lt $MinBytes) {
        Write-Host "TOO SMALL ($len < $MinBytes): $Path"
        return $false
    }
    Write-Host "OK ($len): $Path"
    return $true
}

Write-Host "=== Required (GlotLID) ==="
$ok = (Check-File (Join-Path $Root "models\GlotLID\model_v3.bin") 50MB) -and $ok

Write-Host "`n=== NLLB variants (optional per size) ==="
$variants = @(
    @{ Name = "600M"; Dir = "nllb-200-distilled-600M-ct2"; Min = 100MB },
    @{ Name = "1.3B"; Dir = "nllb-200-1.3B-ct2"; Min = 200MB },
    @{ Name = "3.3B int8"; Dir = "nllb-200-3.3B-ct2"; Min = 500MB },
    @{ Name = "3.3B float16"; Dir = "nllb-200-3.3B-ct2-float16"; Min = 1GB }
)
foreach ($v in $variants) {
    $bin = Join-Path $Root ("models\{0}\model.bin" -f $v.Dir)
    $tok = Join-Path $Root ("models\{0}\tokenizer_config.json" -f $v.Dir)
    if (Test-Path $bin) {
        $ok = (Check-File $bin $v.Min) -and $ok
        $ok = (Check-File $tok 100) -and $ok
    } else {
        Write-Host "SKIP (not downloaded): $($v.Name) -> $bin"
    }
}

if (-not $ok) { exit 1 }
Write-Host "`nCheck done."
