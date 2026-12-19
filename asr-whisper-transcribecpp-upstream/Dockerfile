# syntax=docker/dockerfile:1
# Shield ASR - Whisper large-v3-turbo on transcribe.cpp.
#
# One image works on both GPU (CUDA 12) and CPU:
#   GPU:  docker run --gpus all ... -e AC_BACKEND=cuda   (or auto)
#   CPU:  docker run ...            -e AC_BACKEND=cpu
#   auto: AC_BACKEND=auto - tries CUDA first, falls back to CPU.
#
# The GGUF model is NOT baked into the image; mount it to /models:ro:
#   -v D:\path\to\models:/models:ro -e ASR_MODEL_PATH=/models/whisper-large-v3-turbo-Q8_0-v0.6.0.gguf

FROM python:3.12-bookworm@sha256:d1f53c761efb83cc3c238a8ee02e85384c7482f2b282fcbc817e5a38e3d55cd7 AS python

FROM nvidia/cuda:12.6.3-cudnn-runtime-ubuntu24.04@sha256:8aef630a54bc5c5146ae5ce68e6af5caa3df0fb690bb91544175c91f307e4356

LABEL org.opencontainers.image.title="Shield ASR - Whisper large-v3-turbo on transcribe.cpp" \
      org.opencontainers.image.description="Multilingual GPU/CPU ASR with Silero VAD v6.2 and Shield ASR API v1.1" \
      org.opencontainers.image.source="https://github.com/handy-computer/transcribe.cpp"

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DEFAULT_TIMEOUT=300 \
    PIP_RETRIES=15 \
    PATH="/usr/local/bin:${PATH}" \
    LD_LIBRARY_PATH="/usr/local/lib/python3.12/site-packages/nvidia/nvrtc/lib:${LD_LIBRARY_PATH}" \
    AC_BACKEND=auto \
    TRANSCRIBE_NATIVE_PROVIDER=cu12 \
    ASR_MODEL_PATH=/models/whisper-large-v3-turbo-Q8_0-v0.6.0.gguf \
    ASR_MODEL_NAME=whisper-large-v3-turbo-Q8_0 \
    ASR_VAD_PATH=/opt/shield/vad/silero-vad-v6.2-F32.gguf \
    ASR_STATIC_DIR=/opt/shield/static \
    ASR_TMP_DIR=/tmp \
    NVIDIA_VISIBLE_DEVICES=all \
    NVIDIA_DRIVER_CAPABILITIES=compute,utility \
    PORT=8000

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        ffmpeg curl ca-certificates \
        libgomp1 libssl3t64 libffi8 zlib1g libbz2-1.0 \
        libreadline8t64 libsqlite3-0 libncursesw6 libuuid1 libexpat1 \
    && rm -rf /var/lib/apt/lists/* \
    && ln -sf /usr/local/bin/python3 /usr/local/bin/python

COPY --from=python /usr/local /usr/local

WORKDIR /opt/shield

COPY requirements.txt /opt/shield/requirements.txt
RUN python -m pip install --upgrade pip \
    && python -m pip install -r /opt/shield/requirements.txt

COPY wheels/ /tmp/wheels/
RUN python -m pip install --no-index --no-deps \
        /tmp/wheels/nvidia_cuda_runtime_cu12-12.9.79-py3-none-manylinux2014_x86_64.manylinux_2_17_x86_64.whl \
        /tmp/wheels/nvidia_cublas_cu12-12.9.3.13-py3-none-manylinux_2_27_x86_64.whl \
        /tmp/wheels/nvidia_cuda_nvrtc_cu12-12.9.86-py3-none-manylinux2010_x86_64.manylinux_2_12_x86_64.whl \
        /tmp/wheels/transcribe_cpp-0.6.0-py3-none-any.whl \
        /tmp/wheels/transcribe_cpp_native-0.6.0-py3-none-manylinux_2_27_x86_64.manylinux_2_28_x86_64.whl \
        /tmp/wheels/official/transcribe_cpp_native_cu12-0.6.0-py3-none-manylinux_2_27_x86_64.manylinux_2_28_x86_64.whl \
    && rm -rf /tmp/wheels \
    && python -c "import transcribe_cpp as t; print('transcribe.cpp', t.native_version(), t.native_commit(), t.native_provider(), [(d.name, d.kind) for d in t.backends()])"

COPY app/ /opt/shield/app/
COPY static/ /opt/shield/static/
COPY vad/ /opt/shield/vad/

RUN useradd --create-home --uid 10001 shield \
    && chown -R shield:shield /opt/shield
USER shield
WORKDIR /opt/shield

VOLUME ["/models"]

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=15s --start-period=300s --retries=3 \
    CMD curl -fsS --max-time 10 "http://127.0.0.1:${PORT}/health" || exit 1
ENTRYPOINT ["python", "-m", "app.main"]
