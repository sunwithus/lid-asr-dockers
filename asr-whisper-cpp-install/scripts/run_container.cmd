@echo off
rem Whisper large-v3-turbo ASR (whisper.cpp) - unified CPU+CUDA container.
rem
rem Optional env:
rem   AC_BACKEND        cuda (default) | cpu | auto (auto probes /dev/nvidia*)
rem   MODEL_FILE        GGML file in MODEL_DIR (default: ggml-large-v3-turbo-q8_0.bin)
rem   MODEL_DIR         full path to model dir (default: ..\models)
rem   PORT_N            host port (default: 9002 per Shield API packaging)
rem   BIND              host bind address (default: 0.0.0.0 per Shield API packaging)
rem   IMAGE             image tag (default: whisper-cpp:local)
rem   CONTAINER_NAME    container name (default: asr-whisper-cpp-install)
rem   ASR_THREADS       Whisper threads (default: 8)
rem
rem The model directory is mounted read-only at /models (never baked into the image).
setlocal EnableExtensions
cd /d "%~dp0.."
set "ROOT=%CD%"

if not defined AC_BACKEND set "AC_BACKEND=cuda"
if not defined MODEL_DIR set "MODEL_DIR=%ROOT%\models"
if not defined MODEL_FILE set "MODEL_FILE=ggml-large-v3-turbo-q8_0.bin"
if not defined PORT_N set "PORT_N=9002"
if not defined BIND set "BIND=0.0.0.0"
if not defined IMAGE set "IMAGE=whisper-cpp:local"
if not defined CONTAINER_NAME set "CONTAINER_NAME=asr-whisper-cpp-install"
if not defined ASR_THREADS set "ASR_THREADS=8"

rem Allow: scripts\run_container.cmd 0.0.0.0
if not "%~1"=="" set "BIND=%~1"
set "BIND=%BIND: =%"
set "BIND=%BIND:"=%"
set "PORT_N=%PORT_N: =%"
set "PORT_N=%PORT_N:"=%"
set "AC_BACKEND=%AC_BACKEND: =%"
set "AC_BACKEND=%AC_BACKEND:"=%"
if not defined BIND set "BIND=0.0.0.0"
if not defined PORT_N set "PORT_N=9002"
if not defined AC_BACKEND set "AC_BACKEND=cuda"

if /i not "%AC_BACKEND%"=="cuda" if /i not "%AC_BACKEND%"=="cpu" if /i not "%AC_BACKEND%"=="auto" (
  echo ERROR: invalid AC_BACKEND=%AC_BACKEND% ^(use cuda, cpu or auto^)
  exit /b 1
)

if not exist "%MODEL_DIR%\%MODEL_FILE%" (
  echo ERROR: GGML model not found: "%MODEL_DIR%\%MODEL_FILE%"
  echo Put the model into models\ - see models\README.txt or set MODEL_DIR / MODEL_FILE.
  exit /b 1
)

where docker >nul 2>nul || (echo ERROR: docker not in PATH. & exit /b 1)
docker image inspect "%IMAGE%" >nul 2>&1
if errorlevel 1 (
  echo ERROR: image %IMAGE% not found. Run scripts\build_image.cmd or scripts\import_offline.cmd
  exit /b 1
)

rem GPU pass-through only when the backend is not pure CPU
set "GPU_ARGS="
if /i not "%AC_BACKEND%"=="cpu" set "GPU_ARGS=--gpus all"

docker rm -f "%CONTAINER_NAME%" >nul 2>nul
docker run -d --name "%CONTAINER_NAME%" --restart unless-stopped --init --stop-timeout 30 %GPU_ARGS% -p "%BIND%:%PORT_N%:8000" ^
  -v "%MODEL_DIR%:/models:ro" ^
  -e AC_BACKEND=%AC_BACKEND% ^
  -e ASR_THREADS=%ASR_THREADS% ^
  -e ASR_MODEL_PATH=/models/%MODEL_FILE% ^
  "%IMAGE%"
if errorlevel 1 (
  echo DOCKER RUN FAILED
  echo If CUDA failed, check NVIDIA driver and Docker GPU support or run scripts\run_container_cpu.cmd
  exit /b 1
)
docker port "%CONTAINER_NAME%"
echo Shield ASR Whisper whisper.cpp (AC_BACKEND=%AC_BACKEND%): http://localhost:%PORT_N%/v1/audio/transcriptions
echo Docs: http://localhost:%PORT_N%/docs
echo Bind: %BIND%  Model: %MODEL_DIR% -^> /models
endlocal
