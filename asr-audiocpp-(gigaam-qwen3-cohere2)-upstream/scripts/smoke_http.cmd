@echo off
rem Health + transcription smoke test for the merged image.
rem   scripts\smoke_http.cmd [audio.wav] [language]
rem Ports (override via env if containers run elsewhere):
rem   PORT_V4=8014  PORT_MULTI=8015  PORT_QWEN3=8000  PORT_COHERE=8024
rem Without an argument a short test tone is generated with ffmpeg if available
rem (a tone has no speech, so the transcript may be empty - it proves the API,
rem the engine and the decode path answer). Containers that are not running are
rem skipped.
setlocal EnableExtensions
set "WAV=%~1"
set "LANG=%~2"
if not defined LANG set "LANG=auto"
if not defined PORT_V4 set "PORT_V4=8014"
if not defined PORT_MULTI set "PORT_MULTI=8015"
if not defined PORT_QWEN3 set "PORT_QWEN3=8000"
if not defined PORT_COHERE set "PORT_COHERE=8024"

for %%P in (%PORT_V4% %PORT_MULTI% %PORT_QWEN3% %PORT_COHERE%) do (
    echo --- %%P health ---
    curl.exe -s -m 10 http://127.0.0.1:%%P%/health
    echo.
)

if defined WAV goto :transcribe

where ffmpeg >nul 2>nul
if errorlevel 1 (
    echo No audio file given and ffmpeg not found - skipping the transcription probe.
    exit /b 0
)
set "WAV=%TEMP%\shield-smoke-%RANDOM%.wav"
ffmpeg -hide_banner -loglevel error -y -f lavfi -i "sine=frequency=440:duration=1" ^
    -ar 16000 -ac 1 "%WAV%" >nul 2>&1
if errorlevel 1 (
    echo Could not create a test wav - skipping the transcription probe.
    exit /b 0
)

:transcribe
for %%P in (%PORT_V4% %PORT_MULTI% %PORT_QWEN3% %PORT_COHERE%) do (
    echo --- %%P transcribe ---
    curl.exe -s -m 180 -F "file=@%WAV%" -F "language=%LANG%" ^
        http://127.0.0.1:%%P%/v1/audio/transcriptions
    echo.
)
if "%~1"=="" del /q "%WAV%" 2>nul
