# CUDA + Python (как langid-firered2). Альтернатива: nvidia/cuda:12.6.3-runtime-ubuntu24.04
FROM pytorch/pytorch:2.6.0-cuda12.4-cudnn9-runtime

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PORT=8020 \
    MAX_PARALLEL=1 \
    LID_ACCEPT_THRESHOLD=0.55 \
    NLLB_DEVICE=cuda \
    NLLB_COMPUTE_TYPE=float16 \
    GLOTLID_MODEL_LOCAL=/mnt/glotlid/model_v3.bin \
    NLLB_MODEL_LOCAL=/mnt/nllb \
    NLLB_MODEL_NAME=facebook/nllb-200-distilled-600M \
    HF_HUB_OFFLINE=1 \
    TRANSFORMERS_OFFLINE=1

WORKDIR /app

COPY requirements-docker.txt ./requirements-docker.txt
RUN pip install --no-cache-dir -r requirements-docker.txt

COPY app/ ./

EXPOSE 8020

HEALTHCHECK --interval=30s --timeout=30s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8020/health', timeout=15)" || exit 1

CMD ["python", "-m", "uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8020"]
