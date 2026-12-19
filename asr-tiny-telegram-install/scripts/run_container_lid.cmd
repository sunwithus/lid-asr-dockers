@echo off
REM LID (tinylid): port 8012 (как LanguageIdentification в appsettings), container lid-tinylid.
setlocal
cd /d "%~dp0.."
set "ROOT=%CD%"

if not exist "%ROOT%\models\tinylid.bin" (
  echo ERROR: model not found: %ROOT%\models\tinylid.bin
  echo Download: powershell -ExecutionPolicy Bypass -File scripts\download_model.ps1
  exit /b 1
)

docker rm -f lid-tinylid >nul 2>nul
docker run --name lid-tinylid -d --restart unless-stopped --init --stop-timeout 30 ^
  --memory 1g --shm-size 128m ^
  --log-opt max-size=10m --log-opt max-file=3 ^
  -p 8012:8012 ^
  -e SERVICE=lid ^
  -e PORT=8012 ^
  -e LID_MODEL_PATH=/models/tinylid.bin ^
  -e LID_MODEL_NAME=tinylid.bin ^
  -e LID_MAX_AUDIO_SECONDS=30 ^
  -e MAX_PARALLEL=1 ^
  -e MAX_UPLOAD_MB=128 ^
  -e LID_BRIDGE_TIMEOUT_SECONDS=300 ^
  -v "%ROOT%\models:/models:ro" ^
  tiny-telegram-shield:local
if errorlevel 1 exit /b 1
echo lid-tinylid: http://127.0.0.1:8012/docs
endlocal
