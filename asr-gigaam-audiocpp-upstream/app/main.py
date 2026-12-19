"""Shield ASR adapter for GigaAM v4_rnnt / Multilingual_v2_rnnt on audio.cpp.

External contract: _Api-shield-asr/SHIELD-ASR-API.md
Internal engine:   audiocpp_server /v1/audio/transcriptions/details
VAD:               official GigaAM VAD exported to ONNX, segmented in Python.
"""
from __future__ import annotations

import asyncio
import json
import os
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
    TRANSCRIPTIONS_STREAM_PATH,
    AsrHealthResponse,
    AsrLanguageInfo,
    AsrMeta,
    AsrSegment,
    AsrTranscriptionResponse,
    AsrWord,
)

PORT = int(os.environ.get("PORT", "8000"))
AC_PORT = int(os.environ.get("AC_PORT", "8081"))
AC_MODEL_ID = os.environ.get("AC_MODEL_ID", "asr")
AC_FAMILY = "gigaam_asr"
AC_MODEL_NAME = os.environ.get("AC_MODEL_NAME", AC_MODEL_ID)
AC_BACKEND = os.environ.get("AC_BACKEND", "cuda")
AC_DEFAULT_LANGUAGE = os.environ.get("AC_DEFAULT_LANGUAGE", "auto")
AC_MAX_PARALLEL = int(os.environ.get("AC_MAX_PARALLEL", "1"))
AC_MAX_AUDIO_SECONDS = float(os.environ.get("AC_MAX_AUDIO_SECONDS", "0"))
AC_MAX_UPLOAD_MB = float(os.environ.get("AC_MAX_UPLOAD_MB", "512"))
AC_INFER_TIMEOUT_SEC = infer_timeout_sec()
AC_BUSY_TIMEOUT_MS = busy_timeout_ms()
# How long a queued request may wait for the single inference semaphore
# (AC_MAX_PARALLEL=1) before answering 503 queue_timeout. Without it a client
# that disconnects still occupies the queue and later callers wait forever.
AC_QUEUE_TIMEOUT_SEC = float(os.environ.get("AC_QUEUE_TIMEOUT_SEC", "120"))
AC_DECODE_TIMEOUT_SEC = float(os.environ.get("AC_DECODE_TIMEOUT_SEC", "300"))
AC_ENGINE_READY_SEC = float(os.environ.get("AC_ENGINE_READY_SEC", "180"))
AC_VAD_ONNX = os.environ.get("AC_VAD_ONNX", "/opt/shield/vad/vad.onnx")
AC_THREADS = int(os.environ.get("AC_THREADS", "8"))
AC_SOFT_GAIN = os.environ.get("AC_SOFT_GAIN", "1").lower() not in ("0", "off", "false", "no")
AC_MODEL_STREAM_ID = os.environ.get("AC_MODEL_STREAM_ID", f"{AC_MODEL_ID}-stream")
AC_STREAM_ENABLED = os.environ.get("AC_STREAM_ENABLED", "1").lower() not in (
    "0",
    "off",
    "false",
    "no",
)
AC_STREAM_FUTURE_CONTEXT_MS = int(os.environ.get("AC_STREAM_FUTURE_CONTEXT_MS", "640"))
AC_STREAM_DEFAULT_ENDPOINT_SILENCE_MS = int(
    os.environ.get("AC_STREAM_ENDPOINT_SILENCE_MS", "0")
)

INTERNAL_BASE = f"http://127.0.0.1:{AC_PORT}"

_semaphore = asyncio.Semaphore(AC_MAX_PARALLEL)


async def _acquire_slot():
    """Wait for the inference slot, bounded by AC_QUEUE_TIMEOUT_SEC.

    The per-engine busy_timeout_ms only applies inside audiocpp_server. When
    AC_MAX_PARALLEL=1, requests line up here, so a stuck predecessor (or a
    poisoned queue) must not keep later callers waiting indefinitely.
    """
    try:
        await asyncio.wait_for(_semaphore.acquire(), timeout=AC_QUEUE_TIMEOUT_SEC)
    except asyncio.TimeoutError:
        return False
    return True


def _release_slot() -> None:
    _semaphore.release()


_client: Optional[httpx.AsyncClient] = None
_vad: Optional[GigaAMVad] = None
# A GGUF may embed a contract without the `language` request option. If the
# engine falls back to it, drop the option and retry instead of failing every
# transcription with "unknown GigaAM ASR request option: language".
_engine_language_supported = True


def _engine_timeout() -> httpx.Timeout:
    # read is idle time between bytes, so a live SSE stream is not cut off
    # for being long — only for going silent. pool must stay short: a dead
    # keepalive must not sit in the queue for the whole inference budget.
    return httpx.Timeout(
        connect=5.0,
        read=AC_INFER_TIMEOUT_SEC,
        write=60.0,
        pool=5.0,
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


@asynccontextmanager
async def lifespan(app: FastAPI):
    global _client, _vad
    _sweep_scratch(max_age_sec=0)
    _client = _new_client()
    _vad = await asyncio.to_thread(GigaAMVad, AC_VAD_ONNX, max(1, min(AC_THREADS, 4)))
    print(
        f"[shield] infer timeout {AC_INFER_TIMEOUT_SEC:.0f}s, "
        f"busy ceiling {AC_BUSY_TIMEOUT_MS}ms, "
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
    )


@app.get("/health", response_model=AsrHealthResponse)
async def health():
    # Docker's healthcheck uses curl -f. Return 503 only when this process
    # itself is wedged (VAD thread, or we cannot signal the engine). A CUDA
    # stall is cleared by killing audiocpp_server; /health stays 200 so
    # Docker does not recreate the container on top of that restart.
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


def _scratch_dir() -> str:
    root = os.environ.get("AC_TMP_DIR", "/dev/shm")
    if root and os.path.isdir(root) and os.access(root, os.W_OK):
        return tempfile.mkdtemp(prefix="shield_ac_", dir=root)
    return tempfile.mkdtemp(prefix="shield_ac_")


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


def _wav_duration(path: str) -> float:
    with wave.open(path, "rb") as w:
        return w.getnframes() / float(w.getframerate())


def _decode_wav(src: str, dst: str) -> None:
    """Decode to mono 16 kHz PCM16 with soxr precision=28 and conservative gain."""
    cmd = [
        "ffmpeg", "-nostdin", "-y", "-i", src,
        "-af", "aresample=resampler=soxr:precision=28:async=1:first_pts=0",
        "-ar", "16000", "-ac", "1",
        "-f", "f32le", "-acodec", "pcm_f32le", "-",
    ]
    try:
        raw = subprocess.run(
            cmd, check=True, capture_output=True, timeout=AC_DECODE_TIMEOUT_SEC
        ).stdout
    except subprocess.CalledProcessError:
        # ffmpeg builds without libsoxr (e.g. the upstream audio.cpp image
        # ships ffmpeg 6.1 without it): retry with the plain resampler.
        cmd[cmd.index("-af") + 1] = "aresample=async=1:first_pts=0"
        raw = subprocess.run(
            cmd, check=True, capture_output=True, timeout=AC_DECODE_TIMEOUT_SEC
        ).stdout

    pcm = np.frombuffer(raw, dtype="<f4").astype(np.float32, copy=True)
    if pcm.size:
        peak = float(np.max(np.abs(pcm)))
        gain = 1.0
        if AC_SOFT_GAIN and peak > 0.0:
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
        # released the lock (client disconnect does not cancel CUDA work).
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


def _engine_language(request_lang: str) -> str:
    code = (request_lang or "").strip().lower()
    if code in ("", "auto"):
        code = (AC_DEFAULT_LANGUAGE or "").strip().lower()
    return code or "auto"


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


def _map_language(request_lang: str, engine_lang: Optional[str]) -> AsrLanguageInfo:
    if request_lang and request_lang.lower() not in ("auto", ""):
        return AsrLanguageInfo(code=request_lang, source="requested")
    if engine_lang:
        return AsrLanguageInfo(code=engine_lang, source="detected")
    if AC_DEFAULT_LANGUAGE and AC_DEFAULT_LANGUAGE != "auto":
        return AsrLanguageInfo(code=AC_DEFAULT_LANGUAGE, source="model")
    return AsrLanguageInfo(code="unknown", source="unknown")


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
    upload = file or audio_file
    if upload is None:
        return _error(400, "bad_request", "field 'file' (or alias 'audio_file') is required")
    if task not in ("transcribe", ""):
        return _error(400, "not_supported", "task='translate' is not supported by this engine")

    tmpdir = _scratch_dir()
    try:
        raw_path = os.path.join(tmpdir, "input" + os.path.splitext(upload.filename or "")[1])
        await _save_upload(upload, raw_path)

        wav_path = os.path.join(tmpdir, "audio_16k.wav")
        await asyncio.to_thread(_decode_wav, raw_path, wav_path)
        try:
            os.remove(raw_path)
        except OSError:
            pass

        duration = _wav_duration(wav_path)
        if AC_MAX_AUDIO_SECONDS > 0 and duration > AC_MAX_AUDIO_SECONDS:
            return _error(400, "audio_too_long", f"audio {duration:.1f}s exceeds limit {AC_MAX_AUDIO_SECONDS:.0f}s")

        t0 = time.monotonic()
        longform = None
        if not await _acquire_slot():
            return _error(
                503,
                "queue_timeout",
                f"no inference slot within {AC_QUEUE_TIMEOUT_SEC:.0f}s; try again later",
            )
        try:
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
                longform["wall_ms"] = float((longform.get("timing") or {}).get("wall_ms") or 0.0)
                longform["chunks"] = 1
        finally:
            _release_slot()
        wall = time.monotonic() - t0

        sr = float(longform.get("sample_rate") or 16000)
        words = None
        if word_timestamps and longform.get("words"):
            if longform["mode"] == "engine":
                words = [
                    AsrWord(start=w["start_sample"] / sr, end=w["end_sample"] / sr, word=w.get("word", ""))
                    for w in longform["words"]
                ]
            else:
                words = [
                    AsrWord(start=w["start"], end=w["end"], word=w["word"])
                    for w in longform["words"]
                ]
        segments = None
        if longform.get("segments"):
            if longform["mode"] == "engine":
                segments = [
                    AsrSegment(start=s["start_sample"] / sr, end=s["end_sample"] / sr, text=s.get("text", ""))
                    for s in longform["segments"]
                ]
            else:
                segments = [AsrSegment(start=s["start"], end=s["end"], text=s["text"]) for s in longform["segments"]]
        if not segments and longform.get("text"):
            segments = [AsrSegment(start=0.0, end=duration, text=longform["text"])]

        infer_s = longform.get("wall_ms", wall * 1000) / 1000.0
        extra: dict[str, Any] = {
            "backend": AC_BACKEND,
            "family": AC_FAMILY,
            "mode": longform["mode"],
            "merge_gap_sec": MERGE_GAP_SEC,
            "vad_pad_sec": VAD_PAD_SEC,
            "split_context_sec": SPLIT_CONTEXT_SEC,
            "segment_limit_sec": STRICT_LIMIT_SEC,
            "one_pass_sec": ONE_PASS_SEC,
            "chunks": int(longform.get("chunks") or 1),
            "rtf": (infer_s / duration) if duration else None,
        }
        if vad_parameters:
            extra["vad_parameters"] = vad_parameters
        if segmentation:
            extra["segmentation"] = segmentation

        resp = AsrTranscriptionResponse(
            text=longform.get("text", ""),
            language=_map_language(language or "auto", longform.get("language")),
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
    except _UploadTooLarge as e:
        return _error(413, "payload_too_large", str(e))
    except subprocess.CalledProcessError as e:
        return _error(400, "decode_failed", f"ffmpeg: {e.stderr.decode(errors='replace')[-500:]}")
    except subprocess.TimeoutExpired:
        return _error(400, "decode_failed", f"ffmpeg exceeded {AC_DECODE_TIMEOUT_SEC:.0f}s")
    except Exception as e:
        return _error(500, "internal_error", str(e))
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


async def _transcribe_stream(
    file: Optional[UploadFile],
    audio_file: Optional[UploadFile],
    language: str,
    task: str,
    encode: bool,
    endpoint_silence_ms: int,
):
    if not AC_STREAM_ENABLED:
        return _error(501, "not_supported", "streaming is disabled on this container")
    upload = file or audio_file
    if upload is None:
        return _error(400, "bad_request", "field 'file' (or alias 'audio_file') is required")
    if task not in ("transcribe", ""):
        return _error(400, "not_supported", "task='translate' is not supported by this engine")
    if endpoint_silence_ms < 0:
        return _error(400, "bad_request", "endpoint_silence_ms must be >= 0")
    if endpoint_silence_ms > 0 and endpoint_silence_ms < 50:
        return _error(
            400,
            "bad_request",
            "endpoint_silence_ms is too low for reliable phrase cuts; use 0 to disable",
        )

    tmpdir = _scratch_dir()
    try:
        raw_path = os.path.join(tmpdir, "input" + os.path.splitext(upload.filename or "")[1])
        await _save_upload(upload, raw_path)

        wav_path = os.path.join(tmpdir, "audio_16k.wav")
        await asyncio.to_thread(_decode_wav, raw_path, wav_path)
        try:
            os.remove(raw_path)
        except OSError:
            pass

        duration = _wav_duration(wav_path)
        if AC_MAX_AUDIO_SECONDS > 0 and duration > AC_MAX_AUDIO_SECONDS:
            return _error(400, "audio_too_long", f"audio {duration:.1f}s exceeds limit {AC_MAX_AUDIO_SECONDS:.0f}s")

        def _stream_payload(send_language: bool) -> dict[str, Any]:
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
                engine.begin()
                try:
                    assert _client is not None
                    for attempt in range(2):
                        send_language = _engine_language_supported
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
                                    attempt == 0
                                    and send_language
                                    and _is_unknown_language_option(detail)
                                ):
                                    _engine_language_supported = False
                                    continue
                                if response.status_code == 503 and AC_MAX_PARALLEL <= 1 and "server_busy" in detail:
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

        return StreamingResponse(
            _sse_proxy(),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "X-Accel-Buffering": "no",
                "X-Shield-Stream-Model": AC_MODEL_STREAM_ID,
                "X-Shield-Stream-Future-Context-Ms": str(AC_STREAM_FUTURE_CONTEXT_MS),
            },
        )
    except _UploadTooLarge as e:
        shutil.rmtree(tmpdir, ignore_errors=True)
        return _error(413, "payload_too_large", str(e))
    except subprocess.CalledProcessError as e:
        shutil.rmtree(tmpdir, ignore_errors=True)
        return _error(400, "decode_failed", f"ffmpeg: {e.stderr.decode(errors='replace')[-500:]}")
    except subprocess.TimeoutExpired:
        shutil.rmtree(tmpdir, ignore_errors=True)
        return _error(400, "decode_failed", f"ffmpeg exceeded {AC_DECODE_TIMEOUT_SEC:.0f}s")
    except Exception as e:
        shutil.rmtree(tmpdir, ignore_errors=True)
        return _error(500, "internal_error", str(e))


@app.post(TRANSCRIPTIONS_STREAM_PATH)
async def transcriptions_stream(
    file: Optional[UploadFile] = File(None),
    audio_file: Optional[UploadFile] = File(None),
    language: str = Form("auto"),
    task: str = Form("transcribe"),
    encode: bool = Form(True),
    endpoint_silence_ms: int = Form(0),
):
    """GigaAM Zapformer streaming (160/320/640 ms); SSE OpenAI-style transcript events."""
    silence = endpoint_silence_ms
    if silence == 0 and AC_STREAM_DEFAULT_ENDPOINT_SILENCE_MS > 0:
        silence = AC_STREAM_DEFAULT_ENDPOINT_SILENCE_MS
    return await _transcribe_stream(file, audio_file, language, task, encode, silence)


@app.post("/v1/audio/transcriptions")
async def transcriptions(
    file: Optional[UploadFile] = File(None),
    audio_file: Optional[UploadFile] = File(None),
    language: str = Form("auto"),
    task: str = Form("transcribe"),
    word_timestamps: bool = Form(False),
    vad_filter: bool = Form(False),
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
    vad_filter: bool = Form(False),
    encode: bool = Form(True),
    vad_parameters: Optional[str] = Form(None),
    segmentation: Optional[str] = Form(None),
):
    return await _transcribe(
        file, audio_file, language, task, word_timestamps, vad_filter, encode,
        vad_parameters, segmentation,
    )
