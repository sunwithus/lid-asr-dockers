@echo off
rem Qwen3-ASR-1.7B Q8_0 container (CPU) on the common asr-audiocpp image - same
rem image, no GPU.
rem
rem No --gpus: the NVIDIA hook never runs, so no driver requirement at all.
rem Slow on a 1.7B model - offline/emergency use, streaming is not practical.
rem Uses its own container name, so it can run beside the GPU container
rem (scripts\run_qwen3.cmd, port 8000) - override PORT_N for one of them when
rem both must run at the same time.
rem
rem Optional: set PORT_N=8000  set BIND=0.0.0.0  set AC_THREADS=16
setlocal EnableExtensions
cd /d "%~dp0.."
set "ROOT=%CD%"
set "MODEL=models\qwen3-asr-1.7b-q8_0.gguf"
set "IMAGE=asr-audiocpp:upstream"
set "CONTAINER=asr-qwen3-audiocpp-upstream-cpu"
if not defined PORT_N set "PORT_N=8000"
if not defined BIND set "BIND=0.0.0.0"
if not defined AC_THREADS set "AC_THREADS=8"

rem Pass the bind address as the first argument to override: run_qwen3_cpu.cmd 0.0.0.0
if not "%~1"=="" set "BIND=%~1"
rem Strip a stray space (from "set BIND=x && script" on one line) and quotes, or
rem docker gets "-p 0.0.0.0" without a port: invalid containerPort.
set "BIND=%BIND: =%"
set "BIND=%BIND:"=%"
set "PORT_N=%PORT_N: =%"
set "PORT_N=%PORT_N:"=%"
set "AC_THREADS=%AC_THREADS: =%"
if not defined PORT_N set "PORT_N=8000"
if not defined BIND set "BIND=0.0.0.0"
if not defined AC_THREADS set "AC_THREADS=8"

if not exist "%MODEL%" (
    echo ERROR: missing %MODEL%
    echo Put the Q8_0 GGUF in models\ - see models\README.txt
    exit /b 1
)

where docker >nul 2>nul || (echo ERROR: docker not in PATH. & exit /b 1)
docker image inspect %IMAGE% >nul 2>&1
if errorlevel 1 (
    echo ERROR: image %IMAGE% not found. Run scripts\build.cmd or import_offline.cmd
    exit /b 1
)

docker rm -f %CONTAINER% 2>nul
rem INFER/BUSY must cover AC_MAX_AUDIO_SECONDS (3600, image default) at the
rem slowest CPU RTF: 3600 s x ~0.8 = ~2900 s, so 3000 s keeps a long but
rem healthy file from being killed by the watchdog with 504 + engine restart.
rem --stop-timeout 60: the entrypoint trap shuts uvicorn down gracefully, so a
rem short in-flight request can finish instead of being SIGKILLed at 10 s.
docker run -d --shm-size=2g --name %CONTAINER% --restart unless-stopped ^
  --log-opt max-size=10m --log-opt max-file=3 --stop-timeout 60 ^
  -p %BIND%:%PORT_N%:8114 ^
  -v "%ROOT%\models:/models:ro" ^
  -e AC_FAMILY=qwen3_asr ^
  -e AC_MODEL_ID=qwen3-asr ^
  -e AC_MODEL_NAME=Qwen3-ASR-1.7B-Q8_0 ^
  -e AC_MODEL_PATH=/models/qwen3-asr-1.7b-q8_0.gguf ^
  -e AC_MODEL_STREAM_ID=qwen3-asr-stream ^
  -e AC_DEFAULT_LANGUAGE=auto ^
  -e AC_BACKEND=cpu ^
  -e AC_THREADS=%AC_THREADS% ^
  -e AC_SOFT_GAIN=0 ^
  -e AC_PERF_MODE=off ^
  -e AC_CHUNK_MODE=vad ^
  -e AC_CHUNK_MODE_NO_VAD=fixed ^
  -e AC_CHUNK_SECONDS=90 ^
  -e AC_STREAM_CHUNK_SECONDS=30 ^
  -e AC_STREAM_ENABLED=1 ^
  -e AC_VAD_PATH=/opt/shield/vad/firered-vad-f32.gguf ^
  -e AC_INFER_TIMEOUT_SEC=3000 ^
  -e AC_BUSY_TIMEOUT_MS=3000000 ^
  -e AC_QUEUE_TIMEOUT_SEC=600 ^
  %IMAGE%

if errorlevel 1 (
    echo DOCKER RUN FAILED
    exit /b 1
)
echo Shield ASR Qwen3 CPU: http://localhost:%PORT_N%/v1/audio/transcriptions
echo Bind: %BIND%  ^(0.0.0.0 required for LAN / Shield.Estimator^)
echo Threads: %AC_THREADS%  ^(slow: a 90 s chunk takes minutes^)
echo Models: %ROOT%\%MODEL%
echo GPU variant: scripts\run_qwen3.cmd ^(port 8000; override PORT_N to run both^)
exit /b 0
