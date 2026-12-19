@echo off
rem Load the image on a target host. The model GGUF is mounted, not baked into the tar.
setlocal EnableExtensions
cd /d "%~dp0.."
if not exist "docker\cohere-transcribe-arabic.tar" (
    echo ERROR: docker\cohere-transcribe-arabic.tar not found.
    exit /b 1
)
docker load -i docker\cohere-transcribe-arabic.tar
if errorlevel 1 exit /b 1
if not exist "models\cohere-transcribe-arabic-07-2026-Q8_0.gguf" (
    echo WARNING: models\cohere-transcribe-arabic-07-2026-Q8_0.gguf not found - copy GGUF before run.
)
echo OK. Start (GPU): scripts\run_container.cmd
echo     Start (CPU): scripts\run_container_cpu.cmd
