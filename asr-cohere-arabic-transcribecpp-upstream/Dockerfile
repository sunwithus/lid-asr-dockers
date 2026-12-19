# Shield ASR for Cohere Transcribe Arabic on transcribe.cpp.
#
# One image works on both GPU (CUDA 12) and CPU:
#   - GPU:  docker run --gpus all ...  -e AC_BACKEND=cuda  (or auto)
#   - CPU:  docker run ...              -e AC_BACKEND=cpu
#
# The model GGUF is NOT baked in; mount it to /models (see scripts/).
#
# Native wheels (local, from wheels/):
#   - transcribe_cpp-0.6.0 (pure python bindings)
#   - transcribe_cpp_native-0.6.0 (CPU/Vulkan optimized provider)
#   - transcribe_cpp_native_cu12-0.6.0 (CUDA 12 + Vulkan + CPU provider)

FROM nvidia/cuda:12.6.3-cudnn-runtime-ubuntu24.04@sha256:8aef630a54bc5c5146ae5ce68e6af5caa3df0fb690bb91544175c91f307e4356

# Bring Python 3.12 from the official python image (matches Shield packaging guidance).
COPY --from=python:3.12-bookworm@sha256:d1f53c761efb83cc3c238a8ee02e85384c7482f2b282fcbc817e5a38e3d55cd7 /usr/local /usr/local

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1

RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      ffmpeg \
      ca-certificates \
      curl \
      libgomp1 \
 && rm -rf /var/lib/apt/lists/* \
 && ln -sf /usr/local/bin/python3 /usr/bin/python3 \
 && python3 -m pip install --upgrade pip

WORKDIR /opt/shield

# Python deps (small, pinned).
COPY requirements-docker.txt /opt/shield/requirements-docker.txt
RUN python3 -m pip install --no-cache-dir -r /opt/shield/requirements-docker.txt

# Install transcribe.cpp wheels (local/offline-friendly).
# Both providers are installed so the same image runs on GPU and CPU.
# The cu12 provider needs nvidia cuda runtime/cublas python wheels (present in wheels/).
COPY wheels/ /tmp/wheels/
RUN python3 -m pip install --no-cache-dir --no-deps \
      /tmp/wheels/nvidia_cuda_runtime_cu12-12.9.79-py3-none-manylinux2014_x86_64.manylinux_2_17_x86_64.whl \
      /tmp/wheels/nvidia_cublas_cu12-12.9.3.13-py3-none-manylinux_2_27_x86_64.whl \
 && python3 -m pip install --no-cache-dir --no-deps /tmp/wheels/transcribe_cpp-0.6.0-py3-none-any.whl \
 && python3 -m pip install --no-cache-dir --no-deps /tmp/wheels/transcribe_cpp_native-0.6.0-py3-none-manylinux_2_27_x86_64.manylinux_2_28_x86_64.whl \
 && python3 -m pip install --no-cache-dir --no-deps /tmp/wheels/transcribe_cpp_native_cu12-0.6.0-py3-none-manylinux_2_27_x86_64.manylinux_2_28_x86_64.whl \
 && rm -rf /tmp/wheels

# App + static assets + VAD model.
COPY app/ /opt/shield/app/
COPY static/ /opt/shield/static/
COPY vad/ /opt/shield/vad/

# Drop root: the base image ships the `ubuntu` user. App files stay root-owned
# and read-only; decode scratch files go to /tmp (writable by ubuntu).
USER ubuntu

# Defaults. Override per-deployment via env / run scripts.
ENV PORT=8000 \
    AC_MODEL_PATH=/models/cohere-transcribe-arabic-07-2026-Q8_0.gguf \
    AC_MODEL_NAME=cohere-transcribe-arabic-07-2026 \
    AC_MODEL_ID=cohere-transcribe-arabic \
    AC_ENGINE_NAME=transcribe.cpp \
    AC_DEFAULT_LANGUAGE=auto \
    AC_BACKEND=auto \
    AC_THREADS=0 \
    AC_MAX_UPLOAD_MB=512 \
    AC_MAX_AUDIO_SECONDS=3600 \
    AC_DECODE_TIMEOUT_SEC=300 \
    AC_INFER_TIMEOUT_SEC=600 \
    AC_VAD_ONNX=/opt/shield/vad/vad.onnx \
    AC_LONGFORM=gigaam_vad \
    AC_STRICT_LIMIT=25.0 \
    AC_MERGE_GAP=2.0 \
    AC_VAD_PAD=0.4 \
    AC_SPLIT_CONTEXT=0.0

EXPOSE 8000

# First model load can take a while on cold disk.
HEALTHCHECK --interval=30s --timeout=10s --start-period=600s --retries=3 \
    CMD curl -sf -m 5 "http://127.0.0.1:${PORT}/health" || exit 1

CMD ["sh", "-c", "exec python3 -m uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1 --timeout-keep-alive 30"]
