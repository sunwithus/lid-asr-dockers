@echo off
setlocal
cd /d "%~dp0.."
if not exist docker mkdir docker
docker save -o "docker\mms-lid-shield-onnx-local.tar" mms-lid-shield-onnx:local
if errorlevel 1 exit /b 1
echo OK: docker\mms-lid-shield-onnx-local.tar
endlocal