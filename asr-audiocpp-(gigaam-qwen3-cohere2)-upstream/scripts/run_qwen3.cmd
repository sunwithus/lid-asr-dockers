@echo off
rem Qwen3-ASR-1.7B F16 container (GPU) on the common asr-audiocpp image.
rem
rem One image serves all three models; this launcher selects the Qwen3-ASR
rem family/model and its tuning through environment variables.
rem
rem The image carries the CUDA 12.9 runtime, so the host NVIDIA driver must be
rem new enough for it (575.51.03 or newer). An older driver makes the NVIDIA
rem container hook refuse to start the container with
rem   nvidia-container-cli: requirement error: unsatisfied condition: cuda>=12.9
rem This script checks that first and prints what to do. To run anyway on the
rem image's bundled forward-compatibility CUDA libraries set AC_ALLOW_OLD_DRIVER=1.
rem
rem Optional: set PORT_N=8000  set BIND=0.0.0.0  set AC_ALLOW_OLD_DRIVER=1
setlocal EnableExtensions
cd /d "%~dp0.."
set "ROOT=%CD%"
set "MODEL=models\qwen3-asr-1.7b-f16.gguf"
set "IMAGE=asr-audiocpp:upstream"
set "CONTAINER=asr-qwen3-audiocpp-upstream"
if not defined PORT_N set "PORT_N=8000"
if not defined BIND set "BIND=0.0.0.0"
set "COMPAT_ARG="
set "ALLOW_OLD_DRIVER="
for %%V in (1 true yes on) do if /i "%AC_ALLOW_OLD_DRIVER%"=="%%V" set "ALLOW_OLD_DRIVER=1"

rem Pass the bind address as the first argument: scripts\run_qwen3.cmd 0.0.0.0
if not "%~1"=="" set "BIND=%~1"
rem "set BIND=0.0.0.0 && script" on one line keeps the space before && inside
rem the value; the same goes for stray quotes. Strip both, or docker gets
rem "-p 0.0.0.0" without a port: invalid containerPort.
set "BIND=%BIND: =%"
set "BIND=%BIND:"=%"
set "PORT_N=%PORT_N: =%"
set "PORT_N=%PORT_N:"=%"
if not defined BIND set "BIND=0.0.0.0"
if not defined PORT_N set "PORT_N=8000"

if not exist "%MODEL%" (
    echo ERROR: missing %MODEL%
    echo Put the F16 GGUF in models\ - see models\README.txt
    exit /b 1
)

where docker >nul 2>nul || (echo ERROR: docker not in PATH. & exit /b 1)
docker image inspect %IMAGE% >nul 2>&1
if errorlevel 1 (
    echo ERROR: image %IMAGE% not found. Run scripts\build.cmd or import_offline.cmd
    exit /b 1
)

call :check_driver
if errorlevel 1 exit /b 1

docker rm -f %CONTAINER% 2>nul
rem --stop-timeout 60: the entrypoint trap shuts uvicorn down gracefully, so a
rem short in-flight request can finish instead of being SIGKILLed at 10 s.
docker run -d --gpus all --shm-size=2g --name %CONTAINER% --restart unless-stopped ^
  --log-opt max-size=10m --log-opt max-file=3 --stop-timeout 60 ^
  -p %BIND%:%PORT_N%:8114 ^
  %COMPAT_ARG% ^
  -v "%ROOT%\models:/models:ro" ^
  -e AC_FAMILY=qwen3_asr ^
  -e AC_MODEL_ID=qwen3-asr ^
  -e AC_MODEL_NAME=Qwen3-ASR-1.7B ^
  -e AC_MODEL_PATH=/models/qwen3-asr-1.7b-f16.gguf ^
  -e AC_MODEL_STREAM_ID=qwen3-asr-stream ^
  -e AC_DEFAULT_LANGUAGE=auto ^
  -e AC_BACKEND=cuda ^
  -e AC_THREADS=8 ^
  -e AC_SOFT_GAIN=0 ^
  -e AC_PERF_MODE=off ^
  -e AC_CHUNK_MODE=vad ^
  -e AC_CHUNK_MODE_NO_VAD=fixed ^
  -e AC_CHUNK_SECONDS=90 ^
  -e AC_STREAM_CHUNK_SECONDS=30 ^
  -e AC_STREAM_ENABLED=1 ^
  -e AC_VAD_PATH=/opt/shield/vad/firered-vad-f32.gguf ^
  -e AC_INFER_TIMEOUT_SEC=600 ^
  -e AC_BUSY_TIMEOUT_MS=600000 ^
  -e AC_QUEUE_TIMEOUT_SEC=300 ^
  %IMAGE%

if errorlevel 1 (
    echo DOCKER RUN FAILED
    echo If the message mentions "requirement error" and "cuda", see the driver
    echo notes at the top of this file ^(driver 575+ or AC_ALLOW_OLD_DRIVER=1^).
    exit /b 1
)
echo Shield ASR Qwen3 GPU: http://localhost:%PORT_N%/v1/audio/transcriptions
echo Bind: %BIND%  ^(0.0.0.0 required for LAN / Shield.Estimator^)
if defined COMPAT_ARG echo GPU: NVIDIA driver requirement check disabled ^(AC_ALLOW_OLD_DRIVER^)
echo Models: %ROOT%\%MODEL%
echo CPU variant: scripts\run_qwen3_cpu.cmd ^(port 8000; override PORT_N to run both^)
exit /b 0

:check_driver
rem The image needs a driver whose CUDA version is >= 12.9: 575.51.03 on Linux,
rem 576.02 on Windows, so the branch number 575 is the threshold here.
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
if %DRV_MAJOR% GEQ 575 exit /b 0

echo [gpu] WARNING: host NVIDIA driver %DRV_MAJOR%.x is older than 575.51.03,
echo       which the CUDA 12.9 runtime in this image requires
echo       ^(575.51.03 on Linux, 576.02 on Windows^).
if defined ALLOW_OLD_DRIVER (
    echo [gpu] AC_ALLOW_OLD_DRIVER=1 - disabling the driver requirement check;
    echo       the image's forward-compatibility CUDA libraries will be used.
    set "COMPAT_ARG=-e NVIDIA_DISABLE_REQUIRE=true"
    exit /b 0
)
echo.
echo   Fix A ^(recommended^): install NVIDIA driver 575 or newer, then re-run.
echo   Fix B: set AC_ALLOW_OLD_DRIVER=1 to run on the image's forward-compat
echo          CUDA libraries ^(host driver 535+; NVIDIA does not support this^).
echo   Fix C: scripts\run_qwen3_cpu.cmd runs on CPU, no GPU required.
echo.
exit /b 1
