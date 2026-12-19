@echo off
setlocal
cd /d "%~dp0.."
if not exist docker mkdir docker
docker save -o "docker\tiny-telegram-shield-local.tar" tiny-telegram-shield:local
if errorlevel 1 exit /b 1
echo OK: docker\tiny-telegram-shield-local.tar
endlocal
