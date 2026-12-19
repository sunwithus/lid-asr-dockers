@echo off
setlocal
cd /d "%~dp0"

echo [Compose] Starting containers...
docker compose up -d
if errorlevel 1 (
  echo [Compose] Failed to start.
  exit /b 1
)

echo.
echo [Compose] Running containers:
docker compose ps
echo.
echo Done.
endlocal
