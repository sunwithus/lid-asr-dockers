@echo off
REM Build the combined image (ASR + LID). Needs internet: rust:1.100-bookworm, PyPI.
setlocal
set "ROOT=%~dp0.."
cd /d "%ROOT%"
docker build -t tiny-telegram-shield:local "%ROOT%"
if errorlevel 1 exit /b 1
echo Built tiny-telegram-shield:local
endlocal
