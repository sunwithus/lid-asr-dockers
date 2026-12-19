@echo off
rem Load the common image on a target host. Models are mounted, not in the tar.
setlocal EnableExtensions
cd /d "%~dp0.."
docker load -i docker\gigaam-audiocpp.tar
if errorlevel 1 exit /b 1
if not exist "models\gigaam-v4-rnnt-f16.gguf" (
    echo WARNING: models\gigaam-v4-rnnt-f16.gguf not found - copy GGUF before run_v4.cmd
)
if not exist "models\gigaam-multilingual-v2-rnnt-f16.gguf" (
    echo WARNING: models\gigaam-multilingual-v2-rnnt-f16.gguf not found - copy GGUF before run_multi_v2.cmd
)
echo OK. Start: scripts\run_v4.cmd and/or scripts\run_multi_v2.cmd
