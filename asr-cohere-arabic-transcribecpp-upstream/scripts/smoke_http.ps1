param(
    [string]$BaseUrl = "http://127.0.0.1:8022",
    [string]$Audio = ""
)

$ErrorActionPreference = "Stop"

Write-Host "== health =="
$health = Invoke-RestMethod -Method Get -Uri "$BaseUrl/health" -TimeoutSec 30
$health | ConvertTo-Json -Depth 6

Write-Host "== openapi =="
$openapi = Invoke-RestMethod -Method Get -Uri "$BaseUrl/openapi.json" -TimeoutSec 30
Write-Host ("openapi paths: " + (($openapi.paths.PSObject.Properties.Name) -join ", "))

if ($Audio -and (Test-Path $Audio)) {
    Write-Host "== transcription =="
    $curl = Get-Command curl.exe -ErrorAction SilentlyContinue
    if (-not $curl) { throw "curl.exe not found; install curl or run the request manually" }
    & $curl.Source -sS -X POST "$BaseUrl/v1/audio/transcriptions" `
        -F "file=@$Audio" `
        -F "language=ar" `
        -F "word_timestamps=false" `
        -F "vad_filter=true"
    Write-Host ""
} else {
    Write-Host "== transcription skipped (pass -Audio path\to\file.wav) =="
}
