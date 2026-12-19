@echo off
REM Both APIs in ONE container: ASR on 9004 and LID on 8012 (SERVICE=both).
REM If either API dies, the entrypoint stops the container and Docker restarts it.
setlocal
cd /d "%~dp0.."
set "ROOT=%CD%"

if not exist "%ROOT%\models\uz.tzf" (
  echo ERROR: model not found: %ROOT%\models\uz.tzf
  echo Download: powershell -ExecutionPolicy Bypass -File scripts\download_model.ps1
  exit /b 1
)

docker rm -f tiny-telegram >nul 2>nul
docker run --name tiny-telegram -d --restart unless-stopped --init --stop-timeout 30 ^
  --memory 3g --shm-size 256m ^
  --log-opt max-size=10m --log-opt max-file=3 ^
  -p 9004:9004 -p 8012:8012 ^
  -e SERVICE=both ^
  -e PORT_ASR=9004 ^
  -e PORT_LID=8012 ^
  -e ASR_MODEL_PATH=/models/uz.tzf ^
  -e ASR_MODEL_NAME=tinyasr-uz ^
  -e ASR_THREADS=0 ^
  -e ASR_BEAM=4 ^
  -e MAX_AUDIO_SECONDS=600 ^
  -e MAX_PARALLEL=1 ^
  -e MAX_UPLOAD_MB=128 ^
  -e ASR_BRIDGE_TIMEOUT_SECONDS=3600 ^
  -e LID_MODEL_PATH=/models/tinylid.bin ^
  -e LID_MODEL_NAME=tinylid.bin ^
  -e LID_MAX_AUDIO_SECONDS=30 ^
  -e LID_BRIDGE_TIMEOUT_SECONDS=300 ^
  -v "%ROOT%\models:/models:ro" ^
  tiny-telegram-shield:local
if errorlevel 1 exit /b 1
echo ASR: http://127.0.0.1:9004/docs
echo LID: http://127.0.0.1:8012/docs
endlocal
