@echo off
setlocal
cd /d "%~dp0.."
if not exist docker mkdir docker
docker save vosk-zipformer2-asr-cpu:local -o docker\vosk-zipformer2-asr-cpu-local.tar
if errorlevel 1 exit /b 1
echo Saved docker\vosk-zipformer2-asr-cpu-local.tar
endlocal