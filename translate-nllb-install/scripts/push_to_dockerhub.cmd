@echo off
setlocal EnableExtensions

echo Pushing nllb-translate:local to Docker Hub (emelyan/nllb-shield-translate:latest)
echo Make sure you are logged in: docker login
echo.
echo NOTE: Model weights are NOT in the image. Mount models\GlotLID + models\nllb-200-*-ct2

docker tag nllb-translate:local emelyan/nllb-shield-translate:latest
if errorlevel 1 exit /b 1

docker push emelyan/nllb-shield-translate:latest
if errorlevel 1 exit /b 1

echo Successfully pushed emelyan/nllb-shield-translate:latest
endlocal
