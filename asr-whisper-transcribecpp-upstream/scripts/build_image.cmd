@echo off
rem Build the unified (GPU + CPU) whisper-transcribecpp image.
rem Optional: set IMAGE=whisper-transcribecpp:upstream
setlocal
cd /d "%~dp0.."
if not defined IMAGE set "IMAGE=whisper-transcribecpp:upstream"
docker build -f Dockerfile -t "%IMAGE%" .
if errorlevel 1 (
  echo BUILD FAILED
  exit /b 1
)
docker image inspect "%IMAGE%" --format "Built {{.RepoTags}}: {{.Size}} bytes"
echo Start (GPU): scripts\run_container.cmd
echo Start (CPU): scripts\run_container_cpu.cmd
endlocal
