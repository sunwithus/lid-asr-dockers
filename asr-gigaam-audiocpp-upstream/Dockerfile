# Shield ASR for GigaAM v4 / GigaAM Multilingual-v2 on audio.cpp.
#
# Base is the official audio.cpp image (published daily and per release on
# ghcr.io). Pinned to the v0.9.8-mr3-acemusic release; bump BASE to move to a
# newer build, e.g.
#   set BASE=ghcr.io/0xshug0/audio.cpp:full-cuda12
# or a date tag: full-cuda12-20261215-43a0bee. The engine binaries live in
# /app (audiocpp_server, model_specs, shared libs), so nothing has to be built
# from source and no local seed image is needed.
#
# One image serves both models: the model is selected at run time by
# scripts\run_v4.cmd / scripts\run_multi_v2.cmd through AC_MODEL_* env.
#
# The digest pins the exact base build behind 0.9.8-mr3-acemusic-full-cuda12;
# drop the @sha256:... suffix (or set BASE=...) to follow the tag instead.
ARG BASE=ghcr.io/0xshug0/audio.cpp:0.9.8-mr3-acemusic-full-cuda12@sha256:bd7f2733b76b46803cb0e9e01122db2684762a125ae3844775099972c0c6b1bf
FROM ${BASE}

LABEL org.opencontainers.image.title="Shield ASR - GigaAM on audio.cpp" \
      org.opencontainers.image.description="OpenAI-compatible ASR API with GigaAM VAD long-form segmentation" \
      org.opencontainers.image.source="https://github.com/0xShug0/audio.cpp"

# Keep the Shield Python dependencies in one file (docker/build context root),
# so the list can be reviewed or updated without editing the RUN line.
COPY requirements.txt /opt/shield/requirements.txt

# The upstream image runs as `ubuntu` and holds the engine only. The Shield API
# is Python, so this layer adds a small venv; the base already ships ffmpeg,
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

# Model-agnostic defaults only. AC_MODEL_ID / AC_MODEL_NAME / AC_MODEL_PATH /
# AC_DEFAULT_LANGUAGE / AC_MODEL_STREAM_ID are supplied per container by the
# run scripts, so both models share this image.
ENV PORT=8114 \
    AC_PORT=8081 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    AC_ENGINE_DIR=/app \
    AC_SERVER_JSON=/tmp/audiocpp_server.json \
    AC_FAMILY=gigaam_asr \
    AC_MODEL_ID=asr \
    AC_MODEL_NAME=gigaam-rnnt-f16 \
    AC_MODEL_PATH=/models/model.gguf \
    AC_MODEL_STREAM_ID=asr-stream \
    AC_HEAD=e2e \
    AC_DEFAULT_LANGUAGE=auto \
    AC_BACKEND=cuda \
    AC_LONGFORM=gigaam_vad \
    AC_VAD_ONNX=/opt/shield/vad/vad.onnx \
    AC_THREADS=8 \
    AC_TMP_DIR=/dev/shm \
    AC_SOFT_GAIN=1 \
    AC_SPLIT_CONTEXT=0.0 \
    AC_FORCED_SPLIT=max \
    AC_VAD_NEG_THRESHOLD=0.30 \
    AC_INFER_TIMEOUT_SEC=90 \
    AC_ENGINE_RECYCLE_SEC=43200 \
    AC_STREAM_FUTURE_CONTEXT_MS=640 \
    AC_STREAM_VAD_PATH=/opt/shield/vad/silero_vad_16k.safetensors \
    AC_MAX_UPLOAD_MB=512 \
    AC_MAX_AUDIO_SECONDS=3600

WORKDIR /opt/shield
EXPOSE 8114
# The first start loads a 0.5-1.6 GB GGUF, so keep start-period well above the
# entrypoint's own readiness wait (see scripts\docker-entrypoint.sh).
HEALTHCHECK --interval=30s --timeout=20s --start-period=900s --retries=3 \
    CMD curl -sf -m 10 "http://127.0.0.1:${PORT}/health" || exit 1
ENTRYPOINT ["/opt/shield/entrypoint.sh"]
