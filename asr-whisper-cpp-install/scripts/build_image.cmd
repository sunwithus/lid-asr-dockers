@echo off
rem Build the unified (GPU + CPU) whisper-cpp image from ggml-org/whisper.cpp.
rem Optional: set IMAGE=whisper-cpp:local
rem Requires network during build: git clone whisper.cpp (pinned tag) + base images.
setlocal
cd /d "%~dp0.."
if not defined IMAGE set "IMAGE=whisper-cpp:local"
docker build -f Dockerfile -t "%IMAGE%" .
if errorlevel 1 (
  echo BUILD FAILED
  exit /b 1
)
docker image inspect "%IMAGE%" --format "Built {{.RepoTags}}: {{.Size}} bytes"
echo Start (GPU): scripts\run_container.cmd
echo Start (CPU): scripts\run_container_cpu.cmd
endlocal
