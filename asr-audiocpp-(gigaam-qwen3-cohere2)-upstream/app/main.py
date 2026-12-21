"""Shield ASR adapter for GigaAM v4 / Multilingual v2, Qwen3-ASR-1.7B and Cohere Transcribe 2.0 on audio.cpp.

One API implementation serves all four models; the model family is selected by
AC_FAMILY at container start:

  gigaam_asr   VAD: official GigaAM VAD exported to ONNX, segmented in Python
               for long-form offline audio; optional Zapformer streaming entry.
  qwen3_asr    Chunking: FireRed VAD inside qwen3_asr (max 90 s by default);
               fixed-window streaming (no forced aligner, no word timestamps).
  cohere_asr2  Chunking: Cohere Transcribe 2.0 (2B / Nano) inside cohere_asr2
               (quiet-energy/VAD/fixed windows up to 35 s); chunked streaming;
               optional 10 ms boundary-head word timestamps.

External contract: _Api-shield-asr/SHIELD-ASR-API.md
Internal engine:   audiocpp_server /v1/audio/transcriptions/details
"""
from __future__ import annotations

import asyncio
import errno
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
import wave
from contextlib import asynccontextmanager
from typing import Any, List, Optional

import httpx
import numpy as np
from fastapi import FastAPI, File, Form, UploadFile
from fastapi.openapi.docs import get_swagger_ui_html
from fastapi.openapi.utils import get_openapi
from fastapi.responses import JSONResponse, RedirectResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from starlette.datastructures import Headers

from .engine_guard import _guard as engine
from .engine_guard import busy_timeout_ms, infer_timeout_sec
from .gigaam_vad import GigaAMVad, plan_segments, trim_boundary
from .longform import (
    MERGE_GAP_SEC,
    ONE_PASS_SEC,
    SPLIT_CONTEXT_SEC,
    STRICT_LIMIT_SEC,
    TRIM_PAD_SEC,
    VAD_PAD_SEC,
    Token,
    longform_enabled,
    read_pcm16,
    stitch_tokens,
    tokens_from_chunk,
    write_wav_slice,
)
from .shield_asr_schema import (
    API_VERSION,
    TRANSCRIPTIONS_PATH,
    TRANSCRIPTIONS_STREAM_PATH,
    AsrErrorResponse,
    AsrHealthResponse,
    AsrLanguageInfo,
    AsrMeta,
    AsrSegment,
    AsrTranscriptionResponse,
    AsrWord,
)
from .shield_errors import register_shield_exception_handlers


def _env_int(name: str, default: int) -> int:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError:
        print(f"[shield] invalid {name}={raw!r}; using {default}", flush=True)
        return default


def _env_float(name: str, default: float) -> float:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        return float(raw)
    except ValueError:
        print(f"[shield] invalid {name}={raw!r}; using {default}", flush=True)
        return default


AC_FAMILY = os.environ.get("AC_FAMILY", "gigaam_asr").strip() or "gigaam_asr"
IS_GIGAAM = AC_FAMILY == "gigaam_asr"
IS_QWEN3 = AC_FAMILY == "qwen3_asr"
IS_COHERE = AC_FAMILY == "cohere_asr2"
if not (IS_GIGAAM or IS_QWEN3 or IS_COHERE):
    raise RuntimeError(
        f"unsupported AC_FAMILY={AC_FAMILY!r}; expected gigaam_asr, qwen3_asr or cohere_asr2"
    )

PORT = _env_int("PORT", 8114)
AC_PORT = _env_int("AC_PORT", 8081)
if IS_COHERE:
    _DEFAULT_MODEL_ID = "cohere-asr2"
    _DEFAULT_MODEL_NAME = "Cohere-Transcribe-2.0-2B"
elif IS_QWEN3:
    _DEFAULT_MODEL_ID = "qwen3-asr"
    _DEFAULT_MODEL_NAME = "Qwen3-ASR-1.7B"
else:
    _DEFAULT_MODEL_ID = "asr"
    _DEFAULT_MODEL_NAME = _DEFAULT_MODEL_ID
AC_MODEL_ID = os.environ.get("AC_MODEL_ID", _DEFAULT_MODEL_ID)
AC_MODEL_NAME = os.environ.get("AC_MODEL_NAME", _DEFAULT_MODEL_NAME)
AC_BACKEND = os.environ.get("AC_BACKEND", "cuda")
AC_DEFAULT_LANGUAGE = os.environ.get("AC_DEFAULT_LANGUAGE", "auto")
AC_MAX_PARALLEL = max(1, _env_int("AC_MAX_PARALLEL", 1))
AC_MAX_AUDIO_SECONDS = max(0.0, _env_float("AC_MAX_AUDIO_SECONDS", 0.0))
AC_MAX_UPLOAD_MB = max(0.0, _env_float("AC_MAX_UPLOAD_MB", 512.0))
AC_BUSY_TIMEOUT_MS = busy_timeout_ms()
AC_INFER_TIMEOUT_SEC = infer_timeout_sec()
# How long a queued request may wait for the single inference slot
# (AC_MAX_PARALLEL=1) before answering 503 queue_timeout. The engine's own
# busy_timeout_ms only applies inside audiocpp_server, so without this a slow or
# wedged predecessor keeps later callers waiting beyond any client timeout.
AC_QUEUE_TIMEOUT_SEC = max(
    0.0,
    _env_float("AC_QUEUE_TIMEOUT_SEC", 120.0 if IS_GIGAAM else 300.0),
)
AC_DECODE_TIMEOUT_SEC = max(1.0, _env_float("AC_DECODE_TIMEOUT_SEC", 300.0))
AC_ENGINE_READY_SEC = max(0.0, _env_float("AC_ENGINE_READY_SEC", 180.0))
AC_THREADS = _env_int("AC_THREADS", 8)
AC_SOFT_GAIN = os.environ.get(
    "AC_SOFT_GAIN", "1" if IS_GIGAAM else "0"
).lower() not in ("0", "off", "false", "no")
AC_MODEL_STREAM_ID = os.environ.get("AC_MODEL_STREAM_ID", f"{AC_MODEL_ID}-stream")
AC_STREAM_ENABLED = os.environ.get("AC_STREAM_ENABLED", "1").lower() not in (
    "0",
    "off",
    "false",
    "no",
)
# Qwen3 / Cohere (chunking inside the engine) settings.
AC_CHUNK_MODE = (
    os.environ.get("AC_CHUNK_MODE", "quiet_energy" if IS_COHERE else "vad").strip()
    or ("quiet_energy" if IS_COHERE else "vad")
)
AC_CHUNK_MODE_NO_VAD = os.environ.get("AC_CHUNK_MODE_NO_VAD", "fixed").strip() or "fixed"
AC_CHUNK_SECONDS = _env_float("AC_CHUNK_SECONDS", 35.0 if IS_COHERE else 90.0)
AC_STREAM_CHUNK_SECONDS = (
    os.environ.get("AC_STREAM_CHUNK_SECONDS", "15" if IS_COHERE else "30").strip()
    or ("15" if IS_COHERE else "30")
)
AC_STREAM_CHUNK_SECONDS_F = _env_float(
    "AC_STREAM_CHUNK_SECONDS", 15.0 if IS_COHERE else 30.0
)
if IS_COHERE:
    # The cohere_asr2 contract caps every chunk (offline and streaming) at 35 s.
    AC_CHUNK_SECONDS = min(35.0, max(0.04, AC_CHUNK_SECONDS))
    AC_STREAM_CHUNK_SECONDS_F = min(35.0, max(0.04, AC_STREAM_CHUNK_SECONDS_F))
AC_STREAM_CHUNK_MODE = (
    os.environ.get("AC_STREAM_CHUNK_MODE", "quiet_energy").strip() or "quiet_energy"
)
# Cohere Transcribe 2.0 request options (AC_FAMILY=cohere_asr2).
AC_TRANSCRIPT_MODE = (
    os.environ.get("AC_TRANSCRIPT_MODE", "verbatim").strip().lower() or "verbatim"
)
if AC_TRANSCRIPT_MODE not in ("verbatim", "clean"):
    print(
        f"[shield] invalid AC_TRANSCRIPT_MODE={AC_TRANSCRIPT_MODE!r}; using 'verbatim'",
        flush=True,
    )
    AC_TRANSCRIPT_MODE = "verbatim"
AC_MAX_TOKENS = max(1, min(4090, _env_int("AC_MAX_TOKENS", 512)))
AC_NUM_BEAMS = max(1, _env_int("AC_NUM_BEAMS", 1))
AC_LENGTH_PENALTY = _env_float("AC_LENGTH_PENALTY", 1.0)
# GigaAM settings: Python long-form VAD and Zapformer streaming.
AC_VAD_ONNX = os.environ.get("AC_VAD_ONNX", "/opt/shield/vad/vad.onnx")
AC_STREAM_FUTURE_CONTEXT_MS = _env_int("AC_STREAM_FUTURE_CONTEXT_MS", 640)
AC_STREAM_DEFAULT_ENDPOINT_SILENCE_MS = _env_int("AC_STREAM_ENDPOINT_SILENCE_MS", 0)
# GigaAM historically defaulted vad_filter to false (its long-form VAD is
# controlled by AC_LONGFORM); Qwen3 uses FireRed VAD unless told otherwise.
# Cohere keeps vad_filter=false -> AC_CHUNK_MODE (quiet_energy by default) and
# uses Cohere VAD when vad_filter=true.
VAD_FILTER_DEFAULT = IS_QWEN3

INTERNAL_BASE = f"http://127.0.0.1:{AC_PORT}"

QWEN3_LANGUAGE_NAMES = {
    "zh": "Chinese",
    "yue": "Cantonese",
    "en": "English",
    "ko": "Korean",
    "ja": "Japanese",
    "ru": "Russian",
    "th": "Thai",
    "vi": "Vietnamese",
    "id": "Indonesian",
    "hi": "Hindi",
    "tr": "Turkish",
    "ar": "Arabic",
    "de": "German",
    "fr": "French",
    "es": "Spanish",
    "pt": "Portuguese",
    "it": "Italian",
    "ms": "Malay",
    "nl": "Dutch",
    "sv": "Swedish",
    "da": "Danish",
    "fi": "Finnish",
    "pl": "Polish",
    "cs": "Czech",
    "fil": "Filipino",
    "tl": "Filipino",
    "fa": "Persian",
    "el": "Greek",
    "ro": "Romanian",
    "hu": "Hungarian",
    "mk": "Macedonian",
}
QWEN3_LANGUAGE_CODES = {name.lower(): code for code, name in QWEN3_LANGUAGE_NAMES.items()}

# cohere_asr2 supports exactly these 14 language codes (spec capabilities.languages).
COHERE_LANGUAGES = (
    "en", "fr", "de", "es", "it", "pt", "nl", "pl", "el", "ar", "ja", "zh", "vi", "ko",
)


def _check_cohere_language(language: str) -> Optional[JSONResponse]:
    code = (language or "").strip().lower()
    if code in ("", "auto"):
        code = (AC_DEFAULT_LANGUAGE or "").strip().lower()
    if code in ("", "auto") or code in COHERE_LANGUAGES:
        return None
    return _error(
        400,
        "bad_request",
        f"unsupported Cohere Transcribe 2.0 language {language!r}; "
        f"supported: auto, {', '.join(COHERE_LANGUAGES)}",
    )

_semaphore = asyncio.Semaphore(AC_MAX_PARALLEL)
_client: Optional[httpx.AsyncClient] = None
_vad: Optional[GigaAMVad] = None
# A GGUF may embed a contract without the `language` request option. If the
# engine falls back to it, drop the option and retry instead of failing every
# transcription with "unknown GigaAM ASR request option: language".
_engine_language_supported = True


def _engine_timeout() -> httpx.Timeout:
    # read is idle time between bytes, so a live SSE stream is not cut off for
    # being long - only for going silent. pool must stay short: a dead keepalive
    # must not sit in the queue for the whole inference budget.
    return httpx.Timeout(
        connect=10.0,
        read=AC_INFER_TIMEOUT_SEC,
        write=60.0,
        pool=10.0,
    )


def _new_client() -> httpx.AsyncClient:
    return httpx.AsyncClient(
        timeout=_engine_timeout(),
        limits=httpx.Limits(
            max_connections=8,
            max_keepalive_connections=2,
            keepalive_expiry=15.0,
        ),
    )


async def _reset_client() -> None:
    """Drop keepalives to the process we just killed so the next call cannot
    reuse a dead socket and time out against the replacement server."""
    global _client
    old = _client
    _client = _new_client()
    if old is not None:
        try:
            await old.aclose()
        except Exception:
            pass


async def _trip(reason: str) -> None:
    if await engine.trip(reason):
        await _reset_client()


async def _acquire_slot() -> bool:
    """Wait for the inference slot, bounded by AC_QUEUE_TIMEOUT_SEC."""
    try:
        await asyncio.wait_for(_semaphore.acquire(), timeout=AC_QUEUE_TIMEOUT_SEC)
    except asyncio.TimeoutError:
        return False
    return True


def _release_slot() -> None:
    _semaphore.release()


def _sweep_scratch(max_age_sec: float) -> None:
    root = os.environ.get("AC_TMP_DIR", "/dev/shm")
    if not root or not os.path.isdir(root):
        return
    now = time.time()
    for name in os.listdir(root):
        if not name.startswith("shield_ac_"):
            continue
        path = os.path.join(root, name)
        try:
            if max_age_sec <= 0 or now - os.path.getmtime(path) > max_age_sec:
                shutil.rmtree(path, ignore_errors=True)
        except OSError:
            pass


async def _watch_engine() -> None:
    tick = 0
    while True:
        await asyncio.sleep(2)
        tick += 1
        if engine.fatal:
            continue
        try:
            reason = engine.poll_reason(busy=_semaphore.locked())
            if reason:
                await _trip(reason)
            if tick % 1800 == 0:
                _sweep_scratch(max_age_sec=6 * 3600)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            print(f"[shield] engine watchdog: {exc}", flush=True)


async def _wait_engine_ready() -> bool:
    if not engine.need_ready:
        return True
    assert _client is not None
    deadline = time.monotonic() + AC_ENGINE_READY_SEC
    while time.monotonic() < deadline:
        try:
            r = await _client.get(f"{INTERNAL_BASE}/health", timeout=2.0)
            if r.status_code == 200 and r.json().get("status") == "ok":
                engine.need_ready = False
                return True
        except Exception:
            pass
        await asyncio.sleep(0.5)
    return False


@asynccontextmanager
async def lifespan(app: FastAPI):
    global _client, _vad
    _sweep_scratch(max_age_sec=0)
    _client = _new_client()
    if IS_GIGAAM:
        _vad = await asyncio.to_thread(
            GigaAMVad, AC_VAD_ONNX, max(1, min(AC_THREADS, 4))
        )
    print(
        f"[shield] family {AC_FAMILY}, model {AC_MODEL_NAME}, "
        f"infer timeout {AC_INFER_TIMEOUT_SEC:.0f}s, "
        f"busy ceiling {AC_BUSY_TIMEOUT_MS}ms, "
        f"queue timeout {AC_QUEUE_TIMEOUT_SEC:.0f}s, "
        f"idle recycle {engine.recycle_after:.0f}s",
        flush=True,
    )
    watcher = asyncio.create_task(_watch_engine())
    try:
        yield
    finally:
        watcher.cancel()
        try:
            await watcher
        except asyncio.CancelledError:
            pass
        await _client.aclose()


app = FastAPI(
    title=f"Shield ASR — audio.cpp {AC_MODEL_NAME}",
    version=API_VERSION,
    lifespan=lifespan,
    docs_url=None,
    redoc_url=None,
)
app.mount("/static", StaticFiles(directory="/opt/shield/static"), name="static")
register_shield_exception_handlers(app)


class _BodySizeLimit:
    """Early 413 for oversized uploads before Starlette spools the whole body.

    Without this the multipart body is parsed before the handler runs, so a
    gigantic POST fills the container writable layer before _save_upload can
    enforce AC_MAX_UPLOAD_MB. Multipart framing gets a 1 MiB allowance.
    """

    def __init__(self, app, limit_bytes: int) -> None:
        self.app = app
        self.limit_bytes = limit_bytes

    async def __call__(self, scope, receive, send):
        if (
            self.limit_bytes > 0
            and scope.get("type") == "http"
            and scope.get("method") in ("POST", "PUT", "PATCH")
        ):
            raw = Headers(scope=scope).get("content-length")
            if raw and raw.isdigit() and int(raw) > self.limit_bytes + (1 << 20):
                mb = self.limit_bytes / (1024 * 1024)
                response = JSONResponse(
                    status_code=413,
                    content={
                        "error": {
                            "code": "payload_too_large",
                            "message": f"upload exceeds {mb:.0f} MB",
                        }
                    },
                )
                await response(scope, receive, send)
                return
        await self.app(scope, receive, send)


if AC_MAX_UPLOAD_MB > 0:
    app.add_middleware(_BodySizeLimit, limit_bytes=int(AC_MAX_UPLOAD_MB * 1024 * 1024))


def _custom_openapi():
    """Expose UploadFile as a real file input in the bundled Swagger UI.

    New FastAPI/Pydantic versions emit ``contentMediaType`` instead of
    ``format: binary`` for optional UploadFile fields; the offline Swagger UI
    bundle renders those as plain text inputs. Normalize the body schema so
    the user gets a file picker and the generated curl uses ``file=@...``.
    """
    if app.openapi_schema:
        return app.openapi_schema
    schema = get_openapi(
        title=app.title,
        version=app.version,
        description=app.description or "",
        routes=app.routes,
        tags=app.openapi_tags,
    )
    for name, model in schema.get("components", {}).get("schemas", {}).items():
        if not name.startswith("Body_"):
            continue
        props = model.get("properties", {})
        if "file" not in props:
            continue
        props["file"] = {
            "title": "Аудиофайл",
            "description": "Аудиофайл (WAV, MP3, OGG и др.).",
            "type": "string",
            "format": "binary",
        }
        # Keep the alias accepted by the endpoint, but do not show two identical pickers.
        props.pop("audio_file", None)
        required = model.setdefault("required", [])
        if "file" not in required:
            required.append("file")
    # Validation errors are returned as Shield JSON 400 by shield_errors.py,
    # not FastAPI's default 422 HTTPValidationError.
    for path_item in schema.get("paths", {}).values():
        for operation in path_item.values():
            if isinstance(operation, dict):
                operation.get("responses", {}).pop("422", None)
    app.openapi_schema = schema
    return schema


app.openapi = _custom_openapi


def _error(status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse(status_code=status, content={"error": {"code": code, "message": message}})


def _sse_error(code: str, message: str) -> str:
    return (
        "event: error\ndata: "
        + json.dumps(
            {"type": "error", "error": {"code": code, "message": message}},
            ensure_ascii=False,
        )
        + "\n\n"
    )


@app.get("/", include_in_schema=False)
async def root():
    return RedirectResponse("/docs")


@app.get("/docs", include_in_schema=False)
async def docs():
    return get_swagger_ui_html(
        openapi_url=app.openapi_url,
        title=f"{app.title} — Swagger UI",
        swagger_js_url="/static/swagger-ui-bundle.js",
        swagger_css_url="/static/swagger-ui.css",
        swagger_favicon_url="/static/favicon.svg",
    )


@app.get("/health", response_model=AsrHealthResponse)
async def health():
    # Docker's healthcheck uses curl -f. Return 503 only when this process
    # itself is wedged (VAD thread, or the engine cannot be signalled). A
    # stalled backend call is cleared by killing audiocpp_server; /health stays
    # 200 so Docker does not recreate the container on top of that restart.
    if engine.fatal:
        body = AsrHealthResponse(status="error", engine="audio.cpp", model=AC_MODEL_NAME)
        return JSONResponse(status_code=503, content=body.model_dump())
    ok = False
    try:
        r = await _client.get(f"{INTERNAL_BASE}/health", timeout=3.0)
        ok = r.status_code == 200 and r.json().get("status") == "ok"
    except Exception:
        pass
    return AsrHealthResponse(
        status="ok" if ok else "degraded", engine="audio.cpp", model=AC_MODEL_NAME
    )


def _scratch_dir() -> str:
    root = os.environ.get("AC_TMP_DIR", "/dev/shm")
    if root and os.path.isdir(root) and os.access(root, os.W_OK):
        try:
            return tempfile.mkdtemp(prefix="shield_ac_", dir=root)
        except OSError:
            # /dev/shm can be full or read-only; /tmp is a slower fallback
            # rather than failing every request with a generic 500.
            pass
    return tempfile.mkdtemp(prefix="shield_ac_")


def _wav_duration(path: str) -> float:
    with wave.open(path, "rb") as w:
        return w.getnframes() / float(w.getframerate())


def _run_ffmpeg(cmd: list[str]) -> tuple[subprocess.CompletedProcess, bool]:
    """Run ffmpeg; retry with the plain resampler when soxr is unavailable.

    Some ffmpeg builds lack libsoxr: the soxr resampler filter then fails and
    the plain one takes over. Returns (result, soxr_used) so meta.extra.decode
    can report what actually ran (the current base image ships libsoxr, so
    "soxr28" is the normal path). A broken input fails again and the caller
    reports decode_failed.
    """
    try:
        return (
            subprocess.run(
                cmd, check=True, capture_output=True, timeout=AC_DECODE_TIMEOUT_SEC
            ),
            True,
        )
    except subprocess.CalledProcessError:
        cmd[cmd.index("-af") + 1] = "aresample=async=1:first_pts=0"
        return (
            subprocess.run(
                cmd, check=True, capture_output=True, timeout=AC_DECODE_TIMEOUT_SEC
            ),
            False,
        )


def _decode_wav(src: str, dst: str) -> str:
    """Decode to mono 16 kHz PCM16 with soxr precision=28 and conservative gain.

    With AC_SOFT_GAIN=0 (default for Qwen3) ffmpeg writes the PCM16 WAV
    directly, so a long file never sits in Python memory as raw float32 +
    copies. GigaAM keeps AC_SOFT_GAIN=1 (float32 path with conservative gain).
    -t caps the output at the duration limit + 1 s, which turns a
    decompression bomb into a bounded decode that is then rejected by the
    AC_MAX_AUDIO_SECONDS check.

    Returns the resampler that actually ran ("soxr28" or "aresample") for
    meta.extra.decode; the base image ships libsoxr, so soxr28 is the normal
    path and aresample only appears if a future base drops it.
    """
    limit_args = (
        ["-t", f"{AC_MAX_AUDIO_SECONDS + 1.0:.3f}"] if AC_MAX_AUDIO_SECONDS > 0 else []
    )
    resampler = "aresample=resampler=soxr:precision=28:async=1:first_pts=0"
    if not AC_SOFT_GAIN:
        cmd = [
            "ffmpeg", "-nostdin", "-y", "-v", "error", "-i", src, "-vn",
            "-af", resampler,
            "-ar", "16000", "-ac", "1",
            *limit_args,
            "-c:a", "pcm_s16le", "-f", "wav", dst,
        ]
        _, soxr = _run_ffmpeg(cmd)
        return "soxr28" if soxr else "aresample"

    cmd = [
        "ffmpeg", "-nostdin", "-y", "-v", "error", "-i", src, "-vn",
        "-af", resampler,
        "-ar", "16000", "-ac", "1",
        *limit_args,
        "-f", "f32le", "-acodec", "pcm_f32le", "-",
    ]
    result, soxr = _run_ffmpeg(cmd)
    raw = result.stdout

    pcm = np.frombuffer(raw, dtype="<f4").astype(np.float32, copy=True)
    if pcm.size:
        peak = float(np.max(np.abs(pcm)))
        gain = 1.0
        if peak > 0.0:
            if peak < 0.08:
                gain = min(4.0, 0.35 / peak)
            elif peak > 0.995:
                gain = 0.89 / peak
        if gain != 1.0:
            pcm = np.clip(pcm * gain, -1.0, 1.0)
    pcm16 = np.clip(pcm * 32767.0, -32768, 32767).astype("<i2")
    with wave.open(dst, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(pcm16.tobytes())
    return "soxr28" if soxr else "aresample"


class _UploadTooLarge(Exception):
    pass


async def _save_upload(upload: UploadFile, path: str) -> None:
    """Stream an upload to disk, refusing bodies over AC_MAX_UPLOAD_MB.

    The body lands in AC_TMP_DIR (/dev/shm by default) before the duration
    check runs, so without a cap one large POST fills the shared memory and
    the engine has nowhere left to write.
    """
    limit = int(AC_MAX_UPLOAD_MB * 1024 * 1024)
    written = 0
    with open(path, "wb") as f:
        while chunk := await upload.read(1 << 20):
            written += len(chunk)
            if limit > 0 and written > limit:
                raise _UploadTooLarge(f"upload exceeds {AC_MAX_UPLOAD_MB:.0f} MB")
            f.write(chunk)


async def _prepare_upload(upload: UploadFile, tmpdir: str) -> tuple[str, float, str]:
    ext = os.path.splitext(upload.filename or "")[1].lower()
    if not re.fullmatch(r"\.[a-z0-9]{1,8}", ext):
        ext = ".bin"
    raw_path = os.path.join(tmpdir, "input" + ext)
    await _save_upload(upload, raw_path)
    wav_path = os.path.join(tmpdir, "audio_16k.wav")
    decode = await asyncio.to_thread(_decode_wav, raw_path, wav_path)
    try:
        os.remove(raw_path)
    except OSError:
        pass
    duration = _wav_duration(wav_path)
    return wav_path, duration, decode


def _resolve_chunk_mode(vad_filter: bool) -> str:
    """vad_filter=true -> engine VAD (FireRed for Qwen3, Silero for Cohere).

    false -> never keep an implicit VAD mode: use AC_CHUNK_MODE unless it is
    empty/"vad", then AC_CHUNK_MODE_NO_VAD (fixed windows).
    """
    if vad_filter:
        return "vad"
    mode = AC_CHUNK_MODE.strip().lower()
    if mode in ("", "vad"):
        return AC_CHUNK_MODE_NO_VAD.strip().lower() or "fixed"
    return mode


def _engine_language(request_lang: str) -> str:
    if IS_QWEN3:
        code = (request_lang or "").strip()
        if code.lower() in ("", "auto"):
            code = (AC_DEFAULT_LANGUAGE or "").strip()
        if code.lower() in ("", "auto"):
            return "Auto"
        mapped = QWEN3_LANGUAGE_NAMES.get(code.lower())
        if mapped:
            return mapped
        return code
    code = (request_lang or "").strip().lower()
    if code in ("", "auto"):
        code = (AC_DEFAULT_LANGUAGE or "").strip().lower()
    return code or "auto"


def _map_language(request_lang: str, engine_lang: Optional[str]) -> AsrLanguageInfo:
    requested = (request_lang or "").strip()
    if requested and requested.lower() not in ("auto", ""):
        return AsrLanguageInfo(code=requested, source="requested")
    if engine_lang:
        if IS_QWEN3:
            code = QWEN3_LANGUAGE_CODES.get(engine_lang.strip().lower(), engine_lang)
        else:
            code = engine_lang
        return AsrLanguageInfo(code=code, source="detected")
    if AC_DEFAULT_LANGUAGE and AC_DEFAULT_LANGUAGE != "auto":
        return AsrLanguageInfo(code=AC_DEFAULT_LANGUAGE, source="model")
    return AsrLanguageInfo(code="unknown", source="unknown")


def _is_server_busy(response: httpx.Response) -> bool:
    try:
        body = json.dumps(response.json(), ensure_ascii=False)
    except Exception:
        body = response.text
    return "server_busy" in body


async def _engine_post(path: str, payload: dict[str, Any]):
    assert _client is not None
    if not await _wait_engine_ready():
        return _error(503, "engine_unavailable", "audio.cpp is restarting")
    engine.begin()
    try:
        try:
            r = await _client.post(
                f"{INTERNAL_BASE}{path}",
                json=payload,
                timeout=_engine_timeout(),
            )
        except httpx.PoolTimeout:
            return _error(503, "engine_unavailable", "audio.cpp connection pool timeout")
        except httpx.ConnectTimeout as e:
            engine.need_ready = True
            return _error(503, "engine_unavailable", str(e))
        except httpx.TimeoutException:
            await _trip("inference timeout")
            return _error(504, "timeout", "audio.cpp inference timed out; engine restarted")
        except (httpx.ReadError, httpx.RemoteProtocolError, httpx.WriteError, httpx.CloseError) as e:
            await _trip(f"inference connection dropped: {e}")
            return _error(503, "engine_unavailable", "audio.cpp connection lost; engine restarted")
        except httpx.ConnectError as e:
            engine.need_ready = True
            return _error(503, "engine_unavailable", str(e))
        except httpx.HTTPError as e:
            return _error(502, "engine_unavailable", str(e))
    finally:
        engine.end()
    if r.status_code == 503 and AC_MAX_PARALLEL <= 1 and _is_server_busy(r):
        # The only client is us. A busy model means a previous call never
        # released the lock (client disconnect does not cancel backend work).
        await _trip("orphaned inference holds the model lock")
        return _error(503, "engine_busy", "audio.cpp model lock was stuck; engine restarted")
    if r.status_code != 200:
        try:
            detail = r.json()
        except Exception:
            detail = r.text
        return _error(
            r.status_code if 400 <= r.status_code < 600 else 502,
            "engine_error",
            json.dumps(detail, ensure_ascii=False),
        )
    return r.json()


def _is_unknown_language_option(detail: Any) -> bool:
    if isinstance(detail, JSONResponse):
        try:
            detail = detail.body.decode("utf-8", errors="replace")
        except Exception:
            return False
    text = str(detail).lower()
    return "request option: language" in text and "unknown" in text


def _chunk_payload(wav_path: str, language: str, send_language: bool) -> dict[str, Any]:
    options: dict[str, Any] = {
        "return_timestamps": True,
        "audio_chunk_mode": "none",
    }
    if send_language:
        options["language"] = _engine_language(language)
    return {
        "model": AC_MODEL_ID,
        "audio": wav_path,
        "options": options,
        "busy_timeout_ms": AC_BUSY_TIMEOUT_MS,
    }


async def _transcribe_chunk(wav_path: str, language: str = "auto") -> dict[str, Any]:
    global _engine_language_supported
    send_language = _engine_language_supported
    data = await _engine_post(
        "/v1/audio/transcriptions/details",
        _chunk_payload(wav_path, language, send_language),
    )
    if (
        send_language
        and isinstance(data, JSONResponse)
        and _is_unknown_language_option(data)
    ):
        _engine_language_supported = False
        data = await _engine_post(
            "/v1/audio/transcriptions/details",
            _chunk_payload(wav_path, language, False),
        )
    return data


async def _longform_vad(wav_path: str, tmpdir: str, duration: float,
                        language: str = "auto") -> Optional[dict[str, Any]]:
    assert _vad is not None
    pcm_bytes, n_samples = await asyncio.to_thread(read_pcm16, wav_path)
    pcm = np.frombuffer(pcm_bytes, dtype="<i2").astype(np.float32) / 32768.0
    # A stuck ONNX Run() cannot be cancelled. Exit so Docker --restart
    # replaces the process; the next transcription must not share that session.
    vad_timeout = max(60.0, min(600.0, 20.0 + duration * 0.2))
    try:
        probs = await asyncio.wait_for(
            asyncio.to_thread(_vad.speech_probs, pcm),
            timeout=vad_timeout,
        )
    except asyncio.TimeoutError:
        engine.fatal = "GigaAM VAD did not return; process will exit so Docker can restart it"
        print(f"[shield] {engine.fatal}", flush=True)

        async def _die() -> None:
            await asyncio.sleep(1.0)
            os._exit(70)

        asyncio.create_task(_die())
        return _error(503, "vad_stuck", engine.fatal)
    except Exception:
        return None

    if duration <= ONE_PASS_SEC:
        seg = trim_boundary(probs, duration, TRIM_PAD_SEC)
        segments = [seg]
        mode = "trim_only"
    else:
        segments = plan_segments(
            probs,
            duration,
            merge_gap=MERGE_GAP_SEC,
            pad=VAD_PAD_SEC,
            strict_limit=STRICT_LIMIT_SEC,
            split_context=SPLIT_CONTEXT_SEC,
        )
        mode = "gigaam_vad"

    groups: List[List[Token]] = []
    wall_ms = 0.0
    requested_language = language
    detected_language = None
    for index, seg in enumerate(segments):
        start = max(0, seg.start_sample)
        end = min(n_samples, seg.end_sample)
        if end - start < 320:  # 20 ms of audio
            groups.append([])
            continue
        slice_path = os.path.join(tmpdir, f"seg_{index:04d}.wav")
        await asyncio.to_thread(write_wav_slice, pcm_bytes, slice_path, start, end)
        try:
            data = await _transcribe_chunk(slice_path, requested_language)
        finally:
            try:
                os.remove(slice_path)
            except OSError:
                pass
        if isinstance(data, JSONResponse):
            return data
        detected_language = detected_language or data.get("language")
        wall_ms += float((data.get("timing") or {}).get("wall_ms") or 0.0)
        group = tokens_from_chunk(data, start, seg)
        for tok in group:
            tok.span_index = index
        groups.append(group)

    tokens = stitch_tokens(groups)
    out_segments = []
    for index, seg in enumerate(segments):
        words = [tok.word for tok in tokens if tok.span_index == index]
        if not words:
            continue
        out_segments.append({
            "start": seg.start,
            "end": seg.end,
            "text": " ".join(words),
        })
    return {
        "text": " ".join(tok.word for tok in tokens),
        "language": detected_language,
        "words": [{"start": tok.start, "end": tok.end, "word": tok.word} for tok in tokens],
        "segments": out_segments,
        "wall_ms": wall_ms,
        "chunks": len(segments),
        "mode": mode,
    }


async def _transcribe(
    file: Optional[UploadFile],
    audio_file: Optional[UploadFile],
    language: str,
    task: str,
    word_timestamps: bool,
    vad_filter: bool,
    encode: bool,
    vad_parameters: Optional[str],
    segmentation: Optional[str],
):
    del encode  # always soxr 16 kHz, same as the other Shield ASR packages
    upload = file or audio_file
    if upload is None:
        return _error(400, "bad_request", "field 'file' (or alias 'audio_file') is required")
    if task not in ("transcribe", ""):
        return _error(400, "not_supported", "task='translate' is not supported by this engine")
    if IS_COHERE:
        lang_error = _check_cohere_language(language)
        if lang_error is not None:
            return lang_error

    tmpdir = _scratch_dir()
    try:
        wav_path, duration, decode = await _prepare_upload(upload, tmpdir)
        if duration <= 0:
            return _error(400, "bad_request", "decoded audio is empty")
        if AC_MAX_AUDIO_SECONDS > 0 and duration > AC_MAX_AUDIO_SECONDS:
            return _error(
                400,
                "audio_too_long",
                f"audio {duration:.1f}s exceeds limit {AC_MAX_AUDIO_SECONDS:.0f}s",
            )

        chunk_mode = _resolve_chunk_mode(vad_filter) if (IS_QWEN3 or IS_COHERE) else ""

        t0 = time.monotonic()
        if not await _acquire_slot():
            return _error(
                503,
                "queue_timeout",
                f"no inference slot within {AC_QUEUE_TIMEOUT_SEC:.0f}s; try again later",
            )
        try:
            if IS_GIGAAM:
                longform = None
                if longform_enabled() and _vad is not None:
                    try:
                        longform = await _longform_vad(wav_path, tmpdir, duration, language)
                    except ValueError:
                        longform = None
                    if isinstance(longform, JSONResponse):
                        return longform
                if longform is None:
                    # chunk mode "none" on a long file is one CUDA call with no
                    # upper bound. That is how a single request wedges the model
                    # lock for every later request.
                    if duration > ONE_PASS_SEC:
                        return _error(
                            500,
                            "vad_failed",
                            "VAD failed on audio longer than one pass; refusing an unbounded inference",
                        )
                    longform = await _transcribe_chunk(wav_path, language)
                    if isinstance(longform, JSONResponse):
                        return longform
                    longform["mode"] = "engine"
                    longform["words"] = longform.get("words") or []
                    longform["segments"] = longform.get("segments") or []
                    longform["wall_ms"] = float(
                        (longform.get("timing") or {}).get("wall_ms") or 0.0
                    )
                    longform["chunks"] = 1
                data = longform
            else:
                options: dict[str, Any] = {
                    "return_timestamps": False,
                    "audio_chunk_mode": chunk_mode,
                    "audio_chunk_duration_sec": AC_CHUNK_SECONDS,
                    "language": _engine_language(language),
                }
                if IS_COHERE:
                    # cohere_asr2 uses its boundary head for opt-in word timestamps.
                    options["return_timestamps"] = bool(word_timestamps)
                    options["transcript_mode"] = AC_TRANSCRIPT_MODE
                    options["max_tokens"] = AC_MAX_TOKENS
                    options["num_beams"] = AC_NUM_BEAMS
                    options["length_penalty"] = AC_LENGTH_PENALTY
                payload = {
                    "model": AC_MODEL_ID,
                    "audio": wav_path,
                    "options": options,
                    "busy_timeout_ms": AC_BUSY_TIMEOUT_MS,
                }
                data = await _engine_post("/v1/audio/transcriptions/details", payload)
        finally:
            _release_slot()
        wall = time.monotonic() - t0
        if isinstance(data, JSONResponse):
            return data

        sr = float(data.get("sample_rate") or 16000)
        timing = data.get("timing") or {}

        if IS_GIGAAM:
            words = None
            if word_timestamps and data.get("words"):
                if data["mode"] == "engine":
                    words = [
                        AsrWord(
                            start=w["start_sample"] / sr,
                            end=w["end_sample"] / sr,
                            word=w.get("word", ""),
                        )
                        for w in data["words"]
                    ]
                else:
                    words = [
                        AsrWord(start=w["start"], end=w["end"], word=w["word"])
                        for w in data["words"]
                    ]
            segments = None
            if data.get("segments"):
                if data["mode"] == "engine":
                    segments = [
                        AsrSegment(
                            start=s["start_sample"] / sr,
                            end=s["end_sample"] / sr,
                            text=s.get("text", ""),
                        )
                        for s in data["segments"]
                    ]
                else:
                    segments = [
                        AsrSegment(start=s["start"], end=s["end"], text=s["text"])
                        for s in data["segments"]
                    ]
            if not segments and data.get("text"):
                segments = [AsrSegment(start=0.0, end=duration, text=data["text"])]

            infer_s = data.get("wall_ms", wall * 1000) / 1000.0
            extra: dict[str, Any] = {
                "backend": AC_BACKEND,
                "family": AC_FAMILY,
                "mode": data["mode"],
                "merge_gap_sec": MERGE_GAP_SEC,
                "vad_pad_sec": VAD_PAD_SEC,
                "split_context_sec": SPLIT_CONTEXT_SEC,
                "segment_limit_sec": STRICT_LIMIT_SEC,
                "one_pass_sec": ONE_PASS_SEC,
                "chunks": int(data.get("chunks") or 1),
                "decode": decode,
                "rtf": (infer_s / duration) if duration else None,
            }
            if vad_parameters:
                extra["vad_parameters"] = vad_parameters
            if segmentation:
                extra["segmentation"] = segmentation

            resp = AsrTranscriptionResponse(
                text=data.get("text", ""),
                language=_map_language(language or "auto", data.get("language")),
                duration_seconds=duration,
                segments=segments,
                words=words,
                meta=AsrMeta(
                    engine="audio.cpp",
                    model=AC_MODEL_NAME,
                    inference_seconds=infer_s,
                    extra=extra,
                ),
            )
            return JSONResponse(status_code=200, content=resp.model_dump(exclude_none=True))

        if IS_COHERE:
            words = None
            if word_timestamps:
                words = [
                    AsrWord(
                        start=w["start_sample"] / sr,
                        end=w["end_sample"] / sr,
                        word=w.get("word", ""),
                    )
                    for w in (data.get("words") or [])
                ]
            segments = None
            if data.get("segments"):
                segments = [
                    AsrSegment(
                        start=s["start_sample"] / sr,
                        end=s["end_sample"] / sr,
                        text=s.get("text", ""),
                    )
                    for s in data["segments"]
                ]
            elif data.get("text"):
                segments = [AsrSegment(start=0.0, end=duration, text=data["text"])]

            infer_s = float(timing.get("wall_ms") or wall * 1000) / 1000.0
            extra = {
                "backend": AC_BACKEND,
                "family": AC_FAMILY,
                "chunk_mode": chunk_mode,
                "chunk_seconds": AC_CHUNK_SECONDS,
                "transcript_mode": AC_TRANSCRIPT_MODE,
                "decode": decode,
                "rtf": (infer_s / duration) if duration else None,
            }
            if word_timestamps and not words:
                extra["words_unavailable"] = "engine returned no word timestamps"
            if vad_parameters:
                extra["vad_parameters"] = vad_parameters
            if segmentation:
                extra["segmentation"] = segmentation

            resp = AsrTranscriptionResponse(
                text=data.get("text", ""),
                language=_map_language(language or "auto", data.get("language")),
                duration_seconds=float(timing.get("audio_duration_ms") or duration * 1000) / 1000.0,
                segments=segments,
                words=words,
                meta=AsrMeta(
                    engine="audio.cpp",
                    model=AC_MODEL_NAME,
                    inference_seconds=infer_s,
                    extra=extra,
                ),
            )
            return JSONResponse(status_code=200, content=resp.model_dump(exclude_none=True))

        segments = None
        if data.get("segments"):
            segments = [
                AsrSegment(
                    start=s["start_sample"] / sr,
                    end=s["end_sample"] / sr,
                    text=s.get("text", ""),
                )
                for s in data["segments"]
            ]
        elif data.get("text"):
            segments = [AsrSegment(start=0.0, end=duration, text=data["text"])]

        infer_s = float(timing.get("wall_ms") or wall * 1000) / 1000.0
        extra = {
            "backend": AC_BACKEND,
            "family": AC_FAMILY,
            "perf_mode": os.environ.get("AC_PERF_MODE", "off"),
            "chunk_mode": chunk_mode,
            "chunk_seconds": AC_CHUNK_SECONDS,
            "vad": "firered",
            "decode": decode,
            "rtf": (infer_s / duration) if duration else None,
        }
        if word_timestamps:
            extra["words_unavailable"] = "forced aligner is not loaded; transcript only"
        if vad_parameters:
            extra["vad_parameters"] = vad_parameters
        if segmentation:
            extra["segmentation"] = segmentation

        resp = AsrTranscriptionResponse(
            text=data.get("text", ""),
            language=_map_language(language or "auto", data.get("language")),
            duration_seconds=float(timing.get("audio_duration_ms") or duration * 1000) / 1000.0,
            segments=segments,
            # Contract: words[] is present when word_timestamps=true. Qwen3
            # has no forced aligner, so it returns an empty list plus
            # meta.extra.words_unavailable explaining why.
            words=[] if word_timestamps else None,
            meta=AsrMeta(
                engine="audio.cpp",
                model=AC_MODEL_NAME,
                inference_seconds=infer_s,
                extra=extra,
            ),
        )
        return JSONResponse(status_code=200, content=resp.model_dump(exclude_none=True))
    except _UploadTooLarge as e:
        return _error(413, "payload_too_large", str(e))
    except subprocess.CalledProcessError as e:
        err = e.stderr.decode(errors="replace")[-500:] if e.stderr else str(e)
        return _error(400, "decode_failed", f"ffmpeg: {err}")
    except subprocess.TimeoutExpired:
        return _error(400, "decode_failed", f"ffmpeg exceeded {AC_DECODE_TIMEOUT_SEC:.0f}s")
    except OSError as e:
        if e.errno == errno.ENOSPC:
            return _error(507, "insufficient_storage", "temporary storage is full")
        return _error(500, "internal_error", str(e))
    except Exception as e:
        return _error(500, "internal_error", str(e))
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


async def _transcribe_stream(
    file: Optional[UploadFile],
    audio_file: Optional[UploadFile],
    language: str,
    task: str,
    endpoint_silence_ms: int,
):
    if not AC_STREAM_ENABLED:
        return _error(501, "not_supported", "streaming is disabled on this container")
    upload = file or audio_file
    if upload is None:
        return _error(400, "bad_request", "field 'file' (or alias 'audio_file') is required")
    if task not in ("transcribe", ""):
        return _error(400, "not_supported", "task='translate' is not supported by this engine")
    if IS_COHERE:
        lang_error = _check_cohere_language(language)
        if lang_error is not None:
            return lang_error
    if IS_QWEN3 or IS_COHERE:
        if endpoint_silence_ms != 0:
            return _error(
                400,
                "not_supported",
                f"{'Qwen3' if IS_QWEN3 else 'Cohere'} streaming uses chunks "
                "(AC_STREAM_CHUNK_SECONDS); set endpoint_silence_ms=0",
            )
    else:
        if endpoint_silence_ms < 0:
            return _error(400, "bad_request", "endpoint_silence_ms must be >= 0")
        if endpoint_silence_ms > 0 and endpoint_silence_ms < 50:
            return _error(
                400,
                "bad_request",
                "endpoint_silence_ms is too low for reliable phrase cuts; use 0 to disable",
            )
        if endpoint_silence_ms == 0 and AC_STREAM_DEFAULT_ENDPOINT_SILENCE_MS > 0:
            endpoint_silence_ms = AC_STREAM_DEFAULT_ENDPOINT_SILENCE_MS

    if IS_COHERE and AC_STREAM_CHUNK_MODE.strip().lower() not in (
        "auto",
        "quiet_energy",
        "vad",
        "fixed",
    ):
        return _error(
            400,
            "not_supported",
            "Cohere streaming requires AC_STREAM_CHUNK_MODE in auto/quiet_energy/vad/fixed",
        )

    tmpdir = _scratch_dir()
    try:
        wav_path, duration, decode = await _prepare_upload(upload, tmpdir)
        if duration <= 0:
            shutil.rmtree(tmpdir, ignore_errors=True)
            return _error(400, "bad_request", "decoded audio is empty")
        if AC_MAX_AUDIO_SECONDS > 0 and duration > AC_MAX_AUDIO_SECONDS:
            shutil.rmtree(tmpdir, ignore_errors=True)
            return _error(
                400,
                "audio_too_long",
                f"audio {duration:.1f}s exceeds limit {AC_MAX_AUDIO_SECONDS:.0f}s",
            )

        def _stream_payload(send_language: bool) -> dict[str, Any]:
            if IS_QWEN3:
                return {
                    "model": AC_MODEL_STREAM_ID,
                    "audio": wav_path,
                    "stream": True,
                    "options": {
                        "language": _engine_language(language),
                        "audio_chunk_duration_sec": AC_STREAM_CHUNK_SECONDS,
                        "return_timestamps": False,
                    },
                    "busy_timeout_ms": AC_BUSY_TIMEOUT_MS,
                }
            if IS_COHERE:
                # cohere_asr2 streaming rejects audio_chunk_mode=none; windows
                # are cut by AC_STREAM_CHUNK_MODE at most AC_STREAM_CHUNK_SECONDS long.
                return {
                    "model": AC_MODEL_STREAM_ID,
                    "audio": wav_path,
                    "stream": True,
                    "options": {
                        "language": _engine_language(language),
                        "audio_chunk_mode": AC_STREAM_CHUNK_MODE.strip().lower(),
                        "audio_chunk_duration_sec": AC_STREAM_CHUNK_SECONDS_F,
                        "return_timestamps": False,
                        "transcript_mode": AC_TRANSCRIPT_MODE,
                        "max_tokens": AC_MAX_TOKENS,
                        "num_beams": AC_NUM_BEAMS,
                        "length_penalty": AC_LENGTH_PENALTY,
                    },
                    "busy_timeout_ms": AC_BUSY_TIMEOUT_MS,
                }
            options: dict[str, Any] = {"endpoint_silence_ms": endpoint_silence_ms}
            if send_language:
                options["language"] = _engine_language(language)
            return {
                "model": AC_MODEL_STREAM_ID,
                "audio": wav_path,
                "stream": True,
                "options": options,
                "busy_timeout_ms": AC_BUSY_TIMEOUT_MS,
            }

        async def _sse_proxy():
            global _engine_language_supported
            if not await _acquire_slot():
                yield _sse_error(
                    "queue_timeout",
                    f"no inference slot within {AC_QUEUE_TIMEOUT_SEC:.0f}s; try again later",
                )
                shutil.rmtree(tmpdir, ignore_errors=True)
                return
            try:
                if not await _wait_engine_ready():
                    yield _sse_error("engine_unavailable", "audio.cpp is restarting")
                    return
                assert _client is not None
                engine.begin()
                try:
                    attempts = 2 if IS_GIGAAM else 1
                    for attempt in range(attempts):
                        send_language = _engine_language_supported if IS_GIGAAM else True
                        async with _client.stream(
                            "POST",
                            f"{INTERNAL_BASE}/v1/audio/transcriptions",
                            json=_stream_payload(send_language),
                            headers={"Accept": "text/event-stream"},
                            timeout=_engine_timeout(),
                        ) as response:
                            engine.touch()
                            if response.status_code != 200:
                                detail = (await response.aread()).decode("utf-8", errors="replace")
                                if (
                                    IS_GIGAAM
                                    and attempt == 0
                                    and send_language
                                    and _is_unknown_language_option(detail)
                                ):
                                    _engine_language_supported = False
                                    continue
                                if (
                                    response.status_code == 503
                                    and AC_MAX_PARALLEL <= 1
                                    and "server_busy" in detail
                                ):
                                    await _trip("orphaned inference holds the model lock")
                                    yield _sse_error(
                                        "engine_busy",
                                        "audio.cpp model lock was stuck; engine restarted",
                                    )
                                    return
                                yield _sse_error("engine_error", detail[:4000])
                                return
                            async for chunk in response.aiter_bytes():
                                engine.touch()
                                yield chunk
                            return
                except httpx.PoolTimeout:
                    yield _sse_error("engine_unavailable", "audio.cpp connection pool timeout")
                except httpx.ConnectTimeout as exc:
                    engine.need_ready = True
                    yield _sse_error("engine_unavailable", str(exc))
                except httpx.TimeoutException:
                    await _trip("stream stalled")
                    yield _sse_error("timeout", "audio.cpp stream stalled; engine restarted")
                except (httpx.ReadError, httpx.RemoteProtocolError, httpx.WriteError, httpx.CloseError) as exc:
                    await _trip(f"stream connection dropped: {exc}")
                    yield _sse_error("engine_unavailable", "audio.cpp connection lost; engine restarted")
                except httpx.ConnectError as exc:
                    engine.need_ready = True
                    yield _sse_error("engine_unavailable", str(exc))
                except httpx.HTTPError as exc:
                    yield _sse_error("engine_unavailable", str(exc))
                finally:
                    engine.end()
            finally:
                _release_slot()
                shutil.rmtree(tmpdir, ignore_errors=True)

        headers = {
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            "X-Shield-Stream-Model": AC_MODEL_STREAM_ID,
        }
        if IS_QWEN3 or IS_COHERE:
            headers["X-Shield-Stream-Chunk-Seconds"] = AC_STREAM_CHUNK_SECONDS
            if IS_COHERE:
                headers["X-Shield-Stream-Chunk-Mode"] = AC_STREAM_CHUNK_MODE.strip().lower()
        else:
            headers["X-Shield-Stream-Future-Context-Ms"] = str(AC_STREAM_FUTURE_CONTEXT_MS)

        return StreamingResponse(
            _sse_proxy(),
            media_type="text/event-stream",
            headers=headers,
        )
    except _UploadTooLarge as e:
        shutil.rmtree(tmpdir, ignore_errors=True)
        return _error(413, "payload_too_large", str(e))
    except subprocess.CalledProcessError as e:
        shutil.rmtree(tmpdir, ignore_errors=True)
        err = e.stderr.decode(errors="replace")[-500:] if e.stderr else str(e)
        return _error(400, "decode_failed", f"ffmpeg: {err}")
    except subprocess.TimeoutExpired:
        shutil.rmtree(tmpdir, ignore_errors=True)
        return _error(400, "decode_failed", f"ffmpeg exceeded {AC_DECODE_TIMEOUT_SEC:.0f}s")
    except OSError as e:
        shutil.rmtree(tmpdir, ignore_errors=True)
        if e.errno == errno.ENOSPC:
            return _error(507, "insufficient_storage", "temporary storage is full")
        return _error(500, "internal_error", str(e))
    except Exception as e:
        shutil.rmtree(tmpdir, ignore_errors=True)
        return _error(500, "internal_error", str(e))


@app.post(
    TRANSCRIPTIONS_STREAM_PATH,
    responses={
        200: {
            "description": "SSE stream (transcript.text.partial / delta / done, [DONE])",
            "content": {"text/event-stream": {"schema": {"type": "string"}}},
        },
        400: {"model": AsrErrorResponse},
        413: {"model": AsrErrorResponse},
        501: {"model": AsrErrorResponse},
    },
)
async def transcriptions_stream(
    file: Optional[UploadFile] = File(None),
    audio_file: Optional[UploadFile] = File(None),
    language: str = Form("auto"),
    task: str = Form("transcribe"),
    encode: bool = Form(True),
    endpoint_silence_ms: int = Form(0),
):
    """Streaming transcription (SSE OpenAI-style transcript events)."""
    del encode
    return await _transcribe_stream(file, audio_file, language, task, endpoint_silence_ms)


@app.post(
    TRANSCRIPTIONS_PATH,
    response_model=AsrTranscriptionResponse,
    responses={
        400: {"model": AsrErrorResponse},
        413: {"model": AsrErrorResponse},
        500: {"model": AsrErrorResponse},
        503: {"model": AsrErrorResponse},
        504: {"model": AsrErrorResponse},
    },
)
async def transcriptions(
    file: Optional[UploadFile] = File(None),
    audio_file: Optional[UploadFile] = File(None),
    language: str = Form("auto"),
    task: str = Form("transcribe"),
    word_timestamps: bool = Form(False),
    vad_filter: bool = Form(VAD_FILTER_DEFAULT),
    encode: bool = Form(True),
    vad_parameters: Optional[str] = Form(None),
    segmentation: Optional[str] = Form(None),
):
    return await _transcribe(
        file, audio_file, language, task, word_timestamps, vad_filter, encode,
        vad_parameters, segmentation,
    )


@app.post("/asr", include_in_schema=False)
async def asr_legacy(
    file: Optional[UploadFile] = File(None),
    audio_file: Optional[UploadFile] = File(None),
    language: str = Form("auto"),
    task: str = Form("transcribe"),
    word_timestamps: bool = Form(False),
    vad_filter: bool = Form(VAD_FILTER_DEFAULT),
    encode: bool = Form(True),
    vad_parameters: Optional[str] = Form(None),
    segmentation: Optional[str] = Form(None),
):
    return await _transcribe(
        file, audio_file, language, task, word_timestamps, vad_filter, encode,
        vad_parameters, segmentation,
    )
