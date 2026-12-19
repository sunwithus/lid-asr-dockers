@echo off
rem Smoke test of the Shield ASR API on both ports (non-GPU, no models needed).
rem Generates a 1 s 16 kHz sine WAV with ffmpeg (inside a throwaway container
rem is not needed: any WAV on the host works; we synthesize one on the host if
rem ffmpeg is available, otherwise the request part is skipped).
setlocal EnableExtensions
set "WAV=%TEMP%\shield-smoke-%RANDOM%.wav"

echo --- 8014 v4 ---
curl.exe -s -m 10 http://127.0.0.1:8014/health
echo.
echo --- 8015 multi-v2 ---
curl.exe -s -m 10 http://127.0.0.1:8015/health
echo.

where ffmpeg >nul 2>nul
if errorlevel 1 (
    echo ffmpeg not found on host - skipping the transcription probe.
    exit /b 0
)

ffmpeg -hide_banner -loglevel error -y -f lavfi -i "sine=frequency=440:duration=1" ^
    -ar 16000 -ac 1 "%WAV%" >nul 2>&1
if errorlevel 1 (
    echo Could not create %WAV% - skipping the transcription probe.
    exit /b 0
)

echo --- 8014 transcribe ---
curl.exe -s -m 120 -F "file=@%WAV%" -F "language=ru" ^
    http://127.0.0.1:8014/v1/audio/transcriptions
echo.
echo --- 8015 transcribe ---
curl.exe -s -m 120 -F "file=@%WAV%" -F "language=auto" ^
    http://127.0.0.1:8015/v1/audio/transcriptions
echo.
del /q "%WAV%" 2>nul
