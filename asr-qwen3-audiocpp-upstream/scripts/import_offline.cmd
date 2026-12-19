@echo off
rem Load the common image on a target host. Weights are mounted, not in the tar.
setlocal EnableExtensions
cd /d "%~dp0.."
if not defined TAR set "TAR=docker\qwen3-asr-audiocpp-upstream.tar"
docker load -i "%TAR%"
if errorlevel 1 exit /b 1
if not exist "models\qwen3-asr-1.7b-f16.gguf" (
    echo WARNING: models\qwen3-asr-1.7b-f16.gguf not found - copy the GGUF before run_container.cmd
)
echo OK. Start: scripts\run_container.cmd ^(GPU^) or scripts\run_container_cpu.cmd ^(CPU^)
