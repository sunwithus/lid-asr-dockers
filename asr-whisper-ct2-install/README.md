# Whisper ASR - Shield ASR API (faster_whisper)

## Структура

- `app/` - webservice.py, shield_asr_routes.py, shield_asr_schema.py
- `models/` - README.txt (веса CT2/VAD - вне образа)
- `docker/` - whisper-asr-local.tar (экспорт единого образа)
- `scripts/` - build_image, export_image, import_offline, run_container (+ gpu/cpu)
- `Dockerfile` - **один образ для GPU и CPU** (CUDA-база + CTranslate2; torch не ставится)

## Один образ: GPU / CPU / auto

Модель в образ **не запекается** - монтируется в `/models` (read-only):

```cmd
scripts\build_image.cmd
scripts\run_container.cmd        :: GPU (AC_BACKEND=cuda, --gpus all)
scripts\run_container_cpu.cmd    :: CPU (AC_BACKEND=cpu, без GPU)
```

`AC_BACKEND`:

- `cuda` - GPU (нужен `--gpus all` и драйвер NVIDIA >= 560);
- `cpu` - только CPU (по умолчанию `int8`);
- `auto` - пробует CUDA, при неудаче/отсутствии GPU переключается на CPU
  (по умолчанию в образе; `float16` на CUDA, `int8` на CPU).

Переменные (`run_container.cmd`): `AC_BACKEND`, `MODEL_NAME` (папка в `models\`,
по умолчанию `faster-whisper-large-v3-turbo-ct2`), `MODEL_DIR`, `PORT_N` (9002 / 9001 для
cpu), `BIND` (по умолчанию `0.0.0.0`), `ASR_QUANTIZATION`, `USE_GPU=1` (для
`auto`), `VAD_DIR` (`..\VAD`, монтируется в `/vad`).

## Офлайн

```cmd
scripts\import_offline.cmd
scripts\run_container_gpu.cmd
```

## API

- Endpoint: http://localhost:9002/v1/audio/transcriptions
- Документация: ASR-API.md, http://localhost:&lt;port&gt;/docs

## Сборка и экспорт

```cmd
scripts\build_image.cmd
scripts\export_image.cmd
```

## Переменные окружения

`AC_BACKEND`, `ASR_MODEL`, `ASR_MODEL_PATH`, `ASR_QUANTIZATION`, `ASR_BEAM_SIZE`,
`VAD_MODEL`, `VAD_PARAMETERS`, `MODEL_IDLE_TIMEOUT`.

Legacy-эндпоинты (`/asr`, plain-text) удалены - только Shield ASR API v1.
