# Whisper ASR - Shield ASR API

**Сервис:** `http://localhost:9002` (GPU, см. `scripts\run_container_gpu.cmd`)  
**Образ (один для GPU/CPU):** `whisper-asr:local`  
**Экспорт:** `docker\whisper-asr-local.tar`  
**Документация:** [`D:\_Install\_Api-shield-asr\SHIELD-ASR-API.md`](../_Api-shield-asr/SHIELD-ASR-API.md)  
**Движок:** faster-whisper 1.2+ (CTranslate2)

---

## Один образ: GPU / CPU / auto

| `AC_BACKEND` | Режим | Запуск |
|--------------|-------|--------|
| `cuda` | GPU (CUDA 12, cuDNN) | `scripts\run_container.cmd` (`--gpus all`) |
| `cpu` | только CPU (int8) | `scripts\run_container_cpu.cmd` |
| `auto` | пробует CUDA, затем CPU | `set AC_BACKEND=auto && scripts\run_container.cmd` |

- Модель **не запекается** в образ: каталог CT2 монтируется в `/models` (ro),
  `ASR_MODEL=/models`, `ASR_MODEL_PATH=/models`.
- По умолчанию: `float16` на CUDA, `int8` на CPU, `HF_HUB_OFFLINE=1`.
- Legacy `ASR_DEVICE=cuda|cpu` по-прежнему принимается (если `AC_BACKEND` не задан).

---

## Swagger / OpenAPI

- `http://localhost:<port>/docs`
- `http://localhost:<port>/openapi.json`

---

## Эндпоинты

| Метод | Путь | Whisper |
|-------|------|---------|
| GET | `/health` | да |
| POST | `/v1/audio/transcriptions` | да |
| POST | `/v1/audio/transcriptions/stream` | **501** `not_supported` |
| POST | `/v1/audio/language-detection` | да |

Потоковый SSE для whisper **не поддерживается** (контекстное Whisper / offline-файл).
Для live/streaming - `gigaam-*-audiocpp` или `qwen3-asr-audiocpp` (см. Shield doc).

Inference выполняется в thread pool - **`GET /health` отвечает во время загрузки/транскрибации**.

---

## Переменные окружения (Docker `-e`)

| Переменная | Описание |
|------------|----------|
| `AC_BACKEND` | `cuda`, `cpu`, `auto` (по умолчанию `auto`) |
| `ASR_MODEL` / `ASR_MODEL_PATH` | путь к модели / cache (по умолчанию `/models`) |
| `ASR_QUANTIZATION` | `float16`, `int8`, `float32` (по умолчанию: float16 на CUDA, int8 на CPU) |
| `ASR_BEAM_SIZE` | Beam search (по умолчанию `5`, 1-10) |
| `VAD_MODEL` | путь к `.onnx` - **Silero v6** (`/vad/silero_vad_v6.onnx`) |
| `VAD_PARAMETERS` | JSON параметров VAD (env) |
| `MODEL_IDLE_TIMEOUT` | Выгрузка модели по простою (0 = не выгружать) |
| `HF_HUB_OFFLINE` | `1` в образе по умолчанию |

---

## `GET /health`

Shield ASR health JSON (`api_version` **1.1.0**).

---

## `POST /v1/audio/transcriptions`

`multipart/form-data` - поле `file` или алиас `audio_file`.

| Поле | Тип | По умолчанию | Описание |
|------|-----|----------------|----------|
| `file` / `audio_file` | binary | - | Обязательно: файл аудио. |
| `encode` | bool | `true` | Перекодировать через ffmpeg. |
| `language` | string | auto | Язык (код или имя) - либо авто. |
| `task` | string | `transcribe` | `transcribe` или `translate`. |
| `vad_filter` | bool | `false` | Silero VAD v6. |
| `vad_parameters` | string (JSON) | см. ниже | Только при `vad_filter=true`. |
| `word_timestamps` | bool | `false` | Таймкоды слов. |
| `initial_prompt` | string | - | Контекстная подсказка (whisper). |

### `vad_parameters` (Silero v6 / faster-whisper)

Приоритет: env `VAD_PARAMETERS` → поля запроса.

| Поле | Тип | По умолчанию | Описание |
|------|-----|----------------|----------|
| `threshold` | float | `0.25` | Порог начала речи (`onset`) |
| `neg_threshold` | float \| null | `0.05` | Порог конца речи (`offset`) |
| `min_speech_duration_ms` | int | `200` | Мин. длительность речи, мс |
| `max_speech_duration_s` | float \| null | `300` | Макс. длина сегмента, с |
| `min_silence_duration_ms` | int | `300` | Мин. пауза между сегментами, мс |
| `speech_pad_ms` | int | `400` | Отступ вокруг речи, мс |

```json
{
  "threshold": 0.25,
  "neg_threshold": 0.05,
  "min_speech_duration_ms": 200,
  "max_speech_duration_s": 300,
  "min_silence_duration_ms": 300,
  "speech_pad_ms": 400
}
```

Ответ - Shield ASR JSON (`text`, `language`, `segments`, `words`, `meta`).

Ошибки: всегда JSON `{"error":{"code","message"}}`.

---

## `POST /v1/audio/language-detection`

| Поле | Тип | По умолчанию | Описание |
|------|-----|----------------|----------|
| `file` / `audio_file` | binary | обязательное | Файл аудио. |
| `encode` | bool | `true` | |

---

## Модели и VAD

Модель CT2 и VAD **не входят** в образ - монтируются отдельно:
`-v <модель>:/models:ro`, `-v D:\_Install\VAD:/vad:ro`,
`ASR_MODEL=/models`, `VAD_MODEL=/vad/silero_vad_v6.onnx`.

Подробнее - `models/README.txt`, `scripts/run_container.cmd`.

VAD v6: `D:\_Install\VAD\silero_vad_v6.onnx`; `run_container.cmd` монтирует этот
каталог в `/vad` автоматически, если файл есть (иначе используется встроенный VAD).
