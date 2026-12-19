@echo off
rem Save the image to docker\cohere-transcribe-arabic.tar for offline transfer.
setlocal EnableExtensions
cd /d "%~dp0.."
if not exist docker mkdir docker
docker save cohere-transcribe-arabic:upstream -o docker\cohere-transcribe-arabic.tar
if errorlevel 1 exit /b 1
for %%A in (docker\cohere-transcribe-arabic.tar) do echo OK %%~nxA size %%~zA bytes
