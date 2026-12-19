@echo off
rem Run Cohere Transcribe Arabic ASR on CPU (same image, no GPU).
rem Optional: set PORT_N=8022  set BIND=0.0.0.0
setlocal EnableExtensions
cd /d "%~dp0.."
set "ROOT=%CD%"
set "MODEL=%ROOT%\models\cohere-transcribe-arabic-07-2026-Q8_0.gguf"
set "IMAGE=cohere-transcribe-arabic:upstream"
set "CONTAINER=asr-cohere-transcribe-arabic"
if not defined PORT_N set "PORT_N=8022"
if not defined BIND set "BIND=0.0.0.0"
if not "%~1"=="" set "BIND=%~1"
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

docker rm -f %CONTAINER% 2>nul
docker run -d --shm-size=1g --name %CONTAINER% --restart unless-stopped -p %BIND%:%PORT_N%:8000 ^
  -v "%ROOT%\models:/models:ro" ^
  -e AC_MODEL_PATH=/models/cohere-transcribe-arabic-07-2026-Q8_0.gguf ^
  -e AC_MODEL_NAME=cohere-transcribe-arabic-07-2026 ^
  -e AC_MODEL_ID=cohere-transcribe-arabic ^
  -e AC_DEFAULT_LANGUAGE=auto ^
  -e AC_BACKEND=cpu ^
  -e TRANSCRIBE_NATIVE_PROVIDER=transcribe-cpp-native ^
  %IMAGE%

if errorlevel 1 exit /b 1
echo Shield ASR Cohere Arabic (CPU): http://localhost:%PORT_N%/v1/audio/transcriptions
echo Docs:                           http://localhost:%PORT_N%/docs
echo Bind: %BIND%  ^(default 0.0.0.0 per Shield API packaging; set BIND=127.0.0.1 for local-only^)
echo Model: %MODEL%
