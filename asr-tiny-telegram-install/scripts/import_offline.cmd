@echo off
setlocal
cd /d "%~dp0.."
docker load -i "docker\tiny-telegram-shield-local.tar"
if errorlevel 1 exit /b 1
echo Loaded tiny-telegram-shield:local
endlocal
