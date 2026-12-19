# Shield ASR API v1

**Единый HTTP-контракт для всех ASR-контейнеров.**

Все контейнеры (`asr-whisper-ct2-install`, `asr-whisper-transcribecpp-upstream`, `asr-gigaam-audiocpp-upstream`, `asr-qwen3-audiocpp-upstream`, `asr-cohere-arabic-transcribecpp-upstream`, `asr-vosk-zipformer2-install`, `asr-tiny-telegram-install`) обязаны реализовывать один и тот же набор эндпоинтов и формат ответа.

**Важно для агентов ИИ:**
- При заходе на корень `/` контейнер **обязан** делать redirect на `/docs` (Swagger UI).
- `GET /` (root) **не должен** возвращать JSON с описанием сервиса.
- `GET /health` — единственный health-check эндпоинт.
- `POST /v1/audio/transcriptions` — основной эндпоинт транскрибации (всегда возвращает JSON по схеме `AsrTranscriptionResponse`).

## Сеть (обязательно)

- Контейнер **обязан** публиковать API на **`BIND=0.0.0.0`** (в `scripts\run_container*.cmd` дефолт `BIND=0.0.0.0`). Порт хоста задаётся `PORT_N` в скриптах пакета.
- API должен быть доступен с других узлов сети (например, Shield.Estimator), а не только с localhost. Публикация только на `127.0.0.1` (loopback-only) **не допускается**.
- Проверка после запуска: `docker port <container>` должен показывать `0.0.0.0:<port>`, а не `127.0.0.1:<port>`.
- Аутентификации у API нет: доступ ограничивается сетевыми средствами (фаервол, сегментация сети), а не привязкой к loopback.
- Если GPU- и CPU-варианты одного пакета должны работать одновременно, они используют разные имена контейнеров; один из них переопределяет `PORT_N`.

### Пакеты и порты по умолчанию (как в `scripts\run_container*.cmd`)

| Пакет | Образ | Порт в контейнере | Порт на хосте (`PORT_N`) |
|-------|-------|-------------------|--------------------------|
| `asr-gigaam-audiocpp-upstream` (v4) | `gigaam-audiocpp:upstream` | 8114 | 8014 (`run_v4*.cmd`) |
| `asr-gigaam-audiocpp-upstream` (multi-v2) | `gigaam-audiocpp:upstream` | 8114 | 8015 (`run_multi_v2*.cmd`) |
| `asr-qwen3-audiocpp-upstream` | `qwen3-asr-audiocpp:upstream` | 8118 | 8000 (GPU и CPU; при одновременном запуске один переопределяет `PORT_N`) |
| `asr-cohere-arabic-transcribecpp-upstream` | `cohere-transcribe-arabic:upstream` | 8000 | 8022 (GPU и CPU) |
| `asr-whisper-ct2-install` | `whisper-asr:local` | 9000 | 9002 |
| `asr-whisper-transcribecpp-upstream` | `whisper-transcribecpp:upstream` | 8000 | 9002 |
| `asr-vosk-zipformer2-install` | `vosk-zipformer2-asr-cpu:local` | 2712 | 2712 |
| `asr-tiny-telegram-install` | `tiny-telegram-shield:local` | ASR 9004, LID 8012 | ASR uz 9004, ru 9005→9004; LID 8012 |

## Эндпоинты

| Метод | Путь | Описание |
|-------|------|----------|
| GET | `/` | Редирект на `/docs` (Swagger UI) |
| GET | `/health` | Готовность сервиса |
| POST | `/v1/audio/transcriptions` | Транскрибация (всегда JSON) |
| POST | `/v1/audio/transcriptions/stream` | Потоковая транскрибация (SSE), **опционально** — см. ниже |
| POST | `/v1/audio/language-detection` | Определение языка (опционально) |
| GET | `/docs` | Swagger UI |
| GET | `/openapi.json` | OpenAPI 3.0 |

### Поддержка по движкам (кратко)

| Возможность | whisper (`faster-whisper`) | gigaam / qwen3 `*-audiocpp:upstream` |
|-------------|---------------------------|--------------------------------------|
| `POST /v1/audio/transcriptions` | да | да |
| `POST /v1/audio/transcriptions/stream` (SSE) | **нет** → `501 not_supported` | да (Zapformer / фикс. окна) |
| `word_timestamps` | да | gigaam да; Qwen3 нет (без aligner, `words: []`); в stream обычно нет |
| `vad_filter` + `vad_parameters` | Silero **v6.3** (`silero_vad_v6.onnx`) | offline: FireRed (Qwen3) / GigaAM VAD (GigaAM, Cohere Arabic); stream: Silero в bundle |
| `segmentation` (pyannote) | нет | GigaAM torch-стек |
| `initial_prompt` | да (whisper-расширение) | нет в общем контракте |
| `task=translate` | да (multilingual whisper) | зависит от модели |
| Legacy `POST /asr` | **удалён** в whisper-пакете | по пакету |

## Запрос транскрибации

`POST /v1/audio/transcriptions` — `multipart/form-data`

| Поле | Обязательно | Описание |
|------|-------------|----------|
| `file` | да* | Аудиофайл (*алиас `audio_file`) |
| `language` | нет | Подсказка языка; `auto` или пусто — авто |
| `task` | нет | `transcribe` (по умолч.) или `translate` |
| `word_timestamps` | нет | `true` / `false` — возвращать timestamps слов (если поддерживается движком) |
| `vad_filter` | нет | `true` / `false` — VAD (Silero **v6.3** для whisper 1.2+, GigaAM VAD / FireRed для audio.cpp) |
| `encode` | нет | `true` / `false` — перекодировать через ffmpeg перед инференсом (рекомендуется true) |
| `vad_parameters` | нет | JSON-объект параметров VAD (Silero VadOptions для whisper; для gigaam — pyannote segmentation) |
| `segmentation` | нет | `auto` / `pyannote` / `time` (GigaAM, сохраняется pyannote-segmentation-3.0) |

## Ответ транскрибации (всегда JSON)

При `word_timestamps=true` в ответе присутствует массив `words` с временными метками каждого слова.

```json
{
  "text": "распознанный текст",
  "language": {
    "code": "ru",
    "confidence": 0.94,
    "source": "detected"
  },
  "duration_seconds": 42.3,
  "segments": [
    { "start": 0.0, "end": 3.2, "text": "..." }
  ],
  "words": [
    { "start": 0.1, "end": 0.4, "word": "привет" }
  ],
  "meta": {
    "engine": "faster-whisper",
    "model": "large-v3",
    "inference_seconds": 1.8,
    "extra": {}
  }
}
```

## Ошибки

HTTP 4xx/5xx, тело:

```json
{
  "error": {
    "code": "bad_request",
    "message": "описание"
  }
}
```

## Потоковая транскрибация (опционально, GigaAM audio.cpp upstream)

Эндпоинт **`POST /v1/audio/transcriptions/stream`** реализуют контейнеры
`gigaam-audiocpp:upstream` (GigaAM v4 и Multilingual-v2 на Zapformer) и
`qwen3-asr-audiocpp:upstream`. Остальные ASR-образы **не обязаны** реализовывать
маршрут: ответ **`501`** с телом `{"error":{"code":"not_supported","message":"..."}}`.

**Whisper (`asr-whisper-ct2-install`, `asr-whisper-transcribecpp-upstream`):** настоящего low-latency SSE **нет** — архитектура
Whisper (окна ~30 с, полный файл) и faster-whisper не совместимы с OpenAI-style
`transcript.text.delta` без отдельной streaming-модели. Используйте offline
`POST /v1/audio/transcriptions`; для live ASR — audio.cpp-пакеты выше или Nemotron/Parakeet
в других стеках.

Формат запроса — тот же `multipart/form-data`, что и у `/v1/audio/transcriptions`:

| Поле | Описание |
|------|----------|
| `file` / `audio_file` | Аудиофайл (как в offline; внутри перекодируется в mono 16 kHz WAV) |
| `language` | Подсказка (`auto`, `ru`, `uz`, …); для Multilingual-v2 передаётся в audio.cpp |
| `task` | Только `transcribe` |
| `endpoint_silence_ms` | Опционально: порог тишины для обрезки фразы в streaming-сессии (0 = выкл.; типично 300–500 при включённом Silero VAD в образе) |

**Ответ:** `text/event-stream` (SSE), события audio.cpp в стиле OpenAI:

- `transcript.text.partial` — снимок нарастающего текста (если модель отдаёт)
- `transcript.text.delta` — дельта текста
- `transcript.text.done` — финальный текст + `timing`
- `data: [DONE]`

Клиенту нужен **`curl -N`** или аналог без буферизации. Timestamps слов и long-form
сегментация Shield VAD **не** входят в stream — для них используйте
`POST /v1/audio/transcriptions` с `word_timestamps=true`.

Параметры образа (ENV, без пересборки меняются только через новый `docker build`):

| Переменная | По умолчанию | Смысл |
|------------|--------------|-------|
| `AC_MODEL_ID` | см. образ | id offline-модели в `server.json` |
| `AC_MODEL_STREAM_ID` | `{AC_MODEL_ID}-stream` | id второй записи (`mode: streaming`) — на него смотрит `/transcriptions/stream` |
| `AC_STREAM_FUTURE_CONTEXT_MS` | `640` | Zapformer encoder chunk: 160 / 320 / 640 мс; **больше = точнее**, медленнее по latency |
| `AC_STREAM_VAD_PATH` | Silero в bundle audio.cpp | только streaming `endpoint_silence_ms`; offline long-form — Shield GigaAM ONNX |
| `AC_STREAM_ENABLED` | `1` | `0` — отключить stream-модель и эндпоинт |

Пример:

```bash
curl -N -s -F "file=@speech.wav" -F "language=ru" -F "endpoint_silence_ms=0" ^
  http://127.0.0.1:8014/v1/audio/transcriptions/stream
```

Порты upstream: Multilingual-v2 **8015**, GigaAM v4 **8014**, Qwen3-ASR **8000** (см. `scripts\run_container*.cmd` в пакетах).

### Qwen3-ASR audio.cpp upstream

`qwen3-asr-audiocpp:upstream` (хост **8000**, bind **0.0.0.0**) реализует тот же `POST /v1/audio/transcriptions/stream`.

Окна фиксированные, не Zapformer: `AC_STREAM_CHUNK_SECONDS=30` (больше окно — точнее, выше задержка). `endpoint_silence_ms` только `0`: у Qwen3 streaming нет обрезки фразы по VAD. Пословных меток нет (forced aligner в образ не входит); при `word_timestamps=true` возвращается `words: []` и `meta.extra.words_unavailable`. Offline long-form режет FireRed VAD, окно до `AC_CHUNK_SECONDS=90`, `AC_PERF_MODE=off`.

## Legacy

- `POST /asr` — deprecated там, где ещё оставлен; в **`asr-whisper-ct2-install` удалён** (только Shield v1).
- Поле `audio_file` принимается как алиас `file` (whisper — с v1.11, проверьте образ).

## Параметры VAD и word_timestamps

- `word_timestamps=true` добавляет массив `words` в ответ (каждое слово с start/end).
- `vad_filter=true` активирует VAD перед распознаванием (уменьшает шум/тишину).
- `vad_parameters` — JSON для тонкой настройки Silero VAD (whisper) или pyannote (gigaam). Пример для whisper:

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

Или сохраняется интеграция с pyannote-segmentation-3.0 при `vad_filter=true`.
Или интеграция FireRedVAD.
Для whisper-пакетов используется Silero VAD v6.3 (`silero_vad_v6.onnx`, входы `input`/`state`/`sr`).
