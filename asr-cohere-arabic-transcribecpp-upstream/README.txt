Shield ASR - Cohere Transcribe Arabic (transcribe.cpp)
======================================================

Arabic speech-to-text service packaged as a Shield ASR API container.
Engine: transcribe.cpp Python bindings (local GGUF model).
Model:  cohere-transcribe-arabic-07-2026-Q8_0.gguf (mounted, not baked into image).

One Docker image supports both GPU (CUDA 12) and CPU.

API contract
------------
Follows D:\_Install\_Api-shield-asr\SHIELD-ASR-API.md (Shield ASR API v1).

Endpoints:
  GET  /health
  POST /v1/audio/transcriptions   (multipart/form-data, field "file")
  GET  /docs                      (Swagger UI)
  GET  /openapi.json

The service binds 0.0.0.0 inside the container (Shield packaging convention).

Build
-----
  scripts\build.cmd

The build context uses local wheels from wheels\ (offline-friendly for the engine).
Python packages are installed from PyPI during build (needs internet unless you
use a local pip mirror/cache).

Run (GPU, CUDA 12)
-------------------
  scripts\run_container.cmd
  rem or: set PORT_N=8022 && set BIND=0.0.0.0 && scripts\run_container.cmd

Requirements: NVIDIA driver compatible with CUDA 12.6 (>= 560) and nvidia-container-toolkit.
The same image is used; --gpus all is passed by the script.

Run (CPU)
---------
  scripts\run_container_cpu.cmd

No GPU required. Uses the CPU-optimized native provider.

Offline transfer
----------------
  scripts\export_image.cmd          (creates docker\cohere-transcribe-arabic.tar)
  scripts\import_offline.cmd        (on target host)

Copy the model GGUF into models\ on the target host before run:
  models\cohere-transcribe-arabic-07-2026-Q8_0.gguf

Smoke test
----------
  powershell -ExecutionPolicy Bypass -File scripts\smoke_http.ps1 -BaseUrl http://127.0.0.1:8022 -Audio D:\path\to\arabic.wav

Manual curl example
-------------------
  curl -sS -X POST "http://127.0.0.1:8022/v1/audio/transcriptions" ^
    -F "file=@sample.wav" ^
    -F "language=ar" ^
    -F "word_timestamps=false" ^
    -F "vad_filter=true"

Configuration (env)
-------------------
  AC_MODEL_PATH        /models/cohere-transcribe-arabic-07-2026-Q8_0.gguf
  AC_MODEL_NAME        cohere-transcribe-arabic-07-2026
  AC_MODEL_ID          cohere-transcribe-arabic
  AC_DEFAULT_LANGUAGE  auto        (auto-detect; set "ar" to force Arabic hint)
  AC_BACKEND           auto|cuda|cpu
  AC_THREADS           0           (0 = library default)
  AC_MAX_UPLOAD_MB     512
  AC_MAX_AUDIO_SECONDS 3600
  AC_INFER_TIMEOUT_SEC 600
  AC_VAD_ONNX          /opt/shield/vad/vad.onnx
  AC_LONGFORM          gigaam_vad  (set to off to disable VAD segmentation)

Notes
-----
- The service is single-worker (one model instance, serialized inference).
- Long audio is segmented with GigaAM VAD (ONNX) before transcription.
- word_timestamps=true returns word-level timestamps when the model provides them.
- Streaming endpoint (/v1/audio/transcriptions/stream) returns 501 not_supported.
- Health: GET /health returns 200 when model is loaded, 503 with error details otherwise.
