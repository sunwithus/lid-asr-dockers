## Базовый образ

- **Python:** `python:3.12-bookworm` (CPU и как источник CPython для GPU); в Dockerfile закреплён по digest.
- **GPU ASR (whisper, cohere):** `nvidia/cuda:12.6.3-cudnn-runtime-ubuntu24.04` (закреплён по digest) + `COPY --from=python:3.12-bookworm@sha256:... /usr/local`.
- **GPU ASR (audio.cpp: gigaam, qwen3):** `ghcr.io/0xshug0/audio.cpp:0.9.8-mr3-acemusic-full-cuda12@sha256:...` (upstream-образ с CUDA 12.9.2, требует драйвер 575.51.03+ Linux / 576.02+ Windows).
- **Один образ для GPU/CPU (рекомендуется):** один Docker image; выбирается env `AC_BACKEND=cuda` (GPU) / `AC_BACKEND=cpu` (CPU) / `auto` (сначала CUDA, потом CPU). Модель монтируется в `/models` (не входит в образ).
- **Vosk:** `python:3.12-bookworm` (закреплён по digest), зависимости из `requirements-docker.txt` закреплены точными версиями.
- Без отдельного venv для Poetry — `poetry config virtualenvs.in-project true`, `PATH=/app/.venv/bin`.

## Обязательно

- Swagger UI оффлайн: пакет `fastapi-offline` только через Poetry (`pyproject.toml`), без дублирующего `pip install`.
- Ошибки HTTP: JSON `{"error":{"code","message"}}` (см. `shield_errors.py` в whisper / `main.py` в audio.cpp).
- Единый контракт: `_Api-shield-asr/SHIELD-ASR-API.md`, `shield_asr_schema.py` (`api_version` 1.1.0).
- **Сеть: API публикуется на `BIND=0.0.0.0` всегда** (в `scripts\run_container*.cmd` дефолт `BIND=0.0.0.0`). Сервис должен быть доступен с других узлов сети (например, Shield.Estimator), а не только с localhost; `127.0.0.1` / loopback-only не допускается. API без аутентификации — ограничение доступа только на уровне сети/фаервола.
- Порт хоста задаётся `PORT_N` в `scripts\run_container*.cmd` пакета: gigaam v4 — 8014, gigaam multi-v2 — 8015, qwen3 — 8000, cohere Arabic — 8022, whisper (faster-whisper) — 9002 GPU, whisper (transcribe.cpp) — 9002, vosk — 2712, tinyasr — 9004/9005, LID tiny — 8012.
