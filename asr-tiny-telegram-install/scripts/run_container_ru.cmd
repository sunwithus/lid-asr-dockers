@echo off
REM ASR, Russian model (en-ru-uk.tzf): port 9005, container tinyasr-ru.
setlocal
cd /d "%~dp0.."
set "ROOT=%CD%"

if not exist "%ROOT%\models\en-ru-uk.tzf" (
  echo ERROR: model not found: %ROOT%\models\en-ru-uk.tzf
  echo Download: powershell -ExecutionPolicy Bypass -File scripts\download_model.ps1
  exit /b 1
)

docker rm -f tinyasr-ru >nul 2>nul
docker run --name tinyasr-ru -d --restart unless-stopped --init --stop-timeout 30 ^
  --memory 2g --shm-size 256m ^
  --log-opt max-size=10m --log-opt max-file=3 ^
  -p 9005:9004 ^
  -e SERVICE=asr ^
  -e PORT=9004 ^
  -e ASR_MODEL_PATH=/models/en-ru-uk.tzf ^
  -e ASR_MODEL_NAME=tinyasr-en-ru-uk ^
  -e ASR_THREADS=0 ^
  -e ASR_BEAM=4 ^
  -e MAX_AUDIO_SECONDS=600 ^
  -e MAX_PARALLEL=1 ^
  -e MAX_UPLOAD_MB=128 ^
  -e ASR_BRIDGE_TIMEOUT_SECONDS=3600 ^
  -v "%ROOT%\models:/models:ro" ^
  tiny-telegram-shield:local
if errorlevel 1 exit /b 1
echo tinyasr-ru: http://127.0.0.1:9005/docs
endlocal
