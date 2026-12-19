@echo off
setlocal
set "ROOT=%~dp0.."
set "OUT=%ROOT%\docker\nllb-translate-local.tar"
docker save -o "%OUT%" nllb-translate:local
if errorlevel 1 exit /b 1
echo Saved %OUT%
endlocal