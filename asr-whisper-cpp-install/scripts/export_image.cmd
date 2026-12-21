@echo off
setlocal
cd /d "%~dp0.."
if not defined IMAGE set "IMAGE=whisper-cpp:local"
if not exist docker mkdir docker
docker save -o "docker\whisper-cpp-local.tar" "%IMAGE%"
if errorlevel 1 exit /b 1
powershell.exe -NoProfile -Command "$h=(Get-FileHash -Algorithm SHA256 'docker\whisper-cpp-local.tar').Hash.ToLowerInvariant(); [IO.File]::WriteAllText((Join-Path $PWD 'docker\SHA256SUMS.txt'), ($h + '  whisper-cpp-local.tar' + [char]10))"
if errorlevel 1 exit /b 1
echo OK: docker\whisper-cpp-local.tar
endlocal
