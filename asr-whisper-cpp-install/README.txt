Whisper large-v3-turbo / whisper.cpp 1.9.6 / Shield ASR API 1.1
=============================================================

Назначение
----------
Мультиязычный Whisper large-v3-turbo на официальной библиотеке ggml-org/whisper.cpp
(тег v1.9.6, whisper-cli). Движок поддерживает beam search (в отличие от
transcribe.cpp), Silero VAD v6.3 ONNX тот же, что в
asr-whisper-transcribecpp-upstream. PyTorch и CTranslate2 в образ не устанавливаются.

Единый образ CPU + GPU (CUDA)
------------------------------
  whisper-cpp:local

  Одна сборка whisper.cpp v1.9.6 с CUDA: builder nvidia/cuda:12.6.3-devel-ubuntu24.04,
  cmake -DGGML_CUDA=ON, CUDA_ARCHITECTURES=86 (RTX 30xx). Бинарник whisper-cli
  работает и на GPU, и на CPU; бэкенд выбирается в рантайме через AC_BACKEND:
    cuda (по умолчанию) — GPU; при сбое whisper.cpp автоматически
      перезапускается на CPU (--no-gpu) с записью в лог;
    cpu                 — принудительно CPU;
    auto                — определение по /dev/nvidia* внутри контейнера.

  Runtime-образ: python:3.12-bookworm; библиотеки CUDA (libcudart, libcublas,
  libcurand) копируются из builder-стадии в /opt/shield/cuda. Модель монтируется
  в /models:ro, в образ не входит.

Во время сборки нужна сеть: git clone https://github.com/ggml-org/whisper.cpp
(тег v1.9.6), базовый образ и pip-зависимости. Веса качаются отдельно.

Модель
------
  models\ggml-large-v3-turbo-q8_0.bin (874 МБ)
  SHA-256 317eb69c11673c9de1e1f0d459b253999804ec71ac4c23c17ecf5fbe24e259a1

  curl -L --fail -o models\ggml-large-v3-turbo-q8_0.bin ^
    https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-large-v3-turbo-q8_0.bin

Сборка
------
  scripts\build_image.cmd

Запуск (порт 9002)
------------------
  scripts\run_container.cmd       — GPU (AC_BACKEND=cuda, --gpus all)
  scripts\run_container_cpu.cmd   — CPU (AC_BACKEND=cpu, без --gpus)

  API  http://localhost:9002/v1/audio/transcriptions
  Docs http://localhost:9002/docs

Оба скрипта публикуют BIND=0.0.0.0:PORT_N (Shield API packaging).
Переопределение: set PORT_N=..., set BIND=..., set MODEL_DIR=..., set MODEL_FILE=..., set ASR_THREADS=...

Офлайн-перенос
--------------
  scripts\export_image.cmd   -> docker\whisper-cpp-local.tar + SHA256SUMS.txt
  scripts\import_offline.cmd

HTTP API
--------
  GET  /                                redirect на /docs
  GET  /health
  GET  /docs                            offline Swagger UI
  GET  /openapi.json                    OpenAPI 3.0.3
  POST /v1/audio/transcriptions
  POST /v1/audio/language-detection
  POST /v1/audio/transcriptions/stream  501 not_supported

Поля Shield: file или audio_file, language, task=transcribe|translate,
word_timestamps, vad_filter (по умолчанию true), encode, initial_prompt,
vad_parameters. Ошибки: {"error":{"code":"...","message":"..."}}.

Декодирование
-------------
  ASR_BEAM_SIZE=5     beam search (0 — жадное декодирование)
  ASR_BEST_OF=5       best-of при температуре > 0
  ASR_CONDITION_ON_PREV=0  max-context 0 (как в transcribe.cpp)
  ASR_TEMPERATURE=0.0, ASR_TEMPERATURE_INC=0.2
  ASR_COMPRESSION_RATIO_THOLD=2.4, ASR_LOGPROB_THOLD=-1.0, ASR_NO_SPEECH_THOLD=0.6
  word_timestamps=true -> слова из токенов whisper.cpp (offsets токенов)

VAD
---
Silero VAD v6.3 ONNX (vad\silero_vad_v6.onnx, тот же файл) с профилем для пения:
threshold=0.2, min_speech_duration_ms=250, max_speech_duration_s=15,
min_silence_duration_ms=1000, speech_pad_ms=800, ASR_VAD_CONFIRM_THRESHOLD=0.5.
VAD-участки упаковываются в окна <=30 с (app\pipeline.py, общий с transcribecpp).

Основные ENV
------------
  AC_BACKEND, ASR_MODEL_PATH, ASR_MODEL_NAME, ASR_THREADS, ASR_WHISPER_CLI,
  ASR_VAD_ONNX_PATH, ASR_VAD_DEFAULT, ASR_VAD_PARAMETERS, ASR_VAD_CONFIRM_THRESHOLD,
  ASR_CHUNK_SECONDS (<=30), ASR_BEAM_SIZE, ASR_BEST_OF, ASR_CONDITION_ON_PREV,
  ASR_TEMPERATURE, ASR_TEMPERATURE_INC, ASR_MAX_UPLOAD_MB, ASR_MAX_AUDIO_SECONDS,
  ASR_INFER_TIMEOUT_SEC, ASR_QUEUE_TIMEOUT_SEC

Проверки
--------
Модульные тесты (из каталога пакета, PYTHONPATH=.):
  python -m unittest discover -s tests -v

Запущенный контейнер:
  curl http://localhost:9002/health
  curl -F "file=@tests\audio\jfk.wav" -F "language=auto" -F "vad_filter=true" ^
       http://localhost:9002/v1/audio/transcriptions

Структура
---------
  app\       HTTP API, whisper.cpp CLI-движок, VAD, long-form, аудиодекодирование
  models\    GGML модель (монтируется в /models:ro)
  vad\       Silero VAD v6.3 ONNX
  scripts\   build_image.cmd, run_container.cmd, run_container_cpu.cmd,
             export_image.cmd, import_offline.cmd
  tests\     модульные тесты и аудиофикстуры
