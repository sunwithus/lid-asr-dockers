@echo off
setlocal
cd /d "%~dp0"

if "%~1"=="" (
  echo Usage: logs.bat SERVICE_NAME
  echo Example: logs.bat gigaam-asr
  echo.
  docker compose ps --services
  exit /b 1
)

docker compose logs -f %1
endlocal
