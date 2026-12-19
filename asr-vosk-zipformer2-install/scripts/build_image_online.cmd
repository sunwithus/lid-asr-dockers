@echo off
setlocal
cd /d "%~dp0.."
docker pull python:3.12-bookworm
docker pull onerahmet/ffmpeg:n7.1
call "%~dp0build_image.cmd"
endlocal