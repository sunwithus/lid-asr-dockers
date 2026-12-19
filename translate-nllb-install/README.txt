================================================================
  NLLB-200 Translate + GlotLID — Docker (Meta Facebook MT + text LID)
  MT:    facebook/nllb-200-{distilled-600M | 1.3B | 3.3B} (CTranslate2)
  LID:   cis-lmu/glotlid model_v3.bin (GlotLID v3)
================================================================

[НАЗНАЧЕНИЕ]
  HTTP API перевода текста на русский (и другие цели NLLB).
  Text LID (GlotLID) с порогом confidence:
    - confidence >= LID_ACCEPT_THRESHOLD → язык из text LID
    - иначе → source_language извне (обычно от ASR)
  Встроен маппинг ISO → NLLB (~203 кода NLLB-200).
  Swagger UI: http://localhost:8023/docs

[МОДЕЛЬ В ЭТОМ КОМПЛЕКТЕ]
  3.3B float16 — facebook/nllb-200-3.3B   порт 8023
  Папка: models\nllb-200-3.3B-ct2-float16\

[ТРЕБОВАНИЯ]
  - Docker Desktop (Windows) или Docker + NVIDIA Container Toolkit (Linux)
  - NVIDIA GPU: 600M ≥2GB; 1.3B ≥4GB; 3.3B float16 ≥7GB (или int8)
  - Python 3.10+ только для scripts\download_models.ps1

[СКАЧИВАНИЕ МОДЕЛЕЙ]
  powershell -ExecutionPolicy Bypass -File scripts\download_models.ps1
  powershell -ExecutionPolicy Bypass -File scripts\download_models.ps1 -Variants "1.3B,3.3B"

  Прямые ссылки:
    GlotLID: https://huggingface.co/cis-lmu/glotlid
    600M:    https://huggingface.co/facebook/nllb-200-distilled-600M
    1.3B:    https://huggingface.co/facebook/nllb-200-1.3B
    3.3B:    https://huggingface.co/facebook/nllb-200-3.3B

  Файлы:
    models\GlotLID\model_v3.bin
    models\nllb-200-distilled-600M-ct2\
    models\nllb-200-1.3B-ct2\
    models\nllb-200-3.3B-ct2\

[ПРОВЕРКА ПАПКИ models\]
  powershell -ExecutionPolicy Bypass -File scripts\CHECK-MODELS-FILES.ps1

[ОБРАЗ DOCKER]
  Один тег: nllb-translate:local  (CPU и GPU; веса моделей снаружи в models\)
  Импорт оффлайн: scripts\import_offline.cmd
  Сборка онлайн:  scripts\build_image.cmd
  Экспорт tar:    scripts\export_image.cmd

[ЗАПУСК]
  scripts\run_container.cmd           CPU (по умолчанию)
  scripts\run_container.cmd gpu       NVIDIA GPU
  scripts\cpu\run_container.cmd       то же, что выше

[DOCKER HUB]
  DOCKERHUB.md
  scripts\push_to_dockerhub.cmd → emelyan/nllb-shield-translate:latest
  Веса моделей в образ НЕ входят.

[SMOKE-ТЕСТ]
  powershell -ExecutionPolicy Bypass -File scripts\smoke_http.ps1
  powershell -ExecutionPolicy Bypass -File scripts\smoke_http.ps1 -BaseUrl http://localhost:8021

[ОФФЛАЙН-ПЕРЕНОС]
  1. Скопируйте models\GlotLID\ и нужный models\nllb-200-*-ct2\
  2. Экспорт: scripts\export_image.cmd
  3. На целевом ПК: scripts\import_offline.cmd
  4. Запуск: scripts\run_container.cmd

[ПЕРЕМЕННЫЕ ОКРУЖЕНИЯ]
  PORT=8020
  LID_ACCEPT_THRESHOLD=0.55
  LID_MIN_CHARS=8
  LID_MIN_CHARS_CJK=4
  DEFAULT_SOURCE_LANGUAGE=en
  MAX_PARALLEL=1
  NLLB_DEVICE=cuda|cpu
  NLLB_COMPUTE_TYPE=float16|int8|float32
  NLLB_MODEL_NAME=facebook/nllb-200-1.3B
  GLOTLID_MODEL_LOCAL=/mnt/glotlid/model_v3.bin
  NLLB_MODEL_LOCAL=/mnt/nllb

[ЛИЦЕНЗИИ]
  NLLB-200: CC-BY-NC 4.0
  GlotLID: см. cis-lmu/glotlid на Hugging Face
