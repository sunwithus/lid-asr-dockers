# Shield ASR - Whisper (faster-whisper / CTranslate2).
#
# One image works on both GPU (CUDA 12) and CPU:
#   GPU:  docker run --gpus all ... -e AC_BACKEND=cuda   (or auto)
#   CPU:  docker run ...            -e AC_BACKEND=cpu
#   auto: AC_BACKEND=auto - tries CUDA first, falls back to CPU.
#
# The CTranslate2 model is NOT baked into the image; mount it to /models:
#   -v D:\path\to\ct2-model:/models:ro -e ASR_MODEL=/models -e ASR_MODEL_PATH=/models
# Silero VAD ONNX (optional) is mounted to /vad and selected with VAD_MODEL.
#
# The base is the CUDA cuDNN runtime; it also runs on hosts without a GPU
# (CPU-only containers never initialize CUDA). CTranslate2 CPU/GPU needs no
# PyTorch, so torch is not installed.

FROM onerahmet/ffmpeg:n7.1@sha256:4a07025b6f6cc10f5700d0590037012816496af51838fd082bc22d9594bd7ff5 AS ffmpeg

FROM python:3.12-bookworm@sha256:d1f53c761efb83cc3c238a8ee02e85384c7482f2b282fcbc817e5a38e3d55cd7 AS python

FROM nvidia/cuda:12.6.3-cudnn-runtime-ubuntu24.04@sha256:8aef630a54bc5c5146ae5ce68e6af5caa3df0fb690bb91544175c91f307e4356

LABEL org.opencontainers.image.source="https://github.com/ahmetoner/whisper-asr-webservice" \
      org.opencontainers.image.title="Shield ASR - Whisper (faster-whisper / CTranslate2)"

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_DEFAULT_TIMEOUT=300 \
    PIP_RETRIES=15 \
    POETRY_HTTP_TIMEOUT=600 \
    POETRY_NO_INTERACTION=1 \
    PATH="/app/.venv/bin:${PATH}" \
    AC_BACKEND=auto \
    ASR_MODEL=/models \
    ASR_MODEL_PATH=/models \
    HF_HUB_OFFLINE=1 \
    PORT=9000

RUN apt-get -qq update \
    && apt-get -qq install --no-install-recommends \
    ca-certificates \
    libffi8 \
    libssl3t64 \
    zlib1g \
    libbz2-1.0 \
    libreadline8t64 \
    libsqlite3-0 \
    libncursesw6 \
    libuuid1 \
    libgomp1 \
    libexpat1 \
    && rm -rf /var/lib/apt/lists/*

COPY --from=python /usr/local /usr/local
RUN ln -sf /usr/local/bin/python3 /usr/local/bin/python \
    && python -m pip install --no-cache-dir poetry==2.1.3

WORKDIR /app

COPY pyproject.toml poetry.lock README.md ./
COPY app ./app

RUN poetry config virtualenvs.in-project true \
    && poetry install --without dev --no-interaction \
    && python -c "import fastapi_offline, faster_whisper, ctranslate2, ssl; print('deps ok')"

COPY --from=ffmpeg /usr/local/bin/ffmpeg /usr/local/bin/ffmpeg

# Model directory inside the container. Models are mounted at run time, never
# copied into the image (models/ is also excluded in .dockerignore).
VOLUME ["/models"]

EXPOSE 9000

HEALTHCHECK --interval=30s --timeout=10s --start-period=300s --retries=3 \
    CMD python -c "import os, urllib.request; urllib.request.urlopen('http://127.0.0.1:' + os.environ['PORT'] + '/health', timeout=5)"

ENTRYPOINT ["sh", "-c", "exec whisper-asr-webservice --host 0.0.0.0 --port ${PORT}"]
