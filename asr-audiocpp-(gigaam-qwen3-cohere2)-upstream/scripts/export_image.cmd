@echo off
rem Save the common merged image to docker\asr-audiocpp-upstream.tar for
rem offline transfer. The base layers are included, so the tar is large
rem (~3 GB compressed, ~8 GB unpacked) and the target host needs no network.
setlocal EnableExtensions
cd /d "%~dp0.."
if not defined IMAGE set "IMAGE=asr-audiocpp:upstream"
if not defined TAR set "TAR=docker\asr-audiocpp-upstream.tar"
if not exist docker mkdir docker
docker save "%IMAGE%" -o "%TAR%"
if errorlevel 1 exit /b 1
for %%A in ("%TAR%") do echo OK %%~nxA size %%~zA bytes
