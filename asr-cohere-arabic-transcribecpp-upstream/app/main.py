"""Shield ASR API for Cohere Transcribe Arabic on transcribe.cpp.

Single-process FastAPI service. The model is loaded once at startup via the
transcribe_cpp Python bindings. One image supports both CUDA and CPU:
- set AC_BACKEND=cuda (default "auto") and run with --gpus all for GPU
- set AC_BACKEND=cpu and run without --gpus for CPU

The service exposes the Shield ASR contract (see _Api-shield-asr/SHIELD-ASR-API.md).
"""
from __future__ import annotations

import asyncio
import os
import subprocess
import tempfile
import time
from contextlib import asynccontextmanager
from typing import Any, Optional

import numpy as np
from fastapi import FastAPI, File, Form, Request, UploadFile
from fastapi.openapi.docs import get_swagger_ui_html
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from .shield_asr_schema import (
    API_VERSION,
    AsrHealthResponse,
    AsrLanguageInfo,
    AsrMeta,
    AsrSegment,
    AsrTranscriptionResponse,
    AsrWord,
)
from .shield_errors import register_shield_exception_handlers, shield_error_response

# ---- config -----------------------------------------------------------------
MODEL_PATH = os.environ.get("AC_MODEL_PATH", "/models/cohere-transcribe-arabic-07-2026-Q8_0.gguf")
MODEL_NAME = os.environ.get("AC_MODEL_NAME", "cohere-transcribe-arabic-07-2026")
MODEL_ID = os.environ.get("AC_MODEL_ID", "cohere-transcribe-arabic")
ENGINE_NAME = os.environ.get("AC_ENGINE_NAME", "transcribe.cpp")
DEFAULT_LANGUAGE = os.environ.get("AC_DEFAULT_LANGUAGE", "auto").strip() or "auto"
BACKEND = os.environ.get("AC_BACKEND", "auto").strip().lower() or "auto"
N_THREADS = max(0, int(os.environ.get("AC_THREADS", "0") or "0"))
MAX_UPLOAD_MB = float(os.environ.get("AC_MAX_UPLOAD_MB", "512"))
MAX_AUDIO_SECONDS = float(os.environ.get("AC_MAX_AUDIO_SECONDS", "3600"))
DECODE_TIMEOUT_SEC = int(os.environ.get("AC_DECODE_TIMEOUT_SEC", "300"))
INFER_TIMEOUT_SEC = int(os.environ.get("AC_INFER_TIMEOUT_SEC", "600"))
VAD_ONNX = os.environ.get("AC_VAD_ONNX", "/opt/shield/vad/vad.onnx")
LONGFORM = os.environ.get("AC_LONGFORM", "gigaam_vad").strip().lower()
LONGFORM_ENABLED = LONGFORM not in ("0", "off", "false", "no", "none")

SR = 16000

# ---- runtime state ----------------------------------------------------------
_model = None
_model_lock = asyncio.Semaphore(1)
_vad = None
_model_error: Optional[str] = None
_model_backend: Optional[str] = None


def _log(msg: str) -> None:
    print(f"[shield-asr] {msg}", flush=True)


def _select_backend(requested: str) -> str:
    requested = (requested or "auto").strip().lower()
    if requested in ("cuda", "cpu", "metal", "vulkan", "cpu_accel", "auto"):
        return requested
    return "auto"


def _load_model():
    global _model, _model_backend, _model_error
    import transcribe_cpp

    backend = _select_backend(BACKEND)
    # For "auto" prefer cuda when available, then fall back to cpu.
    candidates = [backend] if backend != "auto" else ["cuda", "cpu"]
    last_err: Optional[Exception] = None
    for cand in candidates:
        try:
            _log(f"loading model: path={MODEL_PATH} backend={cand} threads={N_THREADS}")
            m = transcribe_cpp.Model(MODEL_PATH, backend=cand)
            _model = m
            _model_backend = cand
            _model_error = None
            _log(f"model loaded: backend={cand} arch={getattr(m, 'arch', '?')}")
            return
        except Exception as e:
            last_err = e
            _log(f"model load failed for backend={cand}: {e}")
    _model = None
    _model_backend = None
    _model_error = f"{type(last_err).__name__}: {last_err}" if last_err else "load failed"


def _load_vad():
    global _vad
    if not LONGFORM_ENABLED:
        _log("longform/VAD disabled")
        return
    if not VAD_ONNX or not os.path.exists(VAD_ONNX):
        _log(f"VAD disabled (missing {VAD_ONNX})")
        return
    try:
        from .gigaam_vad import GigaAMVad
        _vad = GigaAMVad(VAD_ONNX)
        _log(f"VAD loaded: {VAD_ONNX}")
    except Exception as e:
        _vad = None
        _log(f"VAD load failed (continuing without VAD): {e}")


@asynccontextmanager
async def lifespan(app: FastAPI):
    _load_vad()
    _load_model()
    yield
    global _model
    try:
        if _model is not None:
            _model.close()
    except Exception:
        pass
    _model = None


app = FastAPI(
    title=f"Shield ASR - {MODEL_NAME}",
    version=API_VERSION,
    lifespan=lifespan,
    docs_url=None,
    redoc_url=None,
)
register_shield_exception_handlers(app)
app.mount("/static", StaticFiles(directory="/opt/shield/static"), name="static")


def _custom_openapi():
    if app.openapi_schema:
        return app.openapi_schema
    from fastapi.openapi.utils import get_openapi

    schema = get_openapi(title=app.title, version=app.version, routes=app.routes)
    # Make UploadFile render as binary in Swagger UI.
    try:
        props = (
            schema["paths"]["/v1/audio/transcriptions"]["post"]["requestBody"]["content"]
            ["multipart/form-data"]["schema"]["properties"]
        )
        for k in ("file", "audio_file"):
            if k in props:
                props[k].pop("contentMediaType", None)
                props[k]["type"] = "string"
                props[k]["format"] = "binary"
    except Exception:
        pass
    app.openapi_schema = schema
    return app.openapi_schema


app.openapi = _custom_openapi  # type: ignore[assignment]


@app.get("/", include_in_schema=False)
async def root():
    return RedirectResponse("/docs")


@app.get("/docs", include_in_schema=False)
async def docs():
    return get_swagger_ui_html(
        openapi_url=app.openapi_url or "/openapi.json",
        title=f"{app.title} - Swagger UI",
        swagger_js_url="/static/swagger-ui-bundle.js",
        swagger_css_url="/static/swagger-ui.css",
        swagger_favicon_url="/static/favicon.svg",
    )


@app.get("/health", response_model=AsrHealthResponse)
async def health():
    status = "ok" if _model is not None else "error"
    body = AsrHealthResponse(status=status, api_version=API_VERSION, engine=ENGINE_NAME, model=MODEL_NAME)
    if _model_error:
        return JSONResponse(status_code=503, content={**body.model_dump(), "error": _model_error})
    return body


# ---- audio decode -----------------------------------------------------------

def _decode_to_pcm_f32(data: bytes, filename: str) -> np.ndarray:
    """Decode arbitrary audio to mono 16 kHz float32 PCM via ffmpeg."""
    suffix = os.path.splitext(filename or "audio")[1] or ".bin"
    with tempfile.TemporaryDirectory(prefix="asrdec_") as td:
        src = os.path.join(td, f"in{suffix}")
        with open(src, "wb") as f:
            f.write(data)
        cmd = [
            "ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error",
            "-y", "-i", src,
            "-vn", "-sn", "-dn",
            "-ac", "1", "-ar", str(SR),
            "-f", "f32le", "-acodec", "pcm_f32le",
            "pipe:1",
        ]
        try:
            proc = subprocess.run(cmd, capture_output=True, timeout=DECODE_TIMEOUT_SEC, check=False)
        except FileNotFoundError as e:
            raise RuntimeError("ffmpeg not found in image") from e
        except subprocess.TimeoutExpired as e:
            raise TimeoutError(f"ffmpeg decode timeout after {DECODE_TIMEOUT_SEC}s") from e
        if proc.returncode != 0:
            err = (proc.stderr or b"").decode("utf-8", errors="ignore").strip()
            err = err[-600:] if err else "unknown ffmpeg error"
            raise ValueError(f"audio decode failed: {err}")
        raw = proc.stdout or b""
    if not raw:
        return np.zeros((0,), dtype=np.float32)
    if len(raw) % 4 != 0:
        raw = raw[: len(raw) - (len(raw) % 4)]
    pcm = np.frombuffer(raw, dtype=np.float32).copy()
    # Guard against NaN/inf from malformed inputs.
    if not np.isfinite(pcm).all():
        pcm = np.nan_to_num(pcm, nan=0.0, posinf=0.0, neginf=0.0)
    return pcm


def _pcm_duration_sec(pcm: np.ndarray) -> float:
    return float(pcm.shape[0]) / SR if pcm.size else 0.0


# ---- VAD segmentation -------------------------------------------------------

def _vad_segments(pcm: np.ndarray):
    """Return list of (start_sec, end_sec) segments for long-form audio."""
    from .gigaam_vad import plan_segments, trim_boundary
    from .longform import MERGE_GAP_SEC, SPLIT_CONTEXT_SEC, STRICT_LIMIT_SEC, VAD_PAD_SEC, TRIM_PAD_SEC

    duration = _pcm_duration_sec(pcm)
    if duration <= 0:
        return []
    if _vad is None:
        # No VAD: single chunk, but cap by strict limit to avoid huge single pass.
        if duration <= STRICT_LIMIT_SEC:
            return [(0.0, duration)]
        out = []
        t = 0.0
        while t < duration:
            end = min(duration, t + STRICT_LIMIT_SEC)
            out.append((t, end))
            if end >= duration:
                break
            t = end
        return out

    probs = _vad.speech_probs(pcm)
    # Short audio: just trim boundaries.
    if duration <= 30.0:
        seg = trim_boundary(probs, duration, pad=TRIM_PAD_SEC)
        return [(seg.start, seg.end)]
    segments = plan_segments(
        probs,
        duration,
        merge_gap=MERGE_GAP_SEC,
        pad=VAD_PAD_SEC,
        strict_limit=STRICT_LIMIT_SEC,
        split_context=SPLIT_CONTEXT_SEC,
    )
    return [(s.start, s.end) for s in segments]


# ---- transcription ----------------------------------------------------------

def _pick_language(requested: Optional[str]) -> Optional[str]:
    lang = (requested or "").strip().lower()
    if not lang or lang == "auto":
        # Default is auto-detect (no forced language hint) unless AC_DEFAULT_LANGUAGE is set explicitly.
        if DEFAULT_LANGUAGE and DEFAULT_LANGUAGE.lower() != "auto":
            return DEFAULT_LANGUAGE
        return None
    return lang


def _run_transcribe(pcm: np.ndarray, language: Optional[str], timestamps: bool) -> Any:
    if _model is None:
        raise RuntimeError(_model_error or "model not loaded")
    ts = "auto" if timestamps else "none"
    kwargs: dict[str, Any] = {
        "task": "transcribe",
        "language": language,
        "timestamps": ts,
    }
    with _model.session(n_threads=N_THREADS) as session:
        return session.run(pcm, **kwargs)


def _merge_text(parts: list[str]) -> str:
    out: list[str] = []
    for p in parts:
        p = (p or "").strip()
        if not p:
            continue
        if out:
            out.append(" ")
        out.append(p)
    return "".join(out).strip()


def _transcribe_pcm(pcm: np.ndarray, language: Optional[str], want_words: bool, vad_filter: bool):
    duration = _pcm_duration_sec(pcm)
    if duration <= 0:
        return "", [], [], duration, (language or DEFAULT_LANGUAGE)

    use_longform = LONGFORM_ENABLED and (vad_filter or duration > 30.0)
    segments_plan = _vad_segments(pcm) if use_longform else [(0.0, duration)]
    if not segments_plan:
        segments_plan = [(0.0, duration)]

    texts: list[str] = []
    out_segments: list[AsrSegment] = []
    out_words: list[AsrWord] = []
    detected_language: Optional[str] = None

    for (start_s, end_s) in segments_plan:
        s0 = max(0, int(round(start_s * SR)))
        s1 = min(int(pcm.shape[0]), int(round(end_s * SR)))
        if s1 <= s0:
            continue
        chunk = np.ascontiguousarray(pcm[s0:s1], dtype=np.float32)
        if chunk.size == 0:
            continue
        result = _run_transcribe(chunk, language=language, timestamps=want_words)
        text = (getattr(result, "text", None) or "").strip()
        if not detected_language:
            detected_language = (getattr(result, "language", None) or "").strip() or None

        offset = s0 / SR
        r_segments = list(getattr(result, "segments", None) or [])
        if r_segments:
            for seg in r_segments:
                st = (getattr(seg, "t0_ms", 0) or 0) / 1000.0 + offset
                en = (getattr(seg, "t1_ms", 0) or 0) / 1000.0 + offset
                seg_text = (getattr(seg, "text", None) or "").strip()
                if seg_text:
                    out_segments.append(AsrSegment(start=round(st, 3), end=round(max(st, en), 3), text=seg_text))
        elif text:
            out_segments.append(AsrSegment(start=round(offset, 3), end=round(s1 / SR, 3), text=text))

        if want_words:
            r_words = list(getattr(result, "words", None) or [])
            for w in r_words:
                wt = (getattr(w, "text", None) or "").strip()
                if not wt:
                    continue
                st = (getattr(w, "t0_ms", 0) or 0) / 1000.0 + offset
                en = (getattr(w, "t1_ms", 0) or 0) / 1000.0 + offset
                out_words.append(AsrWord(start=round(st, 3), end=round(max(st, en), 3), word=wt))

        if text:
            texts.append(text)

    full_text = _merge_text(texts)
    if not out_segments and full_text:
        out_segments = [AsrSegment(start=0.0, end=round(duration, 3), text=full_text)]
    fallback_lang = DEFAULT_LANGUAGE if DEFAULT_LANGUAGE.lower() != "auto" else "ar"
    return full_text, out_segments, out_words, duration, (detected_language or language or fallback_lang)


# ---- endpoint ---------------------------------------------------------------

def _pick_upload(file: Optional[UploadFile], audio_file: Optional[UploadFile]) -> UploadFile:
    up = file or audio_file
    if up is None:
        raise ValueError("missing file field 'file' (or 'audio_file')")
    return up


@app.post("/v1/audio/transcriptions", response_model=AsrTranscriptionResponse)
async def transcriptions(
    request: Request,
    file: Optional[UploadFile] = File(None),
    audio_file: Optional[UploadFile] = File(None),
    language: str = Form("auto"),
    task: str = Form("transcribe"),
    word_timestamps: bool = Form(False),
    vad_filter: bool = Form(True),
    encode: bool = Form(True),
):
    if _model is None:
        return shield_error_response(503, "unavailable", _model_error or "model not loaded")

    try:
        up = _pick_upload(file, audio_file)
    except ValueError as e:
        return shield_error_response(400, "bad_request", str(e))

    if task and task.strip().lower() not in ("transcribe",):
        return shield_error_response(400, "bad_request", f"unsupported task '{task}'; supported: transcribe")

    filename = up.filename or "audio"
    data = await up.read()
    if not data:
        return shield_error_response(400, "bad_request", "empty audio file")
    size_mb = len(data) / (1024 * 1024)
    if size_mb > MAX_UPLOAD_MB:
        return shield_error_response(413, "payload_too_large", f"file too large: {size_mb:.1f} MB > {MAX_UPLOAD_MB:.0f} MB")

    lang = _pick_language(language)

    try:
        pcm = await asyncio.to_thread(_decode_to_pcm_f32, data, filename)
    except ValueError as e:
        return shield_error_response(400, "bad_request", str(e))
    except TimeoutError as e:
        return shield_error_response(400, "bad_request", str(e))
    except RuntimeError as e:
        return shield_error_response(503, "unavailable", str(e))

    duration = _pcm_duration_sec(pcm)
    if duration <= 0:
        return shield_error_response(400, "bad_request", "decoded audio is empty")
    if duration > MAX_AUDIO_SECONDS:
        return shield_error_response(413, "payload_too_large", f"audio too long: {duration:.1f}s > {MAX_AUDIO_SECONDS:.0f}s")

    t0 = time.perf_counter()
    try:
        async with _model_lock:
            full_text, segments, words, dur, det_lang = await asyncio.wait_for(
                asyncio.to_thread(_transcribe_pcm, pcm, lang, bool(word_timestamps), bool(vad_filter)),
                timeout=INFER_TIMEOUT_SEC,
            )
    except asyncio.TimeoutError:
        return shield_error_response(504, "timeout", f"inference timeout after {INFER_TIMEOUT_SEC}s")
    except ValueError as e:
        return shield_error_response(400, "bad_request", str(e))
    except Exception as e:
        _log(f"transcription failed: {type(e).__name__}: {e}")
        return shield_error_response(500, "internal_error", f"transcription failed: {type(e).__name__}")

    infer_s = round(time.perf_counter() - t0, 3)
    fallback_lang = DEFAULT_LANGUAGE if DEFAULT_LANGUAGE.lower() != "auto" else "ar"
    language_info = AsrLanguageInfo(
        code=(det_lang or lang or fallback_lang),
        confidence=None,
        source="requested" if (language and language.strip().lower() not in ("", "auto")) else "detected",
    )

    resp = AsrTranscriptionResponse(
        text=full_text,
        language=language_info,
        duration_seconds=round(float(dur), 3),
        segments=segments or None,
        words=(words if word_timestamps and words else None),
        meta=AsrMeta(
            engine=ENGINE_NAME,
            model=MODEL_NAME,
            inference_seconds=infer_s,
            extra={
                "backend": _model_backend,
                "model_id": MODEL_ID,
                "vad_filter": bool(vad_filter),
                "word_timestamps": bool(word_timestamps),
            },
        ),
    )
    return resp


@app.post("/v1/audio/transcriptions/stream")
async def transcriptions_stream():
    # Honest capability signal: no streaming implemented for this engine.
    return shield_error_response(501, "not_supported", "streaming transcription is not supported by this engine; use POST /v1/audio/transcriptions")
