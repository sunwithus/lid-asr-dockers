Whisper large-v3-turbo / transcribe.cpp 0.6.0 / Shield ASR API 1.1
=================================================================

Назначение
----------
Мультиязычный запасной ASR для языков вне основного списка Shield. Используется
оригинальный нетюнингованный OpenAI Whisper large-v3-turbo (100 языков), GGUF Q8_0
(опционально F16) и Silero VAD v6.3 (ONNX, по умолчанию; fallback — Silero VAD v6.2 GGUF).
PyTorch и CTranslate2 в образ не устанавливаются.

Единый образ GPU/CPU
--------------------
  whisper-transcribecpp:upstream

Один и тот же образ работает и на NVIDIA GPU (CUDA 12), и на CPU:
  AC_BACKEND=cuda   строго CUDA (при недоступности GPU контейнер не стартует)
  AC_BACKEND=cpu    строго CPU
  AC_BACKEND=auto   сначала пробует CUDA, затем автоматически откатывается на CPU
                    (значение по умолчанию в Dockerfile)

В образ включены оба провайдера transcribe.cpp: cu12 (CUDA 12 + CPU) и
cpu-vulkan (оптимизированные CPU-ядра AVX2/AVX-512/Zen4). Скрипт CPU-запуска
выбирает cpu-vulkan через TRANSCRIBE_NATIVE_PROVIDER=transcribe-cpp-native.
База — nvidia/cuda:12.6.3-cudnn-runtime-ubuntu24.04 с CPython 3.12 из
python:3.12-bookworm; на хосте без GPU модуль ggml-cuda не загружается и
сервис работает на CPU.

Веса не вшиваются в Docker и монтируются в /models:ro.
Основной файл:
  models\whisper-large-v3-turbo-Q8_0-v0.6.0.gguf
  SHA-256 257aa7ec9121c22c167d5e2c49e3e76b4ba0e6e27ebc13074eba0a80f8190220
Не используйте исходный models\whisper-large-v3-turbo-Q8_0.gguf без суффикса
v0.6.0: это другой файл с другой контрольной суммой, он оставлен только как исходный.

Скачать модель (из каталога пакета):
  curl -L --fail -o models\whisper-large-v3-turbo-Q8_0-v0.6.0.gguf ^
    https://huggingface.co/handy-computer/whisper-large-v3-turbo-gguf/resolve/main/whisper-large-v3-turbo-Q8_0.gguf

Q8_0 выбран основным: в официальной таблице transcribe.cpp его WER совпадает с F16.
Для ограниченного диска есть необязательный Q4_K_M (около 536 МБ):
  curl -L --fail -o models\whisper-large-v3-turbo-Q4_K_M.gguf ^
    https://huggingface.co/handy-computer/whisper-large-v3-turbo-gguf/resolve/main/whisper-large-v3-turbo-Q4_K_M.gguf
  set MODEL_FILE=whisper-large-v3-turbo-Q4_K_M.gguf
Q4_K_M немного хуже Q8 по опубликованному WER; для максимального качества оставайтесь на Q8.
Также доступна F16 (1,63 ГБ): положите whisper-large-v3-turbo-F16.gguf в models\ и задайте
MODEL_FILE=whisper-large-v3-turbo-F16.gguf. На русской речи/пении разница с Q8_0 минимальна.

Сборка
------
  scripts\build_image.cmd

Wheel-файлы движка и NVIDIA runtime находятся в wheels\ и не скачиваются во время
сборки. Базовый образ CUDA и Python API-зависимости при первой сборке требуют сеть.

Запуск GPU (порт 8000)
----------------------
  scripts\run_container.cmd

Для режима auto с пробросом GPU:
  set AC_BACKEND=auto
  set USE_GPU=1
  scripts\run_container.cmd

Запуск CPU (порт 8001, тот же образ)
------------------------------------
  scripts\run_container_cpu.cmd

  API  http://localhost:8000/v1/audio/transcriptions  (GPU)
  API  http://localhost:8001/v1/audio/transcriptions  (CPU)
  Docs http://localhost:8000/docs (или :8001/docs)

Оба скрипта по умолчанию публикуют 0.0.0.0:PORT_N (см. Shield API packaging).
Порты 8000/8001 разные, поэтому GPU- и CPU-контейнеры могут работать одновременно.
Можно переопределить через set PORT_N=..., set BIND=..., set MODEL_DIR=..., set MODEL_FILE=....

CUDA wheel использует CUDA runtime 12.9. Нужен NVIDIA Container Toolkit и драйвер,
поддерживающий CUDA 12.9 (Linux 575.51.03+, Windows 576.02+). Реальный GPU-инференс
проверяется на машине с NVIDIA GPU; на машине без GPU проверен запуск CPU и auto-fallback.

Офлайн-перенос
--------------
  scripts\export_image.cmd
  scripts\import_offline.cmd

Экспорт сохраняет docker\whisper-transcribecpp-upstream.tar и обновляет
docker\SHA256SUMS.txt. Проверка SHA-256 в Git Bash из каталога docker:
  sha256sum -c SHA256SUMS.txt

HTTP API
--------
  GET  /                                redirect на /docs
  GET  /health
  GET  /docs                            offline Swagger UI
  GET  /openapi.json                    OpenAPI 3.0.3
  POST /v1/audio/transcriptions
  POST /v1/audio/language-detection
  POST /v1/audio/transcriptions/stream  501 not_supported

Пример:
  curl -F "file=@tests\audio\jfk.wav" -F "language=auto" -F "vad_filter=true" ^
       -F "word_timestamps=true" http://localhost:8000/v1/audio/transcriptions

Поля Shield: file или audio_file, language, task=transcribe, word_timestamps,
vad_filter (по умолчанию true в этом образе), encode, initial_prompt, vad_parameters.
Ошибки всегда имеют вид {"error":{"code":"...","message":"..."}}.

Ограничения движка
------------------
Whisper в transcribe.cpp 0.6.0 выдаёт сегментные, но НЕ пословные timestamps.
При word_timestamps=true API честно возвращает words: [] и meta.extra.words_unavailable;
равномерные/поддельные таймкоды слов не генерируются. SSE и diarization не добавляются.
Для large-v3-turbo capabilities.supports_translate=false, поэтому task=translate
возвращает 400 not_supported вместо непредсказуемого результата.

Защита от галлюцинаций
----------------------
1. По умолчанию используется Silero VAD v6.3 ONNX (vad\silero_vad_v6.onnx): он
   устойчиво находит тихий вокал под инструментальный аккомпанемент, где
   GGUF-версия v6.2 занижает вероятности речи. Полная тишина без речи возвращает
   200, пустой text и meta.extra.no_speech=true — Whisper вообще не вызывается.
2. VAD-участки упаковываются в окна <=30 с (нативное окно Whisper); длинные паузы
   не попадают в модель. Короткие фразы не разрезаются ради заполнения окна,
   а участки длиннее 30 с делятся по локальной паузе (минимуму энергии сигнала).
3. condition_on_prev_tokens=false и max_prev_context_tokens=0 останавливают
   распространение повторов между окнами.
4. temperature=0, temperature_inc=0.2: эталонный рецепт Whisper с fallback на
   повышение температуры при срабатывании no_speech/logprob/compression thresholds.
5. Штатный OutputRepetition/OutputTruncated обрабатывается, warning попадает в meta.
6. Таймкоды packed-окон восстанавливаются на исходную шкалу после удаления пауз;
   начало фразы рядом со склейкой привязывается к правильному VAD-участку.
7. Подряд идущие одинаковые сегменты удаляются только рядом по времени; легитимные
   повторы в разных частях записи сохраняются.

Параметры VAD по умолчанию (профиль для пения, проверен на балладе Высоцкого):
  threshold=0.2, neg_threshold=null (0.15), min_speech_duration_ms=250,
  max_speech_duration_s=15, min_silence_duration_ms=1000, speech_pad_ms=800.
  Низкий порог 0.2 нужен, чтобы не пропускать тихие вокальные строки:
  порог 0.5 терял до 50 с песни, а max_speech_duration_s=15 делит длинный
  вокал по паузам на фразы, которые затем упаковываются в окна <=30 с.
  ASR_VAD_CONFIRM_THRESHOLD (0.5) отбрасывает VAD-участки без единого кадра
  с уверенной речью >= порога: так музыкальное интро/аутро не попадает в
  Whisper и не вызывает галлюцинаций («музыка», «песня» и т.п.).

Основные ENV
------------
  AC_BACKEND              cuda, cpu или auto (ASR_BACKEND — устаревший алиас)
  TRANSCRIBE_NATIVE_PROVIDER  cu12 (по умолчанию) или transcribe-cpp-native (CPU-ядра)
  ASR_MODEL_PATH          путь GGUF внутри контейнера
  ASR_MODEL_NAME          имя модели в ответах
  ASR_THREADS             потоки Whisper (8 по умолчанию)
  ASR_VAD_THREADS         потоки VAD (2)
  ASR_KV_TYPE             f16 (по умолчанию), f32 или auto
  ASR_VAD_DEFAULT         1/0 — VAD по умолчанию для запроса
  ASR_VAD_BACKEND         auto (ONNX -> GGUF), onnx или native
  ASR_VAD_ONNX_PATH       путь к silero_vad_v6.onnx
  ASR_VAD_PATH            путь к GGUF VAD для режима native
  ASR_VAD_PARAMETERS      JSON с переопределениями VAD
  ASR_VAD_CONFIRM_THRESHOLD  порог подтверждения речи для ONNX VAD (0.5)
  ASR_CHUNK_SECONDS       <=30, по умолчанию 30
  ASR_TEMPERATURE         0.0
  ASR_TEMPERATURE_INC     0.2 — шаг повышения температуры при fallback
  ASR_MAX_UPLOAD_MB       256
  ASR_MAX_AUDIO_SECONDS   7200
  ASR_INFER_TIMEOUT_SEC   3600
  ASR_QUEUE_TIMEOUT_SEC   120
  ASR_CONDITION_ON_PREV   0; менять не рекомендуется

Проверки
--------
Модульные тесты (из каталога пакета):
  python -m unittest discover -s tests -v

Проверка запущенного контейнера:
  curl http://localhost:8001/health
  curl -F "file=@tests\audio\jfk.wav" -F "language=auto" -F "vad_filter=true" ^
       -F "word_timestamps=true" http://localhost:8001/v1/audio/transcriptions

Фактически проверено на Ryzen 7 8745HS, 8 потоков:
  - два полных CPU smoke-прогона, повторный JFK дал тот же текст;
  - JFK (11 с): около 10,7–12,2 с инференса;
  - тишина 5/35 с и шум 20 с: пустой text, no_speech=true;
  - запись 57 с «речь → 35 с тишины → речь»: обе фразы, второй сегмент
    начинается в 45,968 с, ложных повторов и текста на паузе нет;
  - песня Высоцкого «Баллада об уходе в рай» (201,9 с, MP3, language=auto):
    Silero v6 ONNX выделяет 10 участков речи (151,5 с), 7 окон, инференс ~77 с;
    все куплеты и припевы распознаны без пропусков начала и финального куплета
    (результат сохранён в tests\results\vysotsky_improved_tc.json);
  - та же запись с vad_filter=false: 3 окна, корректные обе фразы;
  - healthcheck=healthy, порт 0.0.0.0, PyTorch/CT2 отсутствуют;
  - единый CUDA/CPU-образ: CPU-провайдеры cpu-vulkan и cu12 на машине без GPU.
Реальный NVIDIA-инференс на этой машине не проверялся из-за отсутствия GPU.

Структура
---------
  app\       HTTP API, VAD, long-form, аудиодекодирование, Shield schema/errors
  models\    GGUF (монтируются в /models:ro, не входят в образ)
  vad\       Silero VAD v6.3 ONNX (основной) и v6.2 F32 GGUF (fallback)
  wheels\    закреплённые transcribe.cpp 0.6.0 (cpu-vulkan + cu12) и CUDA runtime
  scripts\   build_image.cmd, run_container.cmd, run_container_cpu.cmd,
             export_image.cmd, import_offline.cmd
  tests\     модульные тесты и аудиофикстуры
