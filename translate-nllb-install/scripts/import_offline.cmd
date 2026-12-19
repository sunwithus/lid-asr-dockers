@echo off
setlocal
set "ROOT=%~dp0.."
set "TAR=%ROOT%\docker\nllb-translate-local.tar"
if not exist "%TAR%" (echo ERROR: missing %TAR% & exit /b 1)
docker load -i "%TAR%"
if errorlevel 1 exit /b 1
echo OK: nllb-translate:local — запуск: scripts\run_container.cmd
endlocal
