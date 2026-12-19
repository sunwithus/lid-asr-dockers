@echo off
rem Build the unified (GPU + CPU) whisper-asr image.
rem Offline-friendly: uses local Docker layer cache, no registry pull.
rem For updated base images use build_image_online.cmd.
setlocal
set "ROOT=%~dp0.."
if not defined IMAGE set "IMAGE=whisper-asr:local"
cd /d "%ROOT%"
docker build -f Dockerfile -t %IMAGE% "%ROOT%"
if errorlevel 1 exit /b 1
echo Built %IMAGE% (from cache)
endlocal
