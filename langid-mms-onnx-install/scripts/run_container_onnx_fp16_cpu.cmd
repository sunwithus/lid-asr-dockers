@echo off
setlocal EnableExtensions
rem Shield LID — facebook/mms-lid-126 ONNX FP16, CPU (без GPU).
rem Та же модель и порт 8012, что run_container_onnx_fp16.cmd; запускайте что-то одно.
rem Качество то же (те же веса fp16), но ОЧЕНЬ медленно: ~60-70 с/файл.
rem Причина: ONNX Runtime CPU EP эмулирует fp16-операции wav2vec2 (нет нативных ядер).
rem Для практичного CPU нужен fp32-экспорт модели; fp16 на CPU — только аварийный вариант.
cd /d "%~dp0.."
set "ROOT=%CD%"
set "MODEL_DIR=%ROOT%\models\mms-lid-126-onnx-fp16"
set "IMAGE=mms-lid-shield-onnx:local"
set "CONTAINER_NAME=mms-lid-fp16-cpu"
set "PORT_N=8012"

if not exist "%MODEL_DIR%\model.onnx" (
    echo ERROR: model not found: %MODEL_DIR%\model.onnx
    exit /b 1
)

where docker >nul 2>nul || (echo ERROR: docker not in PATH. & exit /b 1)

docker image inspect %IMAGE% >nul 2>&1
if errorlevel 1 (
    echo Image %IMAGE% not found, loading from docker\mms-lid-shield-onnx-local.tar ...
    docker load -i "%ROOT%\docker\mms-lid-shield-onnx-local.tar" || exit /b 1
)

docker rm -f %CONTAINER_NAME% 2>nul

docker run -d -p %PORT_N%:%PORT_N% --shm-size=2g --name %CONTAINER_NAME% --restart unless-stopped ^
  -v "%ROOT%\models:/app/models:ro" ^
  -e PORT=%PORT_N% ^
  -e LID_BACKEND=onnx ^
  -e ONNX_MODEL_LOCAL=/app/models/mms-lid-126-onnx-fp16 ^
  -e LID_DEVICE=cpu ^
  -e MAX_PARALLEL_GPU=2 ^
  %IMAGE%

if errorlevel 1 exit /b 1
echo Shield LID FP16 CPU: http://localhost:%PORT_N%/v1/audio/language-detection
endlocal