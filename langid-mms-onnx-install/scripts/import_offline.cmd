@echo off
setlocal
cd /d "%~dp0.."
docker load -i "docker\mms-lid-shield-onnx-local.tar"
if errorlevel 1 exit /b 1
echo Loaded mms-lid-shield-onnx:local
endlocal