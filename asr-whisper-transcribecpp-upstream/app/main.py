# -*- coding: utf-8 -*-
"""Shield ASR API v1.1 для Whisper large-v3-turbo / transcribe.cpp."""
from __future__ import annotations

import asyncio
import logging
import os
import shutil
import tempfile
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Optional

import transcribe_cpp as tc
from fastapi import FastAPI, File, Form, UploadFile
from fastapi.openapi.docs import get_swagger_ui_html
from fastapi.openapi.utils import get_openapi
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from .audio import AudioDecodeError, decode_audio
from .config import Settings
from .engine import TranscribeEngine
from .shield_asr_schema import (
    API_VERSION,
    TRANSCRIPTIONS_STREAM_PATH,
    AsrHealthResponse,
    AsrLanguageDetectionResponse,
    AsrLanguageInfo,
    AsrMeta,
    AsrSegment,
    AsrTranscriptionResponse,
)
from .shield_errors import register_shield_exception_handlers, shield_error_response
from .vad import VadParameterError, default_vad_json, normalize_vad_parameters, parse_vad_json

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-7s | %(name)s | %(message)s",
)
logger = logging.getLogger("shield-whisper-api")

engine = TranscribeEngine()
_inference_slot = asyncio.Semaphore(1)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    await asyncio.to_thread(engine.load)
    try:
        yield
    finally:
        await asyncio.to_thread(engine.close)


app = FastAPI(
    title="Shield ASR — Whisper large-v3-turbo / transcribe.cpp",
    version=API_VERSION,
    description=(
        "Мультиязычная offline-транскрибация Whisper large-v3-turbo. "
        "Silero VAD v6.2, защищённое декодирование без протягивания контекста, "
        "CPU/CUDA. Word timestamps движком Whisper не предоставляются."
    ),
    lifespan=lifespan,
    docs_url=None,
    redoc_url=None,
)
app.mount("/static", StaticFiles(directory=Settings.STATIC_DIR), name="static")
register_shield_exception_handlers(app)


def custom_openapi():
    if app.openapi_schema:
        return app.openapi_schema
    schema = get_openapi(
        title=app.title,
        version=app.version,
        description=app.description,
        routes=app.routes,
    )
    schema["openapi"] = "3.0.3"
    for body in schema.get("components", {}).get("schemas", {}).values():
        properties = body.get("properties", {})
        for prop in properties.values():
            if prop.get("contentMediaType") == "application/octet-stream":
                prop.pop("contentMediaType", None)
                prop["format"] = "binary"
        if "file" in properties:
            properties["file"] = {
                "title": "Аудиофайл",
                "description": "WAV, MP3, OGG, FLAC, M4A и другие форматы ffmpeg.",
                "type": "string",
                "format": "binary",
            }
            properties.pop("audio_file", None)
            body.setdefault("required", []).append("file")
            body["required"] = list(dict.fromkeys(body["required"]))
    app.openapi_schema = schema
    return schema


app.openapi = custom_openapi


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
    status = "ok" if engine.ready and not engine.fatal else "error"
    body = AsrHealthResponse(status=status, engine="transcribe.cpp", model=Settings.MODEL_NAME)
    return JSONResponse(status_code=200 if status == "ok" else 503, content=body.model_dump())


class UploadTooLarge(ValueError):
    pass


class QueueTimeout(TimeoutError):
    pass


class InferenceTimeout(TimeoutError):
    pass


async def _terminate_process(reason: str) -> None:
    logger.critical("%s; process will exit for Docker restart", reason)
    await asyncio.sleep(1.0)
    os._exit(70)


async def _run_engine(method, /, *args, **kwargs) -> Any:
    try:
        await asyncio.wait_for(_inference_slot.acquire(), timeout=Settings.QUEUE_TIMEOUT_SEC)
    except asyncio.TimeoutError as exc:
        raise QueueTimeout(
            f"no inference slot within {Settings.QUEUE_TIMEOUT_SEC:.0f}s; try again later"
        ) from exc

    job = asyncio.create_task(asyncio.to_thread(method, *args, **kwargs))
    try:
        try:
            return await asyncio.wait_for(asyncio.shield(job), timeout=Settings.INFER_TIMEOUT_SEC)
        except asyncio.TimeoutError as exc:
            engine.cancel_active()
            try:
                await asyncio.wait_for(asyncio.shield(job), timeout=Settings.CANCEL_GRACE_SEC)
            except asyncio.TimeoutError:
                engine.fatal = "native inference did not stop after cancellation"
                asyncio.create_task(_terminate_process(engine.fatal))
            except Exception:
                pass
            raise InferenceTimeout("transcribe.cpp inference timed out and was cancelled") from exc
        except asyncio.CancelledError:
            # Отключившийся HTTP-клиент не должен оставлять CUDA/CPU-задачу
            # держащей единственный слот модели.
            engine.cancel_active()
            try:
                await asyncio.wait_for(asyncio.shield(job), timeout=Settings.CANCEL_GRACE_SEC)
            except asyncio.TimeoutError:
                engine.fatal = "native inference ignored cancellation after client disconnect"
                asyncio.create_task(_terminate_process(engine.fatal))
            except Exception:
                pass
            raise
    finally:
        _inference_slot.release()


def _resolve_upload(file: Optional[UploadFile], audio_file: Optional[UploadFile]) -> UploadFile:
    upload = file or audio_file
    if upload is None:
        raise ValueError("field 'file' (or alias 'audio_file') is required")
    return upload


async def _save_upload(upload: UploadFile, path: str) -> None:
    limit = int(Settings.MAX_UPLOAD_MB * 1024 * 1024)
    written = 0
    with open(path, "wb") as target:
        while chunk := await upload.read(1 << 20):
            written += len(chunk)
            if written > limit:
                raise UploadTooLarge(f"upload exceeds {Settings.MAX_UPLOAD_MB:.0f} MB")
            target.write(chunk)
    if written == 0:
        raise AudioDecodeError("uploaded file is empty")


def _scratch_dir() -> str:
    root = Settings.TMP_DIR
    if root and os.path.isdir(root) and os.access(root, os.W_OK):
        return tempfile.mkdtemp(prefix="shield_tc_", dir=root)
    return tempfile.mkdtemp(prefix="shield_tc_")


async def _decode_upload(upload: UploadFile, tmpdir: str, encode: bool):
    suffix = Path(upload.filename or "").suffix[:16]
    raw_path = os.path.join(tmpdir, "input" + suffix)
    await _save_upload(upload, raw_path)
    try:
        return await asyncio.to_thread(
            decode_audio,
            raw_path,
            encode=encode,
            timeout=Settings.DECODE_TIMEOUT_SEC,
        )
    finally:
        try:
            os.remove(raw_path)
        except OSError:
            pass


def _requested_language(raw: Optional[str]) -> Optional[str]:
    language = (raw or "").strip().lower()
    if language in ("", "auto"):
        return None
    languages = engine.capabilities.languages if engine.capabilities else ()
    if languages and language not in languages:
        raise ValueError(f"unsupported Whisper language code: {language}")
    return language


def _engine_exception(exc: Exception) -> JSONResponse:
    if isinstance(exc, QueueTimeout):
        return shield_error_response(503, "queue_timeout", str(exc))
    if isinstance(exc, InferenceTimeout):
        return shield_error_response(504, "timeout", str(exc))
    if isinstance(exc, (tc.InvalidArgument, VadParameterError, ValueError)):
        return shield_error_response(400, "bad_request", str(exc))
    if isinstance(exc, tc.UnsupportedRequest):
        return shield_error_response(400, "not_supported", str(exc))
    if isinstance(exc, tc.OutOfMemory):
        return shield_error_response(503, "out_of_memory", str(exc))
    if isinstance(exc, (tc.BackendError, tc.Busy)):
        return shield_error_response(503, "engine_unavailable", str(exc))
    logger.exception("Shield transcribe.cpp request failed", exc_info=exc)
    return shield_error_response(500, "engine_error", str(exc)[:2000])


@app.post(TRANSCRIPTIONS_STREAM_PATH)
async def transcriptions_stream():
    return shield_error_response(
        501,
        "not_supported",
        "streaming is not supported by Whisper; use POST /v1/audio/transcriptions",
    )


@app.post("/v1/audio/transcriptions", response_model=AsrTranscriptionResponse)
async def transcriptions(
    file: Optional[UploadFile] = File(None, description="Аудиофайл"),
    audio_file: Optional[UploadFile] = File(None, description="Алиас file"),
    language: str = Form("auto"),
    task: str = Form("transcribe"),
    word_timestamps: bool = Form(False),
    vad_filter: bool = Form(Settings.VAD_DEFAULT),
    encode: bool = Form(True),
    initial_prompt: Optional[str] = Form(None),
    vad_parameters: Optional[str] = Form(default_vad_json()),
):
    tmpdir = _scratch_dir()
    try:
        upload = _resolve_upload(file, audio_file)
        requested = _requested_language(language)
        task = (task or "transcribe").strip().lower()
        if task not in ("transcribe", "translate"):
            raise ValueError("task must be transcribe or translate")
        if task == "translate" and engine.capabilities and not engine.capabilities.supports_translate:
            return shield_error_response(
                400,
                "not_supported",
                "whisper-large-v3-turbo in transcribe.cpp does not support task=translate",
            )
        if initial_prompt and len(initial_prompt) > 4000:
            raise ValueError("initial_prompt exceeds 4000 characters")
        normalized_vad = normalize_vad_parameters(parse_vad_json(vad_parameters))

        pcm = await _decode_upload(upload, tmpdir, encode)
        duration = len(pcm) / 16000.0
        if duration > Settings.MAX_AUDIO_SECONDS:
            return shield_error_response(
                400,
                "audio_too_long",
                f"audio {duration:.1f}s exceeds limit {Settings.MAX_AUDIO_SECONDS:.0f}s",
            )
        result = await _run_engine(
            engine.transcribe,
            pcm,
            language=requested,
            task=task,
            initial_prompt=initial_prompt,
            vad_filter=vad_filter,
            vad_parameters=normalized_vad,
            word_timestamps=word_timestamps,
        )

        code = requested or result.get("language") or "unknown"
        source = "requested" if requested else ("detected" if code != "unknown" else "unknown")
        inference_seconds = float(result.get("inference_seconds") or 0.0)
        extra: dict[str, Any] = {
            **engine.runtime_info(),
            "task": task,
            "encode": encode,
            "vad_filter": vad_filter,
            "vad_parameters": normalized_vad if vad_filter else None,
            "vad_audio_seconds": round(float(result.get("vad_audio_seconds") or 0.0), 3),
            "chunk_seconds": Settings.CHUNK_SECONDS if vad_filter else None,
            "chunks": int(result.get("chunks") or 0),
            "native_compute_seconds": round(float(result.get("native_compute_seconds") or 0.0), 3),
            "rtf": inference_seconds / duration if duration else None,
            "no_speech": bool(result.get("no_speech")),
            "warnings": result.get("warnings") or [],
        }
        if word_timestamps:
            extra["words_unavailable"] = (
                "transcribe.cpp Whisper exposes segment timestamps only; no word timestamps are fabricated"
            )
        response = AsrTranscriptionResponse(
            text=result.get("text", ""),
            language=AsrLanguageInfo(code=code, confidence=None, source=source),
            duration_seconds=duration,
            segments=[AsrSegment(**s) for s in result.get("segments", [])],
            words=[] if word_timestamps else None,
            meta=AsrMeta(
                engine="transcribe.cpp",
                model=Settings.MODEL_NAME,
                inference_seconds=round(inference_seconds, 3),
                extra=extra,
            ),
        )
        return JSONResponse(status_code=200, content=response.model_dump(exclude_none=True))
    except UploadTooLarge as exc:
        return shield_error_response(413, "payload_too_large", str(exc))
    except AudioDecodeError as exc:
        return shield_error_response(400, "decode_failed", str(exc))
    except Exception as exc:
        return _engine_exception(exc)
    finally:
        await upload_close(file, audio_file)
        shutil.rmtree(tmpdir, ignore_errors=True)


async def upload_close(*uploads: Optional[UploadFile]) -> None:
    for upload in uploads:
        if upload is not None:
            try:
                await upload.close()
            except Exception:
                pass


@app.post("/v1/audio/language-detection", response_model=AsrLanguageDetectionResponse)
async def language_detection(
    file: Optional[UploadFile] = File(None, description="Аудиофайл"),
    audio_file: Optional[UploadFile] = File(None, description="Алиас file"),
    encode: bool = Form(True),
):
    tmpdir = _scratch_dir()
    try:
        upload = _resolve_upload(file, audio_file)
        pcm = await _decode_upload(upload, tmpdir, encode)
        duration = len(pcm) / 16000.0
        if duration > Settings.MAX_AUDIO_SECONDS:
            return shield_error_response(400, "audio_too_long", "audio exceeds duration limit")
        result = await _run_engine(engine.detect_language, pcm)
        code = result.get("code") or "unknown"
        response = AsrLanguageDetectionResponse(
            language=AsrLanguageInfo(
                code=code,
                confidence=result.get("confidence"),
                source="detected" if code != "unknown" else "unknown",
            ),
            meta=AsrMeta(
                engine="transcribe.cpp",
                model=Settings.MODEL_NAME,
                inference_seconds=round(float(result.get("inference_seconds") or 0.0), 3),
                extra={**engine.runtime_info(), "no_speech": bool(result.get("no_speech"))},
            ),
        )
        return JSONResponse(status_code=200, content=response.model_dump(exclude_none=True))
    except UploadTooLarge as exc:
        return shield_error_response(413, "payload_too_large", str(exc))
    except AudioDecodeError as exc:
        return shield_error_response(400, "decode_failed", str(exc))
    except Exception as exc:
        return _engine_exception(exc)
    finally:
        await upload_close(file, audio_file)
        shutil.rmtree(tmpdir, ignore_errors=True)


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=Settings.PORT, workers=1)
