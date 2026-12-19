param(
    [string]$BaseUrl = "http://127.0.0.1:2712",
    [string]$Wav = ""
)
$h = Invoke-RestMethod -Uri "$BaseUrl/health" -TimeoutSec 30
$h | ConvertTo-Json
if ($Wav -and (Test-Path $Wav)) {
    curl.exe -s -F "file=@$Wav" -F "vad_filter=true" "$BaseUrl/v1/audio/transcriptions"
}