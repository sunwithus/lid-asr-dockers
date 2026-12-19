@echo off
setlocal EnableExtensions

echo Pushing mms-lid-shield-onnx:local to Docker Hub (emelyan/mms-lid-shield-onnx:latest)
echo Make sure you are logged in: docker login

docker tag mms-lid-shield-onnx:local emelyan/mms-lid-shield-onnx:latest
if errorlevel 1 exit /b 1

docker push emelyan/mms-lid-shield-onnx:latest
if errorlevel 1 exit /b 1

echo Successfully pushed emelyan/mms-lid-shield-onnx:latest
endlocal