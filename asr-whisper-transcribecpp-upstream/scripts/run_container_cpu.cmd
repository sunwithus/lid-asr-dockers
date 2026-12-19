@echo off
rem Whisper large-v3-turbo ASR (transcribe.cpp) - CPU run (same image as GPU, no --gpus).
rem Default host port is 8001 so GPU (8000) and CPU can run side by side.
rem Optional: set MODEL_DIR / MODEL_FILE / PORT_N / BIND / ASR_THREADS / IMAGE / CONTAINER_NAME
setlocal
if not defined AC_BACKEND set "AC_BACKEND=cpu"
if not defined PORT_N set "PORT_N=9002"
if not defined CONTAINER_NAME set "CONTAINER_NAME=asr-whisper-transcribecpp-upstream-cpu"
if not defined TRANSCRIBE_NATIVE_PROVIDER set "TRANSCRIBE_NATIVE_PROVIDER=transcribe-cpp-native"
call "%~dp0run_container.cmd" %*
exit /b %errorlevel%
