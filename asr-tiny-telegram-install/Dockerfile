# Shield ASR + LID — one image, three services (Telegram models), CPU only.
# Пересборка: scripts\build_image.cmd  (нужен интернет: rust + PyPI)
# Оффлайн-перенос: scripts\export_image.cmd -> scripts\import_offline.cmd -> scripts\run_*.cmd
#
# SERVICE=asr   — POST /v1/audio/transcriptions      (tinyasr, порт 9004)
# SERVICE=lid   — POST /v1/audio/language-detection  (tinylid, порт 8012)
# SERVICE=both  — оба API в одном контейнере (9004 + 8012)

# ---- 1. Rust-мост ASR (tinyasr + Silero VAD + tinypar, без внешних crate) ----
FROM rust:1.100-bookworm@sha256:348bbd81d9ca743b08e1093f830fb4c0460cedbf34e99689bb8f68872a33efd8 AS bridge-asr

WORKDIR /build
COPY tinyasr-src/Cargo.toml tinyasr-src/Cargo.lock ./
COPY tinyasr-src/src ./src
COPY tinyasr-src/assets ./assets
COPY tinyasr-src/vendor ./vendor
# --offline/--locked: только path-зависимости, никаких обращений к crates.io
RUN cargo build --release --offline --locked \
    && strip target/release/tinyshield-asr-bridge

# ---- 2. Rust-мост LID (tinylid, без внешних crate) ----
FROM rust:1.100-bookworm@sha256:348bbd81d9ca743b08e1093f830fb4c0460cedbf34e99689bb8f68872a33efd8 AS bridge-lid

WORKDIR /build
COPY tinylid-src/Cargo.toml tinylid-src/Cargo.lock ./
COPY tinylid-src/src ./src
COPY tinylid-src/vendor ./vendor
RUN cargo build --release --offline --locked \
    && strip target/release/tinyshield-lid-bridge

# ---- 3. Статический ffmpeg ----
FROM onerahmet/ffmpeg:n7.1@sha256:4a07025b6f6cc10f5700d0590037012816496af51838fd082bc22d9594bd7ff5 AS ffmpeg

# ---- 4. Python-зависимости: venv по poetry.lock (poetry в финальный образ не попадает) ----
FROM python:3.12-bookworm@sha256:d1f53c761efb83cc3c238a8ee02e85384c7482f2b282fcbc817e5a38e3d55cd7 AS deps

ENV PIP_DEFAULT_TIMEOUT=300 \
    POETRY_HTTP_TIMEOUT=300 \
    POETRY_NO_INTERACTION=1

RUN python -m pip install --no-cache-dir poetry==2.1.3

WORKDIR /app
COPY pyproject.toml poetry.lock ./
RUN poetry config virtualenvs.in-project true \
    && poetry install --no-interaction --no-ansi \
    && /app/.venv/bin/python -c "import fastapi, fastapi_offline, uvicorn; print('deps ok')"

# ---- 5. Runtime ----
FROM python:3.12-bookworm@sha256:d1f53c761efb83cc3c238a8ee02e85384c7482f2b282fcbc817e5a38e3d55cd7

LABEL org.opencontainers.image.title="shield-tiny-telegram" \
      org.opencontainers.image.description="Shield ASR + LID API (Telegram tinyasr / tinylid, CPU)" \
      org.opencontainers.image.licenses="GPL-3.0-or-later"

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PATH="/app/.venv/bin:${PATH}" \
    PYTHONPATH="/opt/tiny/common"

WORKDIR /app

COPY --from=deps /app/.venv /app/.venv

# Общие модули (audio_io, bridge_base, http_io, схема, ошибки) — один экземпляр на оба API,
# оба приложения рядом; выбор сервиса — через ENTRYPOINT/SERVICE.
COPY app/common /opt/tiny/common
COPY app/asr /opt/tiny/asr
COPY app/lid /opt/tiny/lid
COPY app/entrypoint.sh /usr/local/bin/tiny-entrypoint
COPY app/healthcheck.py /usr/local/bin/tiny-healthcheck.py
COPY --from=ffmpeg /usr/local/bin/ffmpeg /usr/local/bin/ffmpeg
COPY --from=bridge-asr /build/target/release/tinyshield-asr-bridge /usr/local/bin/tinyshield-asr-bridge
COPY --from=bridge-lid /build/target/release/tinyshield-lid-bridge /usr/local/bin/tinyshield-lid-bridge

RUN chmod +x /usr/local/bin/tiny-entrypoint /usr/local/bin/tinyshield-asr-bridge \
    /usr/local/bin/tinyshield-lid-bridge /usr/local/bin/ffmpeg

# По умолчанию — ASR; LID включается SERVICE=lid, оба API — SERVICE=both.
# Временные файлы — в tmpfs (/dev/shm), на диск не пишутся.
ENV SERVICE=asr \
    PORT_ASR=9004 \
    PORT_LID=8012 \
    ASR_MODEL_PATH=/models/uz.tzf \
    ASR_MODEL_NAME=tinyasr-uz \
    ASR_THREADS=0 \
    ASR_BEAM=4 \
    MAX_AUDIO_SECONDS=600 \
    MAX_PARALLEL=1 \
    MAX_UPLOAD_MB=128 \
    ASR_TMP_DIR=/dev/shm \
    ASR_BRIDGE_TIMEOUT_SECONDS=3600 \
    LID_MODEL_PATH=/models/tinylid.bin \
    LID_MODEL_NAME=tinylid.bin \
    LID_MAX_AUDIO_SECONDS=30 \
    LID_BRIDGE_TIMEOUT_SECONDS=300 \
    FFMPEG_TIMEOUT_SECONDS=300 \
    TINYASR_BRIDGE_PATH=/usr/local/bin/tinyshield-asr-bridge \
    TINYLID_BRIDGE_PATH=/usr/local/bin/tinyshield-lid-bridge

EXPOSE 9004 8012

HEALTHCHECK --interval=30s --timeout=20s --start-period=90s --retries=3 \
    CMD python /usr/local/bin/tiny-healthcheck.py || exit 1

ENTRYPOINT ["/usr/local/bin/tiny-entrypoint"]
