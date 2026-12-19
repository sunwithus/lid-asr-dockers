Whisper ASR - Shield ASR API (faster_whisper)

Структура:
  app/       webservice.py, shield_asr_routes.py, shield_asr_schema.py
  models/    README.txt (веса CT2/VAD - вне образа)
  docker/    whisper-asr-local.tar (экспорт единого образа)
  scripts/   build_image, export_image, import_offline, run_container (+ gpu/cpu)
  Dockerfile один образ для GPU и CPU (CUDA-база + CTranslate2, без torch)

ОДИН ОБРАЗ ДЛЯ GPU/CPU (модель монтируется в /models, в образ НЕ запекается):
  AC_BACKEND=cuda  - GPU (--gpus all, драйвер NVIDIA >= 560)
  AC_BACKEND=cpu   - CPU (int8)
  AC_BACKEND=auto  - пробует CUDA, затем CPU (значение по умолчанию в образе)

Запуск:
  scripts\build_image.cmd
  scripts\run_container.cmd       GPU, CUDA, порт 9002
  scripts\run_container_cpu.cmd   CPU, порт 9001
  (env: AC_BACKEND, MODEL_NAME, MODEL_DIR, PORT_N, BIND, ASR_QUANTIZATION, VAD_DIR)

  Другая модель:  set MODEL_NAME=faster-whisper-large-v3-turbo-ct2 && scripts\run_container.cmd
  auto + GPU:     set USE_GPU=1 && scripts\run_container.cmd

Модель: -v <CT2-модель>:/models:ro  -e ASR_MODEL=/models -e ASR_MODEL_PATH=/models
VAD:    -v D:\_Install\VAD:/vad:ro  -e VAD_MODEL=/vad/silero_vad_v6.onnx
        (run_container.cmd делает это автоматически, если ..\VAD\silero_vad_v6.onnx есть)

Офлайн:
  scripts\import_offline.cmd
  scripts\run_container_gpu.cmd

API: http://localhost:9002/v1/audio/transcriptions
Документация: ASR-API.md, http://localhost:<port>/docs

Сборка/экспорт:
  scripts\build_image.cmd
  scripts\export_image.cmd   -> docker\whisper-asr-local.tar

Переменные: AC_BACKEND, ASR_MODEL, ASR_MODEL_PATH, ASR_QUANTIZATION,
ASR_BEAM_SIZE, VAD_MODEL, VAD_PARAMETERS, MODEL_IDLE_TIMEOUT.
Legacy-эндпоинты (/asr, plain-text) удалены - только Shield ASR API v1.

---
Модели (НЕ входят в Docker-образ - скачать отдельно):
CTranslate2 Whisper модели (например whisper-podlodka-turbo-ct2-float16):
  кладутся в models\ и монтируются в /models
  Официальные модели:
  - https://huggingface.co/Systran (оригинал faster-whisper)
  - https://huggingface.co/podlodka (русскоязычные turbo модели)
  - конвертация: https://github.com/SYSTRAN/faster-whisper#whisper

VAD (Silero ONNX v6.3):
  каталог моделей в VAD_DIR (обычно D:\_Install\VAD), файл silero_vad_v6.onnx
  (Silero VAD v6.3, входы input/state/sr; app/vad_patch.py поддерживает и старый v6.0 h/c)
  репозиторий: https://github.com/snakers4/silero-vad
  https://raw.githubusercontent.com/snakers4/silero-vad/v6.3/src/silero_vad/data/silero_vad.onnx
