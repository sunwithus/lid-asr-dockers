@echo off
rem Whisper large-v3-turbo ASR (transcribe.cpp) - GPU run (one image for GPU/CPU).
rem For CPU use run_container_cpu.cmd.
rem
rem Optional env:
rem   AC_BACKEND        cuda | cpu | auto (default: cuda)
rem   MODEL_FILE        GGUF file in MODEL_DIR (default: whisper-large-v3-turbo-Q8_0-v0.6.0.gguf)
rem   MODEL_DIR         full path to model dir (default: ..\models)
rem   PORT_N            host port (default: 8000)
rem   BIND              host bind address (default: 0.0.0.0 per Shield API packaging)
rem   IMAGE             image tag (default: whisper-transcribecpp:upstream)
rem   CONTAINER_NAME    container name (default: asr-whisper-transcribecpp-upstream)
rem   ASR_THREADS       Whisper threads (default: 8)
rem   USE_GPU=1         add --gpus all for AC_BACKEND=auto (CUDA is used if available)
rem
rem The model directory is mounted read-only at /models (never baked into the image).
setlocal EnableExtensions
cd /d "%~dp0.."
set "ROOT=%CD%"

if not defined AC_BACKEND set "AC_BACKEND=cuda"
if not defined MODEL_DIR set "MODEL_DIR=%ROOT%\models"
if not defined MODEL_FILE set "MODEL_FILE=whisper-large-v3-turbo-Q8_0-v0.6.0.gguf"
if not defined PORT_N set "PORT_N=9001"
if not defined BIND set "BIND=0.0.0.0"
if not defined IMAGE set "IMAGE=whisper-transcribecpp:upstream"
if not defined CONTAINER_NAME set "CONTAINER_NAME=asr-whisper-transcribecpp-upstream"
if not defined ASR_THREADS set "ASR_THREADS=8"

rem Allow: scripts\run_container.cmd 0.0.0.0
if not "%~1"=="" set "BIND=%~1"
rem Strip stray space/quotes (from "set BIND=x && script" on one line).
set "BIND=%BIND: =%"
set "BIND=%BIND:"=%"
set "PORT_N=%PORT_N: =%"
set "PORT_N=%PORT_N:"=%"
set "AC_BACKEND=%AC_BACKEND: =%"
set "AC_BACKEND=%AC_BACKEND:"=%"
if not defined BIND set "BIND=0.0.0.0"
if not defined PORT_N set "PORT_N=8000"
if not defined AC_BACKEND set "AC_BACKEND=cuda"

if /i not "%AC_BACKEND%"=="cuda" if /i not "%AC_BACKEND%"=="cpu" if /i not "%AC_BACKEND%"=="auto" (
  echo ERROR: invalid AC_BACKEND=%AC_BACKEND% ^(use cuda, cpu or auto^)
  exit /b 1
)

if not exist "%MODEL_DIR%\%MODEL_FILE%" (
  echo ERROR: GGUF model not found: "%MODEL_DIR%\%MODEL_FILE%"
  echo Put the model into models\ - see models\README.txt or set MODEL_DIR / MODEL_FILE.
  exit /b 1
)

where docker >nul 2>nul || (echo ERROR: docker not in PATH. & exit /b 1)
docker image inspect "%IMAGE%" >nul 2>&1
if errorlevel 1 (
  echo ERROR: image %IMAGE% not found. Run scripts\build_image.cmd or scripts\import_offline.cmd
  exit /b 1
)

set "GPU_ARG="
if /i "%AC_BACKEND%"=="cuda" set "GPU_ARG=--gpus all"
if /i "%AC_BACKEND%"=="auto" if "%USE_GPU%"=="1" set "GPU_ARG=--gpus all"

set "PROVIDER_ENV="
if defined TRANSCRIBE_NATIVE_PROVIDER set "PROVIDER_ENV=-e TRANSCRIBE_NATIVE_PROVIDER=%TRANSCRIBE_NATIVE_PROVIDER%"

docker rm -f "%CONTAINER_NAME%" >nul 2>nul
docker run -d --name "%CONTAINER_NAME%" --restart unless-stopped --init --stop-timeout 30 %GPU_ARG% -p "%BIND%:%PORT_N%:8000" ^
  -v "%MODEL_DIR%:/models:ro" ^
  -e AC_BACKEND=%AC_BACKEND% ^
  -e ASR_THREADS=%ASR_THREADS% ^
  -e ASR_MODEL_PATH=/models/%MODEL_FILE% %PROVIDER_ENV% ^
  "%IMAGE%"
if errorlevel 1 (
  echo DOCKER RUN FAILED
  echo If CUDA failed, check NVIDIA driver and Docker GPU support or run scripts\run_container_cpu.cmd
  exit /b 1
)
docker port "%CONTAINER_NAME%"
echo Shield ASR Whisper transcribe.cpp (AC_BACKEND=%AC_BACKEND%): http://localhost:%PORT_N%/v1/audio/transcriptions
echo Docs: http://localhost:%PORT_N%/docs
echo Bind: %BIND%  Model: %MODEL_DIR% -^> /models
endlocal
