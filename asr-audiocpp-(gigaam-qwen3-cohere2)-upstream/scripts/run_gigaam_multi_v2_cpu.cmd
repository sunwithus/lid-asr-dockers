@echo off
rem Q8_0 CPU variant of run_gigaam_multi_v2.cmd - same container name/port (run one or the other).
rem No --gpus and AC_BACKEND=cpu; gen_config.py writes the backend into
rem /tmp/audiocpp_server.json at every container start. libcuda.so.1 (linked by
rem audiocpp_server) comes from the image's CUDA compat libraries via the
rem entrypoint when no GPU device is visible.
setlocal EnableExtensions
cd /d "%~dp0.."
set "ROOT=%CD%"
set "MODEL=models\gigaam-multilingual-v2-rnnt-q8_0.gguf"
set "IMAGE=asr-audiocpp:upstream"
set "CONTAINER=asr-gigaam-multi-v2-audiocpp-upstream"
if not defined PORT_N set "PORT_N=8015"
if not defined BIND set "BIND=0.0.0.0"
if not "%~1"=="" set "BIND=%~1"
rem Strip a stray space (from "set BIND=x && script" on one line) and quotes,
rem or docker gets "-p 0.0.0.0" without a port: invalid containerPort.
set "BIND=%BIND: =%"
set "BIND=%BIND:"=%"
set "PORT_N=%PORT_N: =%"
set "PORT_N=%PORT_N:"=%"
if not defined BIND set "BIND=0.0.0.0"
if not defined PORT_N set "PORT_N=8015"

if not exist "%MODEL%" (
    echo ERROR: missing %MODEL%
    echo Put GGUF in models\ - see models\README.txt
    exit /b 1
)

where docker >nul 2>nul || (echo ERROR: docker not in PATH. & exit /b 1)
docker image inspect %IMAGE% >nul 2>&1
if errorlevel 1 (
    echo ERROR: image %IMAGE% not found. Run scripts\build.cmd or import_offline.cmd
    exit /b 1
)

docker rm -f %CONTAINER% 2>nul
docker run -d --shm-size=2g --name %CONTAINER% --restart unless-stopped ^
  --log-opt max-size=10m --log-opt max-file=3 --stop-timeout 60 ^
  -p %BIND%:%PORT_N%:8114 ^
  -v "%ROOT%\models:/models:ro" ^
  -e AC_FAMILY=gigaam_asr ^
  -e AC_MODEL_ID=gigaam-multi-v2 ^
  -e AC_MODEL_NAME=gigaam-multilingual-v2-rnnt-q8_0 ^
  -e AC_MODEL_PATH=/models/gigaam-multilingual-v2-rnnt-q8_0.gguf ^
  -e AC_DEFAULT_LANGUAGE=auto ^
  -e AC_MODEL_STREAM_ID=gigaam-multi-v2-stream ^
  -e AC_BACKEND=cpu ^
  -e AC_THREADS=8 ^
  -e AC_HEAD=e2e ^
  -e AC_LONGFORM=gigaam_vad ^
  -e AC_VAD_ONNX=/opt/shield/vad/vad.onnx ^
  -e AC_STREAM_VAD_PATH=/opt/shield/vad/silero_vad_16k.safetensors ^
  -e AC_STREAM_FUTURE_CONTEXT_MS=640 ^
  -e AC_SOFT_GAIN=1 ^
  -e AC_FORCED_SPLIT=max ^
  -e AC_VAD_NEG_THRESHOLD=0.30 ^
  -e AC_SPLIT_CONTEXT=0.0 ^
  -e AC_INFER_TIMEOUT_SEC=90 ^
  -e AC_BUSY_TIMEOUT_MS=90000 ^
  -e AC_QUEUE_TIMEOUT_SEC=120 ^
  %IMAGE%

if errorlevel 1 exit /b 1
echo Shield ASR GigaAM multi-v2 (CPU): http://localhost:%PORT_N%/v1/audio/transcriptions
echo Bind: %BIND%  ^(0.0.0.0 required for LAN / Shield.Estimator^)
echo Models: %ROOT%\%MODEL%
echo GPU variant: scripts\run_gigaam_multi_v2.cmd ^(same container name/port^)
exit /b 0
