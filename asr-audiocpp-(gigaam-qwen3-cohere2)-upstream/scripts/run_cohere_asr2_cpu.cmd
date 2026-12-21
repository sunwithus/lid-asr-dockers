@echo off
rem Cohere Transcribe 2.0 2B Q8_0 container (CPU) on the common asr-audiocpp
rem image - same image, no GPU.
rem
rem No --gpus: the NVIDIA hook never runs, so no driver requirement at all.
rem Slow on a 2B model - offline/emergency use, streaming is not practical.
rem Uses its own container name, so it can run beside the GPU container
rem (scripts\run_cohere_asr2.cmd, port 8024) - override PORT_N for one of them
rem when both must run at the same time.
rem
rem Optional: set PORT_N=8024  set BIND=0.0.0.0  set AC_THREADS=16
setlocal EnableExtensions
cd /d "%~dp0.."
set "ROOT=%CD%"
set "MODEL=models\cohere-transcribe-2.0-q8_0.gguf"
set "IMAGE=asr-audiocpp:upstream"
set "CONTAINER=asr-cohere-audiocpp-upstream-cpu"
if not defined PORT_N set "PORT_N=8024"
if not defined BIND set "BIND=0.0.0.0"
if not defined AC_THREADS set "AC_THREADS=8"

rem Pass the bind address as the first argument to override: run_cohere_asr2_cpu.cmd 0.0.0.0
if not "%~1"=="" set "BIND=%~1"
rem Strip a stray space (from "set BIND=x && script" on one line) and quotes, or
rem docker gets "-p 0.0.0.0" without a port: invalid containerPort.
set "BIND=%BIND: =%"
set "BIND=%BIND:"=%"
set "PORT_N=%PORT_N: =%"
set "PORT_N=%PORT_N:"=%"
set "AC_THREADS=%AC_THREADS: =%"
if not defined PORT_N set "PORT_N=8024"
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
  -e AC_FAMILY=cohere_asr2 ^
  -e AC_MODEL_ID=cohere-asr2 ^
  -e AC_MODEL_NAME=Cohere-Transcribe-2.0-2B-Q8_0 ^
  -e AC_MODEL_PATH=/models/cohere-transcribe-2.0-q8_0.gguf ^
  -e AC_MODEL_STREAM_ID=cohere-asr2-stream ^
  -e AC_DEFAULT_LANGUAGE=auto ^
  -e AC_BACKEND=cpu ^
  -e AC_THREADS=%AC_THREADS% ^
  -e AC_SOFT_GAIN=0 ^
  -e AC_CHUNK_MODE=quiet_energy ^
  -e AC_CHUNK_MODE_NO_VAD=fixed ^
  -e AC_CHUNK_SECONDS=35 ^
  -e AC_STREAM_CHUNK_MODE=quiet_energy ^
  -e AC_STREAM_CHUNK_SECONDS=15 ^
  -e AC_TRANSCRIPT_MODE=verbatim ^
  -e AC_MAX_TOKENS=512 ^
  -e AC_NUM_BEAMS=1 ^
  -e AC_LENGTH_PENALTY=1.0 ^
  -e AC_STREAM_ENABLED=1 ^
  -e AC_VAD_PATH=/opt/shield/vad/silero_vad_16k.safetensors ^
  -e AC_INFER_TIMEOUT_SEC=3000 ^
  -e AC_BUSY_TIMEOUT_MS=3000000 ^
  -e AC_QUEUE_TIMEOUT_SEC=600 ^
  %IMAGE%

if errorlevel 1 (
    echo DOCKER RUN FAILED
    exit /b 1
)
echo Shield ASR Cohere Transcribe 2.0 2B CPU: http://localhost:%PORT_N%/v1/audio/transcriptions
echo Bind: %BIND%  ^(0.0.0.0 required for LAN / Shield.Estimator^)
echo Threads: %AC_THREADS%  ^(slow: a 35 s chunk takes minutes on CPU^)
echo Models: %ROOT%\%MODEL%
echo GPU variant: scripts\run_cohere_asr2.cmd ^(port 8024; override PORT_N to run both^)
exit /b 0
