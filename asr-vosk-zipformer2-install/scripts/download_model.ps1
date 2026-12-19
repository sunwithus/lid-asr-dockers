# alphacep/vosk-model-tajik (0.63) + Silero VAD v6 (silero_vad_v6.onnx, не HTML-заглушка).
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
$Models = Join-Path $Root "models"
$DestDir = Join-Path $Models "vosk-model-tajik-0.63"
$VadDir = Join-Path $Models "vad"
$VadDest = Join-Path $VadDir "silero_vad_v6.onnx"
$SherpaVadUrl = "https://github.com/snakers4/silero-vad/raw/refs/tags/v6.3/src/silero_vad/data/silero_vad.onnx"
New-Item -ItemType Directory -Force -Path $VadDir | Out-Null

function Test-OnnxFile([string]$Path) {
    if (-not (Test-Path $Path)) { return $false }
    $head = [System.IO.File]::ReadAllBytes($Path)[0..63]
    $ascii = [System.Text.Encoding]::ASCII.GetString($head)
    return ($ascii -notmatch '<!DOCTYPE|<html')
}

function Sync-SileroVad {
    if (Test-OnnxFile $VadDest) {
        Write-Host "VAD OK: $VadDest ($((Get-Item $VadDest).Length) bytes)"
        return
    }
    if (Test-Path $VadDest) {
        Remove-Item $VadDest -Force
        Write-Host "Removed invalid VAD (was HTML or corrupt)"
    }
    Write-Host "Downloading Silero VAD v6 silero_vad_v6.onnx ..."
    curl.exe -4 -L --retry 5 -o $VadDest $SherpaVadUrl
    if (-not (Test-OnnxFile $VadDest)) {
        throw "Downloaded VAD is still invalid: $VadDest"
    }
    Write-Host "VAD OK: $VadDest"
}

function Get-HfRepo {
    New-Item -ItemType Directory -Force -Path $DestDir | Out-Null
    if (Test-Path (Join-Path $DestDir "am-onnx\encoder.onnx")) {
        Write-Host "Already present: $DestDir"
        return
    }
    $hf = Get-Command hf -ErrorAction SilentlyContinue
    if ($hf) {
        & $hf.Source download alphacep/vosk-model-tajik --local-dir $DestDir
        return
    }
    Write-Host "hf CLI not found — pip install huggingface_hub; hf download alphacep/vosk-model-tajik --local-dir `"$DestDir`""
}

Sync-SileroVad
Get-HfRepo