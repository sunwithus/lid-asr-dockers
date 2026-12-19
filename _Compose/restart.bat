@echo off
setlocal
cd /d "%~dp0"

echo [Compose] Restarting all services...
docker compose restart
if errorlevel 1 (
  echo [Compose] Restart failed.
  exit /b 1
)

docker compose ps
endlocal
