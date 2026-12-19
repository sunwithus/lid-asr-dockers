@echo off
setlocal
cd /d "%~dp0.."
docker build -t vosk-zipformer2-asr-cpu:local .
if errorlevel 1 exit /b 1
echo Built vosk-zipformer2-asr-cpu:local
endlocal