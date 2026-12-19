# Smoke test for the combined image (ASR tinyasr or LID tinylid).
# The engine is detected from /health, so the same script works for SERVICE=asr, lid and both.
#   powershell -ExecutionPolicy Bypass -File scripts\smoke_http.ps1
#   powershell -ExecutionPolicy Bypass -File scripts\smoke_http.ps1 -BaseUrl http://127.0.0.1:9005 -Audio D:\audio\ru.mp3
param(
    [string]$BaseUrl = "http://127.0.0.1:9004",
    [string]$Audio = ""
)

$ErrorActionPreference = "Stop"
$curl = "curl.exe"
$fail = 0

function Check([string]$Name, [string]$Url, [int]$Want) {
    $code = & $curl -s -o NUL -w "%{http_code}" -L --max-time 60 $Url
    if ("$code" -eq "$Want") { Write-Host "OK   $Name -> $code" }
    else { Write-Host "FAIL $Name -> $code (expected $Want)"; $script:fail++ }
}

Write-Host "== $BaseUrl =="
$rootCode = & $curl -s -o NUL -w "%{http_code}" --max-time 30 "$BaseUrl/"
if ("$rootCode" -eq "307" -or "$rootCode" -eq "302" -or "$rootCode" -eq "301" -or "$rootCode" -eq "200") {
    Write-Host "OK   GET / -> $rootCode (redirect to /docs)"
} else { Write-Host "FAIL GET / -> $rootCode"; $fail++ }

Check "GET /health" "$BaseUrl/health" 200
Check "GET /docs" "$BaseUrl/docs" 200
Check "GET /openapi.json" "$BaseUrl/openapi.json" 200
Check "GET /v1/languages" "$BaseUrl/v1/languages" 200

Write-Host ""
Write-Host "== /health =="
$healthRaw = & $curl -s --max-time 30 "$BaseUrl/health"
Write-Host $healthRaw
$engine = ""
try { $engine = ($healthRaw | ConvertFrom-Json).engine } catch { }
Write-Host "engine: $engine"

if ($Audio) {
    if (-not (Test-Path $Audio)) { Write-Host "FAIL: file not found: $Audio"; exit 1 }
    Write-Host ""
    if ($engine -eq "tinylid") {
        Write-Host "== POST /v1/audio/language-detection ($Audio) =="
        & $curl -s --max-time 300 -X POST "$BaseUrl/v1/audio/language-detection" -F "file=@$Audio"
    } else {
        Write-Host "== POST /v1/audio/transcriptions ($Audio) =="
        & $curl -s --max-time 600 -X POST "$BaseUrl/v1/audio/transcriptions" -F "file=@$Audio" -F "language=auto" -F "word_timestamps=true"
    }
    Write-Host ""
} else {
    Write-Host "Hint: -Audio path\to\file.mp3 also tests recognition / language detection."
}

if ($fail -gt 0) { exit 1 }
Write-Host "All checks passed."
