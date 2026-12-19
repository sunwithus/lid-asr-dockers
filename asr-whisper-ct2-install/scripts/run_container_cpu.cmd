@echo off
rem CPU run (no GPU, no --gpus). Same image as GPU: scripts\run_container_gpu.cmd.
rem Optional: set MODEL_NAME / MODEL_DIR / PORT_N / BIND / ASR_QUANTIZATION
setlocal
if not defined AC_BACKEND set "AC_BACKEND=cpu"
if not defined PORT_N set "PORT_N=9001"
if not defined CONTAINER_NAME set "CONTAINER_NAME=whisper-asr-cpu"
call "%~dp0run_container.cmd" %*
exit /b %errorlevel%
