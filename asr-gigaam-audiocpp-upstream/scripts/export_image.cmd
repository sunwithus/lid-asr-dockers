@echo off
rem Save the common image to docker\gigaam-audiocpp.tar for offline transfer.
setlocal EnableExtensions
cd /d "%~dp0.."
if not exist docker mkdir docker
docker save gigaam-audiocpp:upstream -o docker\gigaam-audiocpp.tar
if errorlevel 1 exit /b 1
for %%A in (docker\gigaam-audiocpp.tar) do echo OK %%~nxA size %%~zA bytes
