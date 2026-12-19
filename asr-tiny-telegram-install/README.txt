Shield ASR + LID — ОДИН образ, три сервиса (модели Telegram), CPU
=================================================================

Один docker-образ: tiny-telegram-shield:local
  SERVICE=asr   — Shield ASR API   (tinyasr),  POST /v1/audio/transcriptions      (порт 9004)
  SERVICE=lid   — Shield LID API   (tinylid),  POST /v1/audio/language-detection  (порт 8012)
  SERVICE=both  — оба API в одном контейнере (9004 + 8012)

Контракт HTTP — D:\_Install\_Api-shield-asr (API v1.1.0):
  GET  /                      redirect на /docs
  GET  /health, /docs, /openapi.json, /v1/languages
  POST /v1/audio/transcriptions          (tinyasr; stream -> 501 not_supported)
  POST /v1/audio/language-detection      (tinylid)

Движки (те же модели, что в Telegram):
  tinyasr — INT4 Zipformer2/TDT, ~30–38 МБ на язык, CPU, встроенные Silero VAD
            и tinypar (пунктуация, капитализация, абзацы, таймкоды слов)
  tinylid — 4-bit Whisper-tiny encoder, 4.4 МБ, 78 языков, CPU
  https://github.com/dkaraush/tinyasr  |  https://huggingface.co/LifeAi-dev/tinyasr
  Лицензия кода и весов: GPL-3.0-or-later (исходники: tinyasr-src\, tinylid-src\).

Почему один образ
  Оба Rust-моста вместе весят ~5 МБ, зависимости Python общие (poetry.lock),
  поэтому объединённый образ (~1.54 ГБ на диске, tar ~400 МБ) заменяет два
  образа по ~1.54 ГБ. Модели по-прежнему монтируются извне.

Модели (models\, монтируется в /models ro)
  uz.tzf            39 151 265 байт — en, uz-Latn, uz-Latin-Russian, uz-Cyrl
  en-ru-uk.tzf      38 257 705 байт — en, ru, uk
  tinylid.bin        4 443 098 байт — 78 языков + other
  tinylid-59-v15.bin 4 438 743 байт — 59 языков + other (LID_MODEL_PATH)
  SHA256 — в models\README.txt (download_model.ps1 проверяет хеши)

Быстрый старт (из каталога пакета)
  scripts\import_offline.cmd        :: docker load -i docker\tiny-telegram-shield-local.tar
  scripts\run_container_lid.cmd     :: LID (порт 8012, как в appsettings) -> http://127.0.0.1:8012/docs
  scripts\run_container_uz.cmd      :: ASR узбекский  -> http://127.0.0.1:9004/docs
  scripts\run_container_ru.cmd      :: ASR русский    -> http://127.0.0.1:9005/docs
  scripts\run_both.cmd              :: оба API в одном контейнере (9004 + 8012)

  Вместо двух контейнеров можно поднять один:
    docker run -d --name tiny-telegram --restart unless-stopped --init ^
      --memory 3g --shm-size 256m --log-opt max-size=10m --log-opt max-file=3 ^
      -p 9004:9004 -p 8012:8012 ^
      -e SERVICE=both ^
      -v "D:\_Install\asr-tiny-telegram-install\models:/models:ro" ^
      tiny-telegram-shield:local
  (PORT_LID по умолчанию 8012; язык LID и модель ASR задаются
   LID_MODEL_PATH / ASR_MODEL_PATH; для русского ASR — ASR_MODEL_PATH=/models/en-ru-uk.tzf)

Сборка / перенос
  scripts\build_image.cmd           :: нужен интернет: rust:1.100-bookworm + PyPI
                                       зависимости ставятся по poetry.lock (воспроизводимо),
                                       poetry в финальный образ не попадает
  scripts\export_image.cmd          :: docker\tiny-telegram-shield-local.tar

Проверка
  powershell -ExecutionPolicy Bypass -File scripts\smoke_http.ps1
  powershell -ExecutionPolicy Bypass -File scripts\smoke_http.ps1 -BaseUrl http://127.0.0.1:8012 -Audio D:\audio\ru.mp3
  Скрипт сам определяет движок по /health (tinyasr -> транскрибация, tinylid -> LID).

Аудио и память
  Входные форматы: WAV, MP3, OGG/Opus, M4A/MP4/AAC, FLAC и всё, что читает ffmpeg.
  Вход подаётся в ffmpeg через memfd (анонимный файл в RAM, seekable — поэтому
  M4A/MP4 работают), результат декодирования (raw f32le 16 kHz mono) лежит в
  tmpfs (/dev/shm). На диск контейнера временные файлы не пишутся.
  Размер загрузки ограничен MAX_UPLOAD_MB (по умолчанию 128) — иначе HTTP 413.

Надёжность
  /health — это liveness: плюс к HTTP 200 проверяется пинг Rust-моста (hello).
  Зависший мост сбрасывается по таймауту (ASR_BRIDGE_TIMEOUT_SECONDS=3600,
  LID_BRIDGE_TIMEOUT_SECONDS=300) и перезапускается при следующем запросе/health.
  healthcheck.py считает контейнер здоровым только при status == "ok".
  В режиме both падение любого из двух API останавливает контейнер (entrypoint
  использует wait -n), и Docker перезапускает его целиком.

ENV
  SERVICE            asr | lid | both                       (по умолчанию asr)
  PORT               порт выбранного сервиса               (по умолчанию PORT_ASR / PORT_LID)
  PORT_ASR           9004  (режим both)
  PORT_LID           8012  (режим both; совпадает с LanguageIdentification в appsettings)
  ASR_MODEL_PATH     /models/uz.tzf
  ASR_MODEL_NAME     tinyasr-uz (для /health и meta.model)
  ASR_THREADS        0 = min(4, ядра)
  ASR_BEAM           4 (1 = greedy, быстрее)
  MAX_AUDIO_SECONDS  600 (ASR; лишнее обрезается ffmpeg)
  MAX_PARALLEL       1 (мосты однопоточные, запросы сериализуются)
  MAX_UPLOAD_MB      128 (лимит размера загружаемого файла, иначе 413)
  ASR_TMP_DIR        /dev/shm (tmpfs для raw-файлов; по умолчанию /dev/shm, если есть)
  ASR_BRIDGE_TIMEOUT_SECONDS   3600 (таймаут ответа моста ASR, с)
  LID_BRIDGE_TIMEOUT_SECONDS   300  (таймаут ответа моста LID, с)
  FFMPEG_TIMEOUT_SECONDS       300  (таймаут декодирования ffmpeg, с)
  CORS_ORIGINS       * (список через запятую; при "*" credentials отключаются)
  LID_MODEL_PATH     /models/tinylid.bin
  LID_MODEL_NAME     tinylid.bin
  LID_MAX_AUDIO_SECONDS 30 (LID использует первые 30 с)

Точность и скорость (ASR)
  language=uz для uz.tzf включает все варианты (Latn/Cyrl/Latin-Russian) — точнее,
  но примерно в 3 раза медленнее; для скорости указывайте uz-Latn или uz-Cyrl.
  auto — все языки модели. Для стабильного качества на en-ru-uk лучше фиксировать
  language=ru / uk / en: при auto модель может перепутать близкие ru/uk.
  Код ответа — ISO 639-1, исходный код — meta.extra.model_lang.
  confidence = null (tinyasr не даёт калиброванной вероятности), source =
  requested|model.

LID
  Код — ISO 639-1/639-3, top5 в meta.extra.top5, исходный код — engine_code.
  candidates=ru,uz,en ограничивает набор (как языки клавиатуры в Telegram).
  Класс "other" -> {"code":"none","confidence":0.0}, причина в meta.extra.reason.

Состав пакета
  app\common\     общие модули: audio_io.py, bridge_base.py, http_io.py,
                  shield_asr_schema.py, shield_errors.py (монтируются в /opt/tiny/common)
  app\asr\        FastAPI ASR (main.py, bridge.py, langs.py)
  app\lid\        FastAPI LID (main.py, bridge.py, language_names.py)
  app\entrypoint.sh, app\healthcheck.py
  tinyasr-src\    Rust-мост tinyshield-asr-bridge + vendor\tinyasr (rev d3834d1)
  tinylid-src\    Rust-мост tinyshield-lid-bridge  + vendor\tinylid (rev 64739ce)
  models\         uz.tzf, en-ru-uk.tzf, tinylid.bin, tinylid-59-v15.bin
  scripts\        build/export/import/run/download/smoke
  docker\         tiny-telegram-shield-local.tar
  pyproject.toml, poetry.lock

Отдельные пакеты ..\asr-tinyasr-install и ..\langid-tinylid-install остаются
самостоятельными (свои образы и tar) — этот пакет их не заменяет, а дополняет.

Атрибуция
  tinyasr / tinylid © Dmytro Karaush, GPL-3.0-or-later.
  Silero VAD © Silero Team (tinyasr-src\assets\SILERO_VAD_LICENSE.txt).
