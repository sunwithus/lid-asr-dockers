@echo off
setlocal
cd /d "%~dp0.."
docker load -i "docker\whisper-asr-local.tar"
if errorlevel 1 exit /b 1
echo Loaded whisper-asr:local
endlocal
