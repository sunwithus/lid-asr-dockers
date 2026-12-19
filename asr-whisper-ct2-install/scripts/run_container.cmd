@echo off
rem Whisper ASR (faster-whisper / CTranslate2) - GPU run (one image for GPU/CPU).
rem For CPU use run_container_cpu.cmd.
rem
rem Optional env:
rem   AC_BACKEND        cuda | cpu | auto (default: cuda)
rem   MODEL_NAME        subfolder of models\ (default: faster-whisper-large-v3-turbo-ct2)
rem   MODEL_DIR         full path to CT2 model dir (overrides MODEL_NAME)
rem   PORT_N            host port (default: 9002)
rem   BIND              host bind address (default: 0.0.0.0 per Shield API packaging)
rem   IMAGE             image tag (default: whisper-asr:local)
rem   CONTAINER_NAME    container name (default: whisper-asr)
rem   ASR_QUANTIZATION  float16 | int8 | float32 (default: float16 on CUDA, int8 on CPU)
rem   USE_GPU=1         add --gpus all for AC_BACKEND=auto (CUDA is used if available)
rem   VAD_DIR           host dir with silero_vad_v6.onnx (default: ..\VAD)
rem
rem The model directory is mounted read-only at /models (never baked into the image).
setlocal EnableExtensions EnableDelayedExpansion
cd /d "%~dp0.."
set "ROOT=%CD%"

if not defined AC_BACKEND set "AC_BACKEND=cuda"
if not defined MODEL_NAME set "MODEL_NAME=faster-whisper-large-v3-turbo-ct2"
if not defined MODEL_DIR set "MODEL_DIR=%ROOT%\models\%MODEL_NAME%"
if not defined PORT_N set "PORT_N=9002"
if not defined BIND set "BIND=0.0.0.0"
if not defined IMAGE set "IMAGE=whisper-asr:local"
if not defined CONTAINER_NAME set "CONTAINER_NAME=whisper-asr"
if not defined VAD_DIR set "VAD_DIR=%ROOT%\..\VAD"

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
if not defined PORT_N set "PORT_N=9002"
if not defined AC_BACKEND set "AC_BACKEND=cuda"

if /i not "%AC_BACKEND%"=="cuda" if /i not "%AC_BACKEND%"=="cpu" if /i not "%AC_BACKEND%"=="auto" (
  echo ERROR: invalid AC_BACKEND=%AC_BACKEND% ^(use cuda, cpu or auto^)
  exit /b 1
)

if not exist "%MODEL_DIR%\model.bin" (
  echo ERROR: CT2 model not found: %MODEL_DIR%\model.bin
  echo Put a CTranslate2 Whisper model into models\ - see models\README.txt
  exit /b 1
)

where docker >nul 2>nul || (echo ERROR: docker not in PATH. & exit /b 1)
docker image inspect %IMAGE% >nul 2>&1
if errorlevel 1 (
  echo ERROR: image %IMAGE% not found. Run scripts\build_image.cmd or scripts\import_offline.cmd
  exit /b 1
)

set "VAD_MOUNT="
set "VAD_ENV="
if exist "%VAD_DIR%\silero_vad_v6.onnx" (
  set "VAD_MOUNT=-v "%VAD_DIR%:/vad:ro""
  set "VAD_ENV=-e VAD_MODEL=/vad/silero_vad_v6.onnx"
)

set "GPU_ARG="
if /i "%AC_BACKEND%"=="cuda" set "GPU_ARG=--gpus all"
if /i "%AC_BACKEND%"=="auto" if "%USE_GPU%"=="1" set "GPU_ARG=--gpus all"
set "QT_ENV="
if defined ASR_QUANTIZATION set "QT_ENV=-e ASR_QUANTIZATION=%ASR_QUANTIZATION%"

docker rm -f %CONTAINER_NAME% >nul 2>nul
docker run --name %CONTAINER_NAME% -d --restart unless-stopped %GPU_ARG% -p %BIND%:%PORT_N%:9000 ^
  -e HF_HUB_OFFLINE=1 -e AC_BACKEND=%AC_BACKEND% ^
  -e ASR_MODEL=/models -e ASR_MODEL_PATH=/models %QT_ENV% ^
  %VAD_ENV% -e MODEL_IDLE_TIMEOUT=0 ^
  -v "%MODEL_DIR%:/models:ro" %VAD_MOUNT% %IMAGE%
if errorlevel 1 exit /b 1
echo Shield ASR Whisper (AC_BACKEND=%AC_BACKEND%): http://localhost:%PORT_N%/v1/audio/transcriptions
echo Docs: http://localhost:%PORT_N%/docs
echo Bind: %BIND%  Model: %MODEL_DIR% -^> /models
endlocal
