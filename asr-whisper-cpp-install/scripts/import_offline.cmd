@echo off
setlocal
cd /d "%~dp0.."
if not exist docker\whisper-cpp-local.tar (
  echo ERROR: docker\whisper-cpp-local.tar not found
  exit /b 1
)
docker load -i "docker\whisper-cpp-local.tar"
if errorlevel 1 exit /b 1
echo Loaded whisper-cpp:local
endlocal
