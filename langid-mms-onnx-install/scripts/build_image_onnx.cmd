@echo off
REM Offline-friendly: uses local Docker layer cache, no registry pull.
REM For updated base images use build_image_onnx_online.cmd
setlocal
set "ROOT=%~dp0.."
cd /d "%ROOT%"
docker build -f Dockerfile.onnx -t mms-lid-shield-onnx:local "%ROOT%"
if errorlevel 1 exit /b 1
echo Built mms-lid-shield-onnx:local (from cache)
endlocal