FROM onerahmet/ffmpeg:n7.1@sha256:4a07025b6f6cc10f5700d0590037012816496af51838fd082bc22d9594bd7ff5 AS ffmpeg

FROM python:3.12-bookworm@sha256:d1f53c761efb83cc3c238a8ee02e85384c7482f2b282fcbc817e5a38e3d55cd7

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

COPY requirements-docker.txt ./
RUN pip install --upgrade pip \
    && pip install -r requirements-docker.txt

COPY --from=ffmpeg /usr/local/bin/ffmpeg /usr/local/bin/ffmpeg

COPY app/ ./app/
COPY scripts/docker-entrypoint.sh /docker-entrypoint.sh
RUN sed -i 's/\r$//' /docker-entrypoint.sh && chmod +x /docker-entrypoint.sh

ENV PORT=2712 \
    SHERPA_MODEL_PATH=/model \
    SHERPA_VAD_MODEL=/vad/silero_vad_v6.onnx \
    SHERPA_SAMPLE_RATE=16000 \
    SHERPA_PROVIDER=cpu \
    SHERPA_NUM_THREADS=4 \
    SHERPA_DECODING_METHOD=modified_beam_search \
    SHERPA_MAX_ACTIVE_PATHS=4 \
    SHERPA_MODEL_NAME=vosk-model-tajik-0.63 \
    MODEL_LANGUAGE=tg \
    MAX_PARALLEL=2

EXPOSE 2712

WORKDIR /app/app

HEALTHCHECK --interval=30s --timeout=120s --start-period=120s --retries=3 \
    CMD python -c "import os,urllib.request; urllib.request.urlopen('http://127.0.0.1:'+os.environ['PORT']+'/health', timeout=115)" || exit 1

ENTRYPOINT ["/docker-entrypoint.sh"]
CMD ["sh", "-c", "uvicorn main:app --host 0.0.0.0 --port ${PORT:-2712} --loop asyncio"]
