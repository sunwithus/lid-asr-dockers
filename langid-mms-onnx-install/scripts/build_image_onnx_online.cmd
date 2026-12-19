@echo off
REM Pulls base images and rebuilds with --pull (needs internet).
setlocal
set "ROOT=%~dp0.."
cd /d "%ROOT%"
echo Pre-pulling base images...
docker pull ubuntu:24.04
docker pull onerahmet/ffmpeg:n7.1
docker build --pull -f Dockerfile.onnx -t mms-lid-shield-onnx:local "%ROOT%"
if errorlevel 1 exit /b 1
echo Built mms-lid-shield-onnx:local (online)
endlocal