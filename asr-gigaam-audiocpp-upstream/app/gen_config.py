"""Generate audiocpp_server config from environment (called by docker-entrypoint.sh).

Offline long-form segmentation uses Shield GigaAM VAD in Python. Streaming uses a
second model entry (mode=streaming) on the same GGUF for low-latency chunk decode.

The server config is written next to the engine binary (AC_ENGINE_DIR, /app in
the official audio.cpp image) unless AC_SERVER_JSON points elsewhere.
"""
import json
import os

try:
    from engine_guard import infer_timeout_sec
except ImportError:  # package import, not the entrypoint script path
    from app.engine_guard import infer_timeout_sec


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


model_id = os.environ.get("AC_MODEL_ID", "asr")
family = os.environ.get("AC_FAMILY", "gigaam_asr")
model_path = os.environ.get("AC_MODEL_PATH", "/models/model.gguf")

session_options = {}
if family == "gigaam_asr":
    head = os.environ.get("AC_HEAD", "e2e").strip().lower()
    if head in ("e2e", "raw"):
        session_options["gigaam_asr.head"] = head
    weight = os.environ.get("AC_WEIGHT_TYPE", "").strip().lower()
    if weight and weight != "native":
        session_options["gigaam_asr.weight_type"] = weight

models = [
    {
        "id": model_id,
        "family": family,
        "path": model_path,
        "task": "asr",
        "mode": "offline",
        "session_options": dict(session_options),
    }
]

stream_enabled = os.environ.get("AC_STREAM_ENABLED", "1").lower() not in (
    "0",
    "false",
    "no",
    "off",
)
if stream_enabled and family == "gigaam_asr":
    stream_id = os.environ.get("AC_MODEL_STREAM_ID", f"{model_id}-stream")
    stream_session = dict(session_options)
    stream_session["gigaam_asr.future_context_ms"] = _int_env("AC_STREAM_FUTURE_CONTEXT_MS", 640)
    vad_path = os.environ.get(
        "AC_STREAM_VAD_PATH",
        "/opt/audiocpp/assets/framework/models/silero_vad/silero_vad_16k.safetensors",
    ).strip()
    if vad_path and os.environ.get("AC_STREAM_VAD_ENABLE", "1").lower() not in (
        "0",
        "false",
        "no",
    ):
        stream_session["gigaam_asr.vad_model_path"] = vad_path
    models.append(
        {
            "id": stream_id,
            "family": family,
            "path": model_path,
            "task": "asr",
            "mode": "streaming",
            "session_options": stream_session,
        }
    )

# Ceiling for callers waiting on a busy model. This does not cancel a call
# already running on CUDA; the Shield watchdog kills the process for that.
# 0 would disable the guard, so a wedged lock would queue forever.
busy_ms = int(infer_timeout_sec() * 1000)
for entry in models:
    entry["busy_timeout_ms"] = busy_ms

config = {
    "host": "127.0.0.1",
    "port": int(os.environ.get("AC_PORT", "8081")),
    "backend": os.environ.get("AC_BACKEND", "cuda"),
    "device": int(os.environ.get("AC_DEVICE", "0")),
    "threads": _threads(),
    "lazy_load": False,
    # Both entries (offline + streaming) point at the same GGUF and stay
    # resident; 0 means "no residency limit" in audio.cpp.
    "max_loaded_models": 0,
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