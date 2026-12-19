@echo off
setlocal
cd /d "%~dp0.."
if not defined IMAGE set "IMAGE=whisper-asr:local"
if not exist docker mkdir docker
docker save -o "docker\whisper-asr-local.tar" %IMAGE%
if errorlevel 1 exit /b 1
echo OK: docker\whisper-asr-local.tar
endlocal
