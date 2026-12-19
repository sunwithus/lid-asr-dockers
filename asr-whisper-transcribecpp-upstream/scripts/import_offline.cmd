@echo off
setlocal
cd /d "%~dp0.."
if not exist docker\whisper-transcribecpp-upstream.tar (
  echo ERROR: docker\whisper-transcribecpp-upstream.tar not found
  exit /b 1
)
docker load -i "docker\whisper-transcribecpp-upstream.tar"
if errorlevel 1 exit /b 1
echo Loaded whisper-transcribecpp:upstream
endlocal
