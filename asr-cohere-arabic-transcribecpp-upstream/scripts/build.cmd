@echo off
rem Build the Cohere Transcribe Arabic ASR image (one image for GPU and CPU).
rem Optional: set IMAGE=...
setlocal EnableExtensions
cd /d "%~dp0.."
if not defined IMAGE set "IMAGE=cohere-transcribe-arabic:upstream"

echo Building %IMAGE%
set DOCKER_BUILDKIT=1
docker build -f Dockerfile -t "%IMAGE%" .
if errorlevel 1 (
    echo BUILD FAILED - see output above
    exit /b 1
)
echo OK: %IMAGE%
echo Start (GPU): scripts\run_container.cmd
echo Start (CPU): scripts\run_container_cpu.cmd
