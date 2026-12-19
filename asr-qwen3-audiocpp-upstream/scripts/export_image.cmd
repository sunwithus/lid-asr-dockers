@echo off
rem Save the common image to docker\qwen3-asr-audiocpp-upstream.tar for offline
rem transfer. The base layers are included, so the tar is large (~8 GB) and the
rem target host needs no network.
setlocal EnableExtensions
cd /d "%~dp0.."
if not defined IMAGE set "IMAGE=qwen3-asr-audiocpp:upstream"
if not defined TAR set "TAR=docker\qwen3-asr-audiocpp-upstream.tar"
if not exist docker mkdir docker
docker save "%IMAGE%" -o "%TAR%"
if errorlevel 1 exit /b 1
for %%A in ("%TAR%") do echo OK %%~nxA size %%~zA bytes
