@echo off
rem Run Cohere Transcribe Arabic ASR (GPU / auto). Uses the same image as CPU.
rem Optional: set PORT_N=8022  set BIND=0.0.0.0  set AC_ALLOW_OLD_DRIVER=1
setlocal EnableExtensions
cd /d "%~dp0.."
set "ROOT=%CD%"
set "MODEL=%ROOT%\models\cohere-transcribe-arabic-07-2026-Q8_0.gguf"
set "IMAGE=cohere-transcribe-arabic:upstream"
set "CONTAINER=asr-cohere-transcribe-arabic"
if not defined PORT_N set "PORT_N=8022"
if not defined BIND set "BIND=0.0.0.0"
set "COMPAT_ARG="

rem Allow: scripts\run_container.cmd 0.0.0.0
if not "%~1"=="" set "BIND=%~1"
rem Strip stray space/quotes (from "set BIND=0.0.0.0 && script" on one line).
set "BIND=%BIND: =%"
set "BIND=%BIND:"=%"
set "PORT_N=%PORT_N: =%"
set "PORT_N=%PORT_N:"=%"
if not defined BIND set "BIND=0.0.0.0"
if not defined PORT_N set "PORT_N=8022"

if not exist "%MODEL%" (
    echo ERROR: missing %MODEL%
    echo Put the GGUF in models\ - see models\README.txt
    exit /b 1
)

where docker >nul 2>nul || (echo ERROR: docker not in PATH. & exit /b 1)
docker image inspect %IMAGE% >nul 2>&1
if errorlevel 1 (
    echo ERROR: image %IMAGE% not found. Run scripts\build.cmd or scripts\import_offline.cmd
    exit /b 1
)

call :check_driver
if errorlevel 1 exit /b 1

docker rm -f %CONTAINER% 2>nul
docker run -d --gpus all --shm-size=1g --name %CONTAINER% --restart unless-stopped -p %BIND%:%PORT_N%:8000 ^
  %COMPAT_ARG% ^
  -v "%ROOT%\models:/models:ro" ^
  -e AC_MODEL_PATH=/models/cohere-transcribe-arabic-07-2026-Q8_0.gguf ^
  -e AC_MODEL_NAME=cohere-transcribe-arabic-07-2026 ^
  -e AC_MODEL_ID=cohere-transcribe-arabic ^
  -e AC_DEFAULT_LANGUAGE=auto ^
  -e AC_BACKEND=cuda ^
  %IMAGE%

if errorlevel 1 (
    echo DOCKER RUN FAILED
    echo If the message mentions "requirement error" and "cuda", install a newer NVIDIA driver
    echo or re-run with AC_ALLOW_OLD_DRIVER=1. For CPU-only use scripts\run_container_cpu.cmd
    exit /b 1
)
echo Shield ASR Cohere Arabic: http://localhost:%PORT_N%/v1/audio/transcriptions
echo Docs:                     http://localhost:%PORT_N%/docs
echo Bind: %BIND%  ^(default 0.0.0.0 per Shield API packaging; set BIND=127.0.0.1 for local-only^)
if defined COMPAT_ARG echo GPU: NVIDIA driver requirement check disabled ^(AC_ALLOW_OLD_DRIVER^)
echo Model: %MODEL%
exit /b 0

:check_driver
rem CUDA 12.6 runtime needs NVIDIA driver >= 560.28 (Linux) / 561.xx (Windows).
set "DRV_MAJOR="
for /f "tokens=1 delims=." %%V in ('nvidia-smi --query-gpu^=driver_version --format^=csv^,noheader 2^>nul') do set "DRV_MAJOR=%%V"
if not defined DRV_MAJOR (
    echo [gpu] nvidia-smi not available on the host - letting Docker decide.
    exit /b 0
)
echo %DRV_MAJOR%|findstr /r "^[0-9][0-9]*$" >nul
if errorlevel 1 (
    echo [gpu] cannot parse driver version "%DRV_MAJOR%" - letting Docker decide.
    exit /b 0
)
if %DRV_MAJOR% GEQ 560 exit /b 0

echo [gpu] WARNING: host NVIDIA driver %DRV_MAJOR%.x is older than 560,
echo       which the CUDA 12.6 runtime in this image requires.
if defined AC_ALLOW_OLD_DRIVER (
    echo [gpu] AC_ALLOW_OLD_DRIVER=1 - disabling the driver requirement check.
    set "COMPAT_ARG=-e NVIDIA_DISABLE_REQUIRE=true"
    exit /b 0
)
echo.
echo   Fix A ^(recommended^): install NVIDIA driver 560 or newer, then re-run.
echo   Fix B: set AC_ALLOW_OLD_DRIVER=1 to run on the image's forward-compat libs.
echo   Fix C: scripts\run_container_cpu.cmd runs on CPU, no GPU required.
echo.
exit /b 1
