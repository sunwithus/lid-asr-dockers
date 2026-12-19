# Robust download of NLLB HF weights via curl (resume), then CT2 convert.
param(
    [ValidateSet("1.3B", "3.3B", "600M")]
    [string]$Variant = "1.3B",
    [ValidateSet("float16", "int8", "float32")]
    [string]$Quantization = ""
)
# 3.3B: по умолчанию int8 (меньше RAM при convert + безопаснее на 8GB VRAM)
if (-not $Quantization) {
    if ($Variant -eq "3.3B") { $Quantization = "int8" } else { $Quantization = "float16" }
}
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
$Models = Join-Path $Root "models"

$map = @{
    "600M" = @{
        Repo = "facebook/nllb-200-distilled-600M"
        HfDir = "_hf_nllb-200-distilled-600M"
        Ct2Dir = "nllb-200-distilled-600M-ct2"
        Files = @("pytorch_model.bin")
    }
    "1.3B" = @{
        Repo = "facebook/nllb-200-1.3B"
        HfDir = "_hf_nllb-200-1.3B"
        Ct2Dir = "nllb-200-1.3B-ct2"
        Files = @("pytorch_model.bin")
    }
    "3.3B" = @{
        Repo = "facebook/nllb-200-3.3B"
        HfDir = "_hf_nllb-200-3.3B"
        Ct2Dir = "nllb-200-3.3B-ct2"
        Files = @(
            "pytorch_model-00001-of-00003.bin",
            "pytorch_model-00002-of-00003.bin",
            "pytorch_model-00003-of-00003.bin",
            "pytorch_model.bin.index.json"
        )
    }
}

$m = $map[$Variant]
$dst = Join-Path $Models $m.HfDir
$ct2 = Join-Path $Models $m.Ct2Dir
New-Item -ItemType Directory -Force -Path $dst, $ct2 | Out-Null
$base = "https://huggingface.co/$($m.Repo)/resolve/main"

$small = @(
    "config.json", "generation_config.json", "sentencepiece.bpe.model",
    "special_tokens_map.json", "tokenizer.json", "tokenizer_config.json", "README.md"
)

function Get-File([string]$Name, [long]$MinBytes = 100) {
    $out = Join-Path $dst $Name
    if ((Test-Path $out) -and ((Get-Item $out).Length -ge $MinBytes)) {
        Write-Host "OK $Name ($((Get-Item $out).Length))"
        return
    }
    Write-Host "GET $Name ..."
    & curl.exe -L --retry 10 --retry-delay 3 -C - --progress-bar -o $out "$base/$Name"
    if ($LASTEXITCODE -ne 0) { throw "curl failed for $Name exit=$LASTEXITCODE" }
    if (-not (Test-Path $out) -or (Get-Item $out).Length -lt $MinBytes) {
        throw "download too small: $out"
    }
    Write-Host "saved $Name ($((Get-Item $out).Length))"
}

foreach ($f in $small) { Get-File $f 50 }
foreach ($f in $m.Files) {
    $min = if ($f -like "*.bin") { 100MB } else { 50 }
    Get-File $f $min
}

Write-Host "CT2 convert $Variant -> $ct2 ($Quantization)"
$env:PYTHONIOENCODING = "utf-8"
$loadFp16 = if ($Variant -eq "3.3B") { "True" } else { "False" }
$py = @"
from pathlib import Path
import shutil
from ctranslate2.converters.transformers import TransformersConverter
tmp = Path(r'$dst')
out = Path(r'$ct2')
if out.exists():
    for p in list(out.iterdir()):
        if p.is_file(): p.unlink()
        elif p.is_dir(): shutil.rmtree(p)
conv = TransformersConverter(str(tmp), load_as_float16=$loadFp16)
conv.convert(str(out), quantization='$Quantization', force=True)
for name in ('tokenizer_config.json','tokenizer.json','sentencepiece.bpe.model','special_tokens_map.json','generation_config.json'):
    src = tmp / name
    if src.is_file():
        shutil.copy2(src, out / name)
(out / 'MODEL_ID.txt').write_text('$($m.Repo)\n', encoding='utf-8')
print('ready', out, (out/'model.bin').stat().st_size)
"@
py -3 -c $py
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
Write-Host "DONE $Variant"
