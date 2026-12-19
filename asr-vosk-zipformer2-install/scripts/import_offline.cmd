@echo off
setlocal
cd /d "%~dp0.."
set "TAR=docker\vosk-zipformer2-asr-cpu-local.tar"
if not exist "%TAR%" (
  echo ERROR: missing %TAR%
  exit /b 1
)
docker load -i "%TAR%"
endlocal