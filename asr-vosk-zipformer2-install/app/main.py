# -*- coding: utf-8 -*-
"""Shield ASR API — Vosk Zipformer2 (sherpa-onnx, CPU)."""

from __future__ import annotations

import asyncio
import logging
import os
import time
from contextlib import asynccontextmanager
from typing import Optional

import uvicorn
from fastapi import File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import RedirectResponse
from fastapi_offline import FastAPIOffline as FastAPI

from audio_io import ffmpeg_to_mono_16k_f32, raw_pcm16_mono_16k_to_f32
from shield_errors import register_shield_exception_handlers, shield_error_response
from shield_asr_schema import (
    API_VERSION,
    AsrHealthResponse,
    AsrLanguageDetectionResponse,
    AsrLanguageInfo,
    AsrMeta,
    AsrSegment,
    AsrTranscriptionResponse,
    AsrWord,
    TRANSCRIPTIONS_STREAM_PATH,
)
from zipformer_engine import VadUnavailableError, ZipformerEngine, parse_vad_parameters_json

logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"))
log = logging.getLogger("vosk-zipformer-asr")

_engine: ZipformerEngine | None = None
_infer_sem: asyncio.Semaphore | None = None


def _resolve_upload(file: Optional[UploadFile], audio_file: Optional[UploadFile]) -> UploadFile:
    upload = file or audio_file
    if upload is None:
        raise HTTPException(status_code=400, detail="field 'file' (or alias 'audio_file') is required")
    return upload


def _lang_info(requested: Optional[str], model_lang: str) -> AsrLanguageInfo:
    req = (requested or "").strip().lower()
    if req and req not in ("auto", ""):
        return AsrLanguageInfo(code=req, source="requested")
    return AsrLanguageInfo(code=model_lang, confidence=1.0, source="model")


@asynccontextmanager
async def lifespan(app: FastAPI):
    global _engine, _infer_sem
    mx = max(1, int(os.environ.get("MAX_PARALLEL", "2")))
    _infer_sem = asyncio.Semaphore(mx)
    _engine = ZipformerEngine()
    _engine.load_models()
    log.info(
        "Готов: model=%s lang=%s threads=%s",
        _engine.model_name,
        _engine.model_language,
        os.environ.get("SHERPA_NUM_THREADS", "4"),
    )
    yield
    _engine = None
    _infer_sem = None


app = FastAPI(
    title="Shield ASR — Vosk Zipformer2 (sherpa-onnx)",
    description="Offline Zipformer2 из Hugging Face (`alphacep/vosk-model-*`). Shield ASR API v1.",
    version=API_VERSION,
    lifespan=lifespan,
)
register_shield_exception_handlers(app)
app.add_middleware(
    CORSMiddleware,
    allow_origins=os.environ.get("CORS_ORIGINS", "*").split(","),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/", response_class=RedirectResponse, include_in_schema=False)
async def root():
    return "/docs"


@app.get("/health", response_model=AsrHealthResponse)
async def health():
    eng = _engine
    return AsrHealthResponse(
        status="ok" if eng else "error",
        api_version=API_VERSION,
        engine=ZipformerEngine.engine_name,
        model=eng.model_name if eng else None,
    )


@app.post(TRANSCRIPTIONS_STREAM_PATH, include_in_schema=True)
async def transcribe_stream():
    return shield_error_response(
        501,
        "not_supported",
        "streaming is not supported; use POST /v1/audio/transcriptions",
    )


@app.post("/v1/audio/transcriptions", response_model=AsrTranscriptionResponse)
async def transcribe(
    file: Optional[UploadFile] = File(default=None, description="Аудиофайл"),
    audio_file: Optional[UploadFile] = File(default=None, description="Алиас file"),
    language: Optional[str] = Form(default=None),
    task: Optional[str] = Form(default="transcribe"),
    word_timestamps: bool = Form(default=False),
    vad_filter: bool = Form(default=False),
    encode: bool = Form(default=True, description="Перекодировать через ffmpeg (mono 16 kHz)"),
    vad_parameters: Optional[str] = Form(default=None, description="JSON параметров Silero VAD (sherpa-onnx)"),
):
    if (task or "transcribe").strip().lower() == "translate":
        return shield_error_response(501, "not_supported", "task=translate не поддерживается этой моделью")

    eng = _engine
    sem = _infer_sem
    if eng is None or sem is None:
        raise HTTPException(500, "engine not ready")

    try:
        vad_params = parse_vad_parameters_json(vad_parameters)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc

    upload = _resolve_upload(file, audio_file)
    raw = await upload.read()
    if not raw:
        raise HTTPException(400, "empty audio")

    t0 = time.perf_counter()
    async with sem:
        def _run():
            if encode:
                audio = ffmpeg_to_mono_16k_f32(raw, upload.filename or "audio")
            else:
                audio = raw_pcm16_mono_16k_to_f32(raw)
            return eng.transcribe(
                audio,
                vad_filter=vad_filter,
                vad_parameters=vad_params,
                word_timestamps=word_timestamps,
            )

        try:
            result = await asyncio.to_thread(_run)
        except VadUnavailableError as exc:
            return shield_error_response(503, "internal_error", str(exc))
    elapsed = time.perf_counter() - t0

    segments = [
        AsrSegment(start=s.start, end=s.end, text=s.text) for s in result.segments
    ] or None
    words = [AsrWord(start=a, end=b, word=w) for a, b, w in result.words] or None

    return AsrTranscriptionResponse(
        text=result.text,
        language=_lang_info(language, eng.model_language),
        duration_seconds=result.duration_seconds,
        segments=segments,
        words=words if word_timestamps else None,
        meta=AsrMeta(
            engine=eng.engine_name,
            model=eng.model_name,
            inference_seconds=round(elapsed, 3),
            extra={
                "vad_filter": vad_filter,
                "encode": encode,
                "decoding_method": os.environ.get("SHERPA_DECODING_METHOD", "modified_beam_search"),
                "provider": os.environ.get("SHERPA_PROVIDER", "cpu"),
            },
        ),
    )


@app.post("/v1/audio/language-detection", response_model=AsrLanguageDetectionResponse)
async def detect_language():
    eng = _engine
    if eng is None:
        raise HTTPException(500, "engine not ready")
    return AsrLanguageDetectionResponse(
        language=AsrLanguageInfo(code=eng.model_language, confidence=1.0, source="model"),
        meta=AsrMeta(engine=eng.engine_name, model=eng.model_name, extra={"note": "fixed model language"}),
    )


if __name__ == "__main__":
    uvicorn.run(
        "main:app",
        host="0.0.0.0",
        port=int(os.environ.get("PORT", "2712")),
        loop="asyncio",
    )