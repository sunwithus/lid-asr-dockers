@echo off
REM ASR, Uzbek model (uz.tzf): port 9004, container tinyasr-uz.
setlocal
cd /d "%~dp0.."
set "ROOT=%CD%"

if not exist "%ROOT%\models\uz.tzf" (
  echo ERROR: model not found: %ROOT%\models\uz.tzf
  echo Download: powershell -ExecutionPolicy Bypass -File scripts\download_model.ps1
  exit /b 1
)

docker rm -f tinyasr-uz >nul 2>nul
docker run --name tinyasr-uz -d --restart unless-stopped --init --stop-timeout 30 ^
  --memory 2g --shm-size 256m ^
  --log-opt max-size=10m --log-opt max-file=3 ^
  -p 9004:9004 ^
  -e SERVICE=asr ^
  -e PORT=9004 ^
  -e ASR_MODEL_PATH=/models/uz.tzf ^
  -e ASR_MODEL_NAME=tinyasr-uz ^
  -e ASR_THREADS=0 ^
  -e ASR_BEAM=4 ^
  -e MAX_AUDIO_SECONDS=600 ^
  -e MAX_PARALLEL=1 ^
  -e MAX_UPLOAD_MB=128 ^
  -e ASR_BRIDGE_TIMEOUT_SECONDS=3600 ^
  -v "%ROOT%\models:/models:ro" ^
  tiny-telegram-shield:local
if errorlevel 1 exit /b 1
echo tinyasr-uz: http://127.0.0.1:9004/docs
endlocal
