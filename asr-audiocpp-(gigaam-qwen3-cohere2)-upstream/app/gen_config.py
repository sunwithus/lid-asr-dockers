"""Generate audiocpp_server config from environment (called by docker-entrypoint.sh).

One merged image serves four model families, selected by AC_FAMILY:

  gigaam_asr   GigaAM v4 / GigaAM Multilingual v2:
               offline long-form segmentation uses Shield GigaAM VAD in Python;
               streaming is a second model entry (mode=streaming) on the same
               GGUF for low-latency chunk decode.
  qwen3_asr    Qwen3-ASR-1.7B F16:
               offline transcription uses FireRed VAD chunking inside
               qwen3_asr (max 90 s by default); streaming is a second model
               entry on the same F16 GGUF. Only one entry stays resident
               (max_loaded_models=1): Qwen3-ASR-1.7B F16 does not fit twice
               in 8 GB. No forced aligner: word timestamps are not part of
               this model.
  cohere_asr2  Cohere Transcribe 2.0 2B BF16:
               chunking inside cohere_asr2 (quiet-energy by default, VAD via
               cohere_asr2.vad_model_path, fixed windows; max 35 s); streaming
               is a second entry on the same GGUF. max_loaded_models=1 (BF16
               ~4.3 GB does not fit twice in 8 GB). Word timestamps use the
               checkpoint's boundary head (10 ms).

The server config is written next to the engine binary (AC_ENGINE_DIR, /app in
the official audio.cpp image) unless AC_SERVER_JSON points elsewhere (the image
sets /tmp/audiocpp_server.json so the container can run as non-root `ubuntu`).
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


def _float_env(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, str(default)))
    except ValueError:
        return default


def _stream_enabled() -> bool:
    return os.environ.get("AC_STREAM_ENABLED", "1").lower() not in (
        "0",
        "off",
        "false",
        "no",
    )


model_id = os.environ.get("AC_MODEL_ID", "asr")
family = os.environ.get("AC_FAMILY", "gigaam_asr").strip() or "gigaam_asr"
model_path = os.environ.get("AC_MODEL_PATH", "/models/model.gguf")
stream_enabled = _stream_enabled()

models = []

if family == "gigaam_asr":
    session_options = {}
    head = os.environ.get("AC_HEAD", "e2e").strip().lower()
    if head in ("e2e", "raw"):
        session_options["gigaam_asr.head"] = head
    weight = os.environ.get("AC_WEIGHT_TYPE", "").strip().lower()
    if weight and weight != "native":
        session_options["gigaam_asr.weight_type"] = weight

    models.append(
        {
            "id": model_id,
            "family": family,
            "path": model_path,
            "task": "asr",
            "mode": "offline",
            "session_options": dict(session_options),
        }
    )

    if stream_enabled:
        stream_id = os.environ.get("AC_MODEL_STREAM_ID", f"{model_id}-stream")
        stream_session = dict(session_options)
        stream_session["gigaam_asr.future_context_ms"] = _int_env(
            "AC_STREAM_FUTURE_CONTEXT_MS", 640
        )
        vad_path = os.environ.get(
            "AC_STREAM_VAD_PATH",
            "/opt/shield/vad/silero_vad_16k.safetensors",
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
    max_loaded_models = 0

elif family == "qwen3_asr":
    vad_path = os.environ.get(
        "AC_VAD_PATH",
        "/opt/shield/vad/firered-vad-f32.gguf",
    ).strip()
    chunk_seconds = _float_env("AC_CHUNK_SECONDS", 90.0)
    chunk_mode = os.environ.get("AC_CHUNK_MODE", "vad").strip() or "vad"
    stream_seconds = os.environ.get("AC_STREAM_CHUNK_SECONDS", "30").strip() or "30"
    perf = os.environ.get("AC_PERF_MODE", "off").strip() or "off"

    session_options = {"qwen3_asr.perf_mode": perf}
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

    models.append(
        {
            "id": model_id,
            "family": family,
            "path": model_path,
            "task": "asr",
            "mode": "offline",
            "session_options": dict(session_options),
            "default_request_options": offline_request,
        }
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
    max_loaded_models = 1

elif family == "cohere_asr2":
    vad_path = os.environ.get(
        "AC_VAD_PATH",
        "/opt/shield/vad/silero_vad_16k.safetensors",
    ).strip()
    chunk_seconds = min(35.0, max(0.04, _float_env("AC_CHUNK_SECONDS", 35.0)))
    chunk_mode = os.environ.get("AC_CHUNK_MODE", "quiet_energy").strip() or "quiet_energy"
    stream_seconds = min(35.0, max(0.04, _float_env("AC_STREAM_CHUNK_SECONDS", 15.0)))
    stream_mode = (
        os.environ.get("AC_STREAM_CHUNK_MODE", "quiet_energy").strip() or "quiet_energy"
    )
    transcript_mode = (
        os.environ.get("AC_TRANSCRIPT_MODE", "verbatim").strip().lower() or "verbatim"
    )
    if transcript_mode not in ("verbatim", "clean"):
        transcript_mode = "verbatim"
    max_tokens = min(4090, max(1, _int_env("AC_MAX_TOKENS", 512)))
    num_beams = max(1, _int_env("AC_NUM_BEAMS", 1))
    length_penalty = _float_env("AC_LENGTH_PENALTY", 1.0)

    session_options = {}
    if vad_path:
        session_options["cohere_asr2.vad_model_path"] = vad_path

    offline_request = {
        "audio_chunk_mode": chunk_mode,
        "audio_chunk_duration_sec": chunk_seconds,
        "return_timestamps": "false",
        "transcript_mode": transcript_mode,
        "max_tokens": max_tokens,
        "num_beams": num_beams,
        "length_penalty": length_penalty,
    }
    stream_request = {
        "audio_chunk_mode": stream_mode,
        "audio_chunk_duration_sec": stream_seconds,
        "return_timestamps": "false",
        "transcript_mode": transcript_mode,
        "max_tokens": max_tokens,
        "num_beams": num_beams,
        "length_penalty": length_penalty,
    }

    models.append(
        {
            "id": model_id,
            "family": family,
            "path": model_path,
            "task": "asr",
            "mode": "offline",
            "session_options": dict(session_options),
            "default_request_options": offline_request,
        }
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
    max_loaded_models = 1

else:
    raise SystemExit(
        f"unsupported AC_FAMILY={family!r}; expected gigaam_asr, qwen3_asr or cohere_asr2"
    )

# Ceiling for callers waiting on a busy model. This does not cancel a call
# already running on the backend; the Shield watchdog kills the process for
# that (AC_INFER_TIMEOUT_SEC). A busy_timeout_ms of 0 disables the guard.
# GigaAM defaults to the inference timeout; Qwen3 and Cohere keep their larger
# explicit default because multi-GB offline chunks are far slower than GigaAM.
default_busy_ms = (
    int(infer_timeout_sec() * 1000) if family == "gigaam_asr" else 600000
)
busy_ms = _int_env("AC_BUSY_TIMEOUT_MS", default_busy_ms)
for entry in models:
    entry["busy_timeout_ms"] = busy_ms

config = {
    "host": "127.0.0.1",
    "port": int(os.environ.get("AC_PORT", "8081")),
    "backend": os.environ.get("AC_BACKEND", "cuda"),
    "device": _int_env("AC_DEVICE", 0),
    "threads": _threads(),
    "lazy_load": False,
    "max_loaded_models": max_loaded_models,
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
