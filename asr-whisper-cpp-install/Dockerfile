# Shield ASR - Whisper large-v3-turbo on whisper.cpp (ggml-org/whisper.cpp).
# Unified CPU + GPU image: whisper-cli built with CUDA (GGML_CUDA=ON, sm_86).
# Runtime backend via AC_BACKEND: cuda | cpu | auto (auto probes /dev/nvidia*).
# CUDA runtime libs are baked in; libcuda.so.1 comes from the host driver
# (run with --gpus all). One model mount serves /models.
# Build needs network: git clone whisper.cpp (pinned tag) + base images + pip.
# The GGML model is NOT baked into the image; mount it to /models:ro:
#   -v D:\path\to\models:/models:ro -e ASR_MODEL_PATH=/models/ggml-large-v3-turbo-q8_0.bin

ARG CUDA_IMAGE=nvidia/cuda:12.6.3-devel-ubuntu22.04
ARG PY_IMAGE=python:3.12-bookworm@sha256:d1f53c761efb83cc3c238a8ee02e85384c7482f2b282fcbc817e5a38e3d55cd7

FROM ${CUDA_IMAGE} AS builder

ARG WHISPER_CPP_TAG=v1.9.6
# RTX 3070 Laptop (Ampere). Add arches here if deploying to other GPUs.
ARG CUDA_ARCH=86

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        git cmake build-essential ca-certificates \
    && rm -rf /var/lib/apt/lists/*

RUN git clone --depth 1 --branch ${WHISPER_CPP_TAG} https://github.com/ggml-org/whisper.cpp.git /src
WORKDIR /src
RUN git rev-parse HEAD > /src/COMMIT \
    && printf '%s (%s)' "${WHISPER_CPP_TAG}" "$(cat /src/COMMIT)" > /src/VERSION
RUN cmake -B build -DCMAKE_BUILD_TYPE=Release \
        -DGGML_CUDA=ON \
        -DCMAKE_CUDA_ARCHITECTURES=${CUDA_ARCH} \
        -DGGML_NATIVE=OFF \
        -DBUILD_SHARED_LIBS=OFF \
        -DWHISPER_BUILD_TESTS=OFF \
        -DWHISPER_BUILD_SERVER=OFF \
        -DWHISPER_BUILD_EXAMPLES=ON \
    && cmake --build build --config Release -j 4 --target whisper-cli

FROM ${PY_IMAGE}

LABEL org.opencontainers.image.title="Shield ASR - Whisper large-v3-turbo on whisper.cpp" \
      org.opencontainers.image.description="Unified CPU+CUDA ASR with Silero VAD v6 and Shield ASR API v1.1 (AC_BACKEND=cuda|cpu|auto)" \
      org.opencontainers.image.source="https://github.com/ggml-org/whisper.cpp"

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DEFAULT_TIMEOUT=300 \
    PIP_RETRIES=15 \
    PATH="/usr/local/bin:${PATH}" \
    AC_BACKEND=auto \
    ASR_MODEL_PATH=/models/ggml-large-v3-turbo-q8_0.bin \
    ASR_MODEL_NAME=large-v3-turbo-q8_0 \
    ASR_WHISPER_CLI=/opt/shield/whisper.cpp/whisper-cli \
    ASR_WHISPER_VERSION_FILE=/opt/shield/whisper.cpp/VERSION \
    ASR_VAD_ONNX_PATH=/opt/shield/vad/silero_vad_v6.onnx \
    ASR_STATIC_DIR=/opt/shield/static \
    ASR_TMP_DIR=/tmp \
    LD_LIBRARY_PATH=/usr/lib/x86_64-linux-gnu:/usr/local/nvidia/lib64:/usr/local/nvidia/lib:/opt/shield/cuda:/opt/shield/cuda-stubs \
    PORT=8000

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        ffmpeg curl ca-certificates libgomp1 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /opt/shield

COPY requirements.txt /opt/shield/requirements.txt
RUN python -m pip install --upgrade pip \
    && python -m pip install -r /opt/shield/requirements.txt

COPY --from=builder /src/build/bin/whisper-cli /opt/shield/whisper.cpp/whisper-cli
COPY --from=builder /src/VERSION /opt/shield/whisper.cpp/VERSION
# CUDA runtime libs (libcudart, libcublas, libcurand, ...). libcuda.so.1 (driver)
# is injected by the NVIDIA container runtime when started with --gpus all.
COPY --from=builder /usr/local/cuda/lib64/libcudart.so* /opt/shield/cuda/
COPY --from=builder /usr/local/cuda/lib64/libcublas* /opt/shield/cuda/
COPY --from=builder /usr/local/cuda/lib64/libcurand.so* /opt/shield/cuda/
COPY --from=builder /usr/local/cuda/lib64/libnccl.so* /opt/shield/cuda/
# NCCL in the CUDA devel image lives under the system lib dir (found by cmake).
COPY --from=builder /usr/lib/x86_64-linux-gnu/libnccl.so* /opt/shield/cuda/
# Stub libcuda.so.1 for CPU-only containers (started without --gpus): dlopen succeeds,
# driver calls fail and ggml falls back to the CPU backend. Kept LAST in LD_LIBRARY_PATH
# so the real driver lib (injected by nvidia-container-runtime) wins with --gpus all.
COPY --from=builder /usr/local/cuda/lib64/stubs/libcuda.so /opt/shield/cuda-stubs/libcuda.so.1
# libcuda.so.1 is the driver lib: injected by nvidia-container-runtime at run time.
RUN chmod 755 /opt/shield/whisper.cpp/whisper-cli \
    && ls /opt/shield/cuda \
    && { ldd /opt/shield/whisper.cpp/whisper-cli | grep "not found" | grep -v "libcuda.so.1" && exit 1 || exit 0; }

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

