@echo off
setlocal
set "ROOT=%~dp0.."
cd /d "%ROOT%"
docker build -f Dockerfile -t nllb-translate:local "%ROOT%"
if errorlevel 1 exit /b 1
echo Built nllb-translate:local
endlocal