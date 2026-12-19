@echo off
setlocal
cd /d "%~dp0"

echo [Compose] Stopping and removing containers...
docker compose down
if errorlevel 1 (
  echo [Compose] Failed to stop.
  exit /b 1
)

echo Done.
endlocal
