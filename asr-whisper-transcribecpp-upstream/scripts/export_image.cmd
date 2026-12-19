@echo off
setlocal
cd /d "%~dp0.."
if not defined IMAGE set "IMAGE=whisper-transcribecpp:upstream"
if not exist docker mkdir docker
docker save "%IMAGE%" | gzip -6 > "docker\whisper-transcribecpp-upstream.tar"
if errorlevel 1 exit /b 1
powershell.exe -NoProfile -Command "$h=(Get-FileHash -Algorithm SHA256 'docker\whisper-transcribecpp-upstream.tar').Hash.ToLowerInvariant(); [IO.File]::WriteAllText((Join-Path $PWD 'docker\SHA256SUMS.txt'), ($h + '  whisper-transcribecpp-upstream.tar' + [char]10))"
if errorlevel 1 exit /b 1
echo OK: docker\whisper-transcribecpp-upstream.tar
endlocal
