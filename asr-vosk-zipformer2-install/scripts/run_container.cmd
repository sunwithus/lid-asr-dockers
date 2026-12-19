@echo off
setlocal EnableExtensions
cd /d "%~dp0.."
set "ROOT=%CD%"
set "MODEL_DIR=%ROOT%\models\vosk-model-tajik-0.63"
set "VAD=%ROOT%\models\vad\silero_vad_v6.onnx"
set "IMAGE=vosk-zipformer2-asr-cpu:local"
set "NAME=asr-vosk-tajik-2712"
set "PORT_N=2712"

if not exist "%MODEL_DIR%\am-onnx\encoder.onnx" (
  echo ERROR: model not found: %MODEL_DIR%
  echo Run: scripts\download_model.ps1
  exit /b 1
)
if not exist "%VAD%" (
  echo ERROR: VAD not found: %VAD%
  echo Run: scripts\download_model.ps1
  exit /b 1
)

docker image inspect %IMAGE% >nul 2>&1
if errorlevel 1 (
  echo Image %IMAGE% not found — scripts\import_offline.cmd or scripts\build_image.cmd
  exit /b 1
)

docker rm -f %NAME% 2>nul

docker run -d --name %NAME% --restart unless-stopped -p %PORT_N%:%PORT_N% ^
  -v "%MODEL_DIR%:/model:ro" ^
  -v "%VAD%:/vad/silero_vad_v6.onnx:ro" ^
  -e PORT=%PORT_N% ^
  -e SHERPA_MODEL_PATH=/model ^
  -e SHERPA_VAD_MODEL=/vad/silero_vad_v6.onnx ^
  -e SHERPA_MODEL_NAME=vosk-model-tajik-0.63 ^
  -e MODEL_LANGUAGE=tg ^
  -e SHERPA_SAMPLE_RATE=16000 ^
  -e SHERPA_PROVIDER=cpu ^
  -e SHERPA_NUM_THREADS=4 ^
  %IMAGE%

if errorlevel 1 exit /b 1
echo Shield ASR: http://localhost:%PORT_N%/docs
endlocal