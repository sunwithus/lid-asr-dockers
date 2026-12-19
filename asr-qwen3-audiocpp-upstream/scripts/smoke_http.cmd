@echo off
rem Health + transcription smoke test.
rem   scripts\smoke_http.cmd [audio.wav] [language]
rem Override ports with set PORT_GPU=... / set PORT_CPU=... (default 8000 for both;
rem set PORT_CPU=8001 etc. when the CPU variant runs beside the GPU one).
rem Without an argument a short test tone is generated with ffmpeg if available
rem (a tone has no speech, so the transcript may be empty - it proves the API,
rem the engine and the decode path answer).
setlocal EnableExtensions
set "WAV=%~1"
set "LANG=%~2"
if not defined LANG set "LANG=auto"
if not defined PORT_GPU set "PORT_GPU=8000"
if not defined PORT_CPU set "PORT_CPU=8000"

echo --- %PORT_GPU% GPU ---
curl.exe -s -m 10 http://127.0.0.1:%PORT_GPU%/health
echo.
echo --- %PORT_CPU% CPU ---
curl.exe -s -m 10 http://127.0.0.1:%PORT_CPU%/health
echo.

if defined WAV goto :transcribe

where ffmpeg >nul 2>nul
if errorlevel 1 (
    echo No audio file given and ffmpeg not found - skipping the transcription probe.
    exit /b 0
)
set "WAV=%TEMP%\qwen3-smoke-%RANDOM%.wav"
ffmpeg -hide_banner -loglevel error -y -f lavfi -i "sine=frequency=440:duration=1" ^
    -ar 16000 -ac 1 "%WAV%" >nul 2>&1
if errorlevel 1 (
    echo Could not create a test wav - skipping the transcription probe.
    exit /b 0
)

:transcribe
echo --- %PORT_GPU% transcribe ---
curl.exe -s -m 600 -F "file=@%WAV%" -F "language=%LANG%" http://127.0.0.1:%PORT_GPU%/v1/audio/transcriptions
echo.
echo --- %PORT_CPU% transcribe ---
curl.exe -s -m 600 -F "file=@%WAV%" -F "language=%LANG%" http://127.0.0.1:%PORT_CPU%/v1/audio/transcriptions
echo.
