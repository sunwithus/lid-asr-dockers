"""Generate audiocpp_server config from environment (called by docker-entrypoint.sh).

Offline transcription uses FireRed VAD chunking inside qwen3_asr (max 90 s by
default). Streaming is a second model entry on the same F16 GGUF. Only one entry
stays resident (max_loaded_models=1): Qwen3-ASR-1.7B F16 does not fit twice in
8 GB. No forced aligner: word timestamps are not part of this image.

The config path comes from AC_SERVER_JSON (the image sets
/tmp/audiocpp_server.json so the container can run as non-root `ubuntu`);
without it, the file is written next to the engine binary (AC_ENGINE_DIR).
"""
import json
import os


def _threads() -> int:
    try:
        n = int(os.environ.get("AC_THREADS", "8"))
    except ValueError:
        n = 8
    return n if n > 0 else 8


def _int_env(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, str(default)))
    except ValueError:
        return default


model_id = os.environ.get("AC_MODEL_ID", "qwen3-asr")
family = os.environ.get("AC_FAMILY", "qwen3_asr")
model_path = os.environ.get("AC_MODEL_PATH", "/models/qwen3-asr-1.7b-f16.gguf")
vad_path = os.environ.get(
    "AC_VAD_PATH",
    "/opt/shield/vad/firered-vad-f32.gguf",
).strip()
try:
    chunk_seconds = float(os.environ.get("AC_CHUNK_SECONDS", "90"))
except ValueError:
    chunk_seconds = 90.0
chunk_mode = os.environ.get("AC_CHUNK_MODE", "vad").strip() or "vad"
stream_seconds = os.environ.get("AC_STREAM_CHUNK_SECONDS", "30").strip() or "30"
perf = os.environ.get("AC_PERF_MODE", "off").strip() or "off"

session_options = {
    "qwen3_asr.perf_mode": perf,
}
if vad_path:
    session_options["qwen3_asr.vad_model_path"] = vad_path

offline_request = {
    "audio_chunk_mode": chunk_mode,
    "audio_chunk_duration_sec": chunk_seconds,
    "return_timestamps": "false",
}
stream_request = {
    "audio_chunk_duration_sec": stream_seconds,
    "return_timestamps": "false",
}

models = [
    {
        "id": model_id,
        "family": family,
        "path": model_path,
        "task": "asr",
        "mode": "offline",
        "session_options": dict(session_options),
        "default_request_options": offline_request,
    }
]

stream_enabled = os.environ.get("AC_STREAM_ENABLED", "1").lower() not in (
    "0",
    "false",
    "no",
    "off",
)
if stream_enabled:
    stream_id = os.environ.get("AC_MODEL_STREAM_ID", f"{model_id}-stream")
    models.append(
        {
            "id": stream_id,
            "family": family,
            "path": model_path,
            "task": "asr",
            "mode": "streaming",
            "session_options": dict(session_options),
            "default_request_options": stream_request,
        }
    )

# Ceiling for callers waiting on a busy model. This does not cancel a call
# already running on the backend; the Shield watchdog kills the process for
# that (AC_INFER_TIMEOUT_SEC). A busy_timeout_ms of 0 disables the guard.
# Set it above the slowest legitimate inference for this model - offline 90 s
# chunks on CPU and on a 1.7B model are far slower than on GPU.
busy_ms = _int_env("AC_BUSY_TIMEOUT_MS", 600000)
for entry in models:
    entry["busy_timeout_ms"] = busy_ms

config = {
    "host": "127.0.0.1",
    "port": int(os.environ.get("AC_PORT", "8081")),
    "backend": os.environ.get("AC_BACKEND", "cuda"),
    "device": _int_env("AC_DEVICE", 0),
    "threads": _threads(),
    "lazy_load": False,
    "max_loaded_models": 1,
    "idle_unload_ms": 0,
    "busy_timeout_ms": busy_ms,
    "models": models,
}

engine_dir = os.environ.get("AC_ENGINE_DIR", "/app").strip() or "/app"
config_path = os.environ.get("AC_SERVER_JSON", "").strip() or os.path.join(
    engine_dir, "server.json"
)
with open(config_path, "w", encoding="utf-8") as f:
    json.dump(config, f, indent=2)
print(json.dumps(config, indent=2))
