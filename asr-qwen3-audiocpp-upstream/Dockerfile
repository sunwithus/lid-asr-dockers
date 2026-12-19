# Qwen3-ASR-1.7B F16 on audio.cpp. Shield ASR API, FireRed VAD chunking.
#
# Base is the official audio.cpp image (published daily and per release on
# ghcr.io), pinned to the v0.9.8-mr3-acemusic release by tag AND digest: the
# engine binaries and model_specs live in /app, so nothing is built from source
# and no local base image is needed. Bump BASE to move to a newer build, e.g.
#   set BASE=ghcr.io/0xshug0/audio.cpp:full-cuda12      (latest amd64/arm64)
#   set BASE=ghcr.io/0xshug0/audio.cpp:0.9.8-full-cuda12
# The CUDA 12.9.2 runtime in this base needs a host NVIDIA driver of 575.51.03+
# (576.02+ on Windows/WSL2); see README.txt.
ARG BASE=ghcr.io/0xshug0/audio.cpp:0.9.8-mr3-acemusic-full-cuda12@sha256:bd7f2733b76b46803cb0e9e01122db2684762a125ae3844775099972c0c6b1bf
FROM ${BASE}

LABEL org.opencontainers.image.title="Shield ASR - Qwen3-ASR on audio.cpp" \
      org.opencontainers.image.description="OpenAI-compatible ASR API with FireRed VAD chunking" \
      org.opencontainers.image.source="https://github.com/0xShug0/audio.cpp"

# Shield Python dependencies, so the list can be reviewed without editing RUN.
COPY requirements.txt /opt/shield/requirements.txt

# The official image runs as `ubuntu` and carries the engine only. The Shield
# API is Python, so this layer adds a small venv; the base already ships ffmpeg,
# curl and python3. python3-venv is still needed: the base python3 has no
# ensurepip module, so `python3 -m venv` alone fails without it.
USER root
RUN apt-get update \
 && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
        python3-venv \
 && rm -rf /var/lib/apt/lists/* \
 && python3 -m venv /opt/venv \
 && /opt/venv/bin/pip install --no-cache-dir --upgrade pip \
 && /opt/venv/bin/pip install --no-cache-dir -r /opt/shield/requirements.txt

COPY app/ /opt/shield/app/
COPY static/ /opt/shield/static/
COPY vad/ /opt/shield/vad/
COPY scripts/docker-entrypoint.sh /opt/shield/entrypoint.sh
RUN chmod +x /opt/shield/entrypoint.sh \
 && rm -rf /opt/shield/app/__pycache__

# The base image ships an `ubuntu` user and its own engine runs as that user.
# Drop root: server.json, the PID file, scratch audio and /tmp are writable by
# ubuntu; /opt/shield, /opt/venv and /app are read-only for it.
USER ubuntu

ENV PORT=8118 \
    AC_PORT=8081 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    AC_MAX_PARALLEL=1 \
    AC_ENGINE_DIR=/app \
    AC_SERVER_JSON=/tmp/audiocpp_server.json \
    AC_FAMILY=qwen3_asr \
    AC_MODEL_ID=qwen3-asr \
    AC_MODEL_NAME=Qwen3-ASR-1.7B \
    AC_MODEL_PATH=/models/qwen3-asr-1.7b-f16.gguf \
    AC_MODEL_STREAM_ID=qwen3-asr-stream \
    AC_PERF_MODE=off \
    AC_CHUNK_MODE=vad \
    AC_CHUNK_MODE_NO_VAD=fixed \
    AC_CHUNK_SECONDS=90 \
    AC_VAD_PATH=/opt/shield/vad/firered-vad-f32.gguf \
    AC_DEFAULT_LANGUAGE=auto \
    AC_BACKEND=cuda \
    AC_THREADS=8 \
    AC_TMP_DIR=/dev/shm \
    AC_SOFT_GAIN=0 \
    AC_STREAM_CHUNK_SECONDS=30 \
    AC_STREAM_ENABLED=1 \
    AC_BUSY_TIMEOUT_MS=600000 \
    AC_INFER_TIMEOUT_SEC=600 \
    AC_QUEUE_TIMEOUT_SEC=300 \
    AC_ENGINE_READY_SEC=600 \
    AC_DECODE_TIMEOUT_SEC=900 \
    AC_ENGINE_RECYCLE_SEC=43200 \
    AC_MAX_UPLOAD_MB=512 \
    AC_MAX_AUDIO_SECONDS=3600

WORKDIR /opt/shield
EXPOSE 8118
# The first start loads a 4 GB F16 GGUF (and on CPU every inference is slow), so
# keep start-period well above the entrypoint's own readiness budget.
HEALTHCHECK --interval=30s --timeout=20s --start-period=900s --retries=3 \
    CMD curl -sf -m 10 "http://127.0.0.1:${PORT}/health" || exit 1
ENTRYPOINT ["/opt/shield/entrypoint.sh"]
