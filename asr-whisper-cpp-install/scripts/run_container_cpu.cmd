@echo off
rem Whisper large-v3-turbo ASR (whisper.cpp) - CPU run of the unified CPU+CUDA image.
rem Optional: set MODEL_DIR / MODEL_FILE / PORT_N / BIND / ASR_THREADS / IMAGE / CONTAINER_NAME
setlocal
if not defined AC_BACKEND set "AC_BACKEND=cpu"
if not defined PORT_N set "PORT_N=9002"
if not defined CONTAINER_NAME set "CONTAINER_NAME=asr-whisper-cpp-install-cpu"
call "%~dp0run_container.cmd" %*
exit /b %errorlevel%
