@echo off
setlocal EnableDelayedExpansion
REM Запуск 3.3B float16 на порту 8023. Один образ для CPU и GPU.
REM   run_container.cmd        — CPU (по умолчанию)
REM   run_container.cmd gpu      — NVIDIA GPU
set "MODE=%~1"
if /I "%MODE%"=="" set "MODE=cpu"
if /I not "%MODE%"=="cpu" if /I not "%MODE%"=="gpu" (
  echo Usage: run_container.cmd [cpu^|gpu]
  exit /b 1
)

cd /d "%~dp0.."
set "ROOT=%~dp0.."
set "IMAGE=nllb-translate:local"
set "PORT_N=8023"
set "CONTAINER_NAME=nllb-translate-3.3b-fp16"
set "GLOT=%ROOT%\models\GlotLID"
set "NLLB=%ROOT%\models\nllb-200-3.3B-ct2-float16"

docker image inspect %IMAGE% >nul 2>&1
if errorlevel 1 (
  echo.
  echo ERROR: локально нет образа %IMAGE%
  echo   Оффлайн: scripts\import_offline.cmd
  echo   Сборка:  scripts\build_image.cmd ^(нужен интернет^)
  echo.
  exit /b 1
)

if not exist "%GLOT%\model_v3.bin" (
  echo ERROR: нет %GLOT%\model_v3.bin
  exit /b 1
)
if not exist "%NLLB%\model.bin" (
  echo ERROR: нет %NLLB%\model.bin
  exit /b 1
)

set "RUN_OPTS=-e HF_HUB_OFFLINE=1 -e TRANSFORMERS_OFFLINE=1"
set "RUN_OPTS=%RUN_OPTS% -e NLLB_MODEL_NAME=facebook/nllb-200-3.3B"
set "RUN_OPTS=%RUN_OPTS% -e NLLB_MAX_SEGMENT_WORDS=6 -e NLLB_MAX_SEGMENT_CHARS=55"
set "RUN_OPTS=%RUN_OPTS% -e NLLB_RETRY_ON_COPY=1 -e NLLB_FIX_UZ_PHRASES=1"
set "RUN_OPTS=%RUN_OPTS% -e NLLB_NORMALIZE_UZ_APOSTROPHE=1 -e NLLB_BEAM_SIZE=4"
set "RUN_OPTS=%RUN_OPTS% -e LID_ACCEPT_THRESHOLD=0.55 -e LID_MIN_CHARS=8 -e LID_MIN_CHARS_CJK=4"
set "RUN_OPTS=%RUN_OPTS% -e MAX_PARALLEL=1 -e DEFAULT_SOURCE_LANGUAGE=en"
set "VOL_OPTS=-v "%ROOT%\app:/app:ro""
set "VOL_OPTS=%VOL_OPTS% -v "%GLOT%:/mnt/glotlid:ro" -e GLOTLID_MODEL_LOCAL=/mnt/glotlid/model_v3.bin"
set "VOL_OPTS=%VOL_OPTS% -v "%NLLB%:/mnt/nllb:ro" -e NLLB_MODEL_LOCAL=/mnt/nllb"

docker rm -f %CONTAINER_NAME% >nul 2>&1

if /I "%MODE%"=="gpu" (
  docker run --name %CONTAINER_NAME% -d --restart unless-stopped --gpus all -p %PORT_N%:8020 ^
    -e NVIDIA_VISIBLE_DEVICES=all -e NVIDIA_DRIVER_CAPABILITIES=compute,utility ^
    -e NLLB_DEVICE=cuda -e NLLB_COMPUTE_TYPE=float16 %RUN_OPTS% %VOL_OPTS% %IMAGE%
) else (
  REM те же веса float16 на диске; на CPU CTranslate2 считает в int8
  docker run --name %CONTAINER_NAME% -d --restart unless-stopped -p %PORT_N%:8020 ^
    -e NLLB_DEVICE=cpu -e NLLB_COMPUTE_TYPE=int8 %RUN_OPTS% %VOL_OPTS% %IMAGE%
)

if errorlevel 1 exit /b 1
echo mode=%MODE% image=%IMAGE% port=%PORT_N%
echo http://localhost:%PORT_N%/docs
endlocal