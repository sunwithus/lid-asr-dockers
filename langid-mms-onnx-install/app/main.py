# -*- coding: utf-8 -*-
"""Shield LID API — facebook/mms-lid-126 (torch или onnx)."""

from __future__ import annotations

import asyncio
import logging
import os
import time
from contextlib import asynccontextmanager
from typing import Protocol

import numpy as np
import uvicorn
from fastapi import File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import RedirectResponse
from fastapi_offline import FastAPIOffline as FastAPI

from audio_io import ffmpeg_to_mono_16k_f32, truncate_seconds
from language_map import whisper_like_codes_known
from lid_common import LidResult, MODEL_ID
from shield_asr_schema import (
    API_VERSION,
    AsrHealthResponse,
    AsrLanguageDetectionResponse,
    AsrLanguageInfo,
    AsrMeta,
)

logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"))
log = logging.getLogger("shield-lid-api")


class LidEngine(Protocol):
    engine_name: str
    model_src: str

    def load_models(self) -> None: ...
    def infer(self, wav16k_mono_float32: np.ndarray) -> LidResult: ...


def _create_engine() -> LidEngine:
    backend = os.environ.get("LID_BACKEND", "torch").strip().lower()
    if backend == "onnx":
        from onnx_engine import MmsOnnxLidEngine

        return MmsOnnxLidEngine()
    from mms_engine import MmsLidEngine

    return MmsLidEngine()


_engine: LidEngine | None = None
_gpu_sem: asyncio.Semaphore | None = None
_model_label = MODEL_ID
_engine_name = "mms-lid"


def _none_language_response(reason: str) -> AsrLanguageDetectionResponse:
    return AsrLanguageDetectionResponse(
        language=AsrLanguageInfo(code="none", confidence=0.0, source="detected"),
        meta=AsrMeta(
            engine=_engine_name,
            model=_model_label,
            inference_seconds=0.0,
            extra={
                "name": "undefined",
                "iso639_3": "und",
                "reason": reason,
                "top5": [],
            },
        ),
    )


@asynccontextmanager
async def lifespan(app: FastAPI):
    global _engine, _gpu_sem, _model_label, _engine_name
    mx = max(1, int(os.environ.get("MAX_PARALLEL_GPU", "2")))
    _gpu_sem = asyncio.Semaphore(mx)
    log.info("Параллельных инференсов: %s", mx)
    _engine = _create_engine()
    _engine.load_models()
    _engine_name = _engine.engine_name
    _model_label = getattr(_engine, "model_src", MODEL_ID)
    yield
    _engine = None
    _gpu_sem = None


app = FastAPI(
    title="Shield Language Detection API",
    description="Определение языка речи: **facebook/mms-lid-126** (126 языков, 16 kHz).",
    version=API_VERSION,
    lifespan=lifespan,
)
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
    return AsrHealthResponse(
        status="ok" if _engine else "error",
        api_version=API_VERSION,
        engine=_engine_name,
        model=_model_label,
    )


@app.get("/v1/languages")
async def list_languages():
    rows = whisper_like_codes_known()
    return {
        "engine": _engine_name,
        "model": _model_label,
        "languages": rows,
        "count": len(rows),
    }


@app.post("/v1/audio/language-detection", response_model=AsrLanguageDetectionResponse)
async def detect_language(
    file: UploadFile = File(..., description="Аудиофайл (WAV, MP3, OGG и др.)"),
    encode: bool = Form(
        default=True,
        description="Перекодировать через ffmpeg перед инференсом (false — raw float32le mono 16 kHz)",
    ),
):
    raw = await file.read()
    if len(raw) < 256:
        return _none_language_response("empty_or_too_short_file")

    try:
        if encode:
            wav = ffmpeg_to_mono_16k_f32(raw, file.filename or "blob")
        else:
            from audio_io import raw_f32le_mono_16k_to_array

            wav = raw_f32le_mono_16k_to_array(raw)
    except Exception as e:
        mode = "ffmpeg decode" if encode else "raw float32le mono 16k"
        raise HTTPException(422, detail=f"Не удалось обработать аудио ({mode}): {e}") from e

    max_sec = float(os.environ.get("MAX_AUDIO_SECONDS", "60"))
    wav = truncate_seconds(wav, max_sec)
    if len(wav) < 3200:
        return _none_language_response("insufficient_samples_after_trim")

    if _engine is None or _gpu_sem is None:
        raise HTTPException(503, detail="Движок не инициализирован")

    t0 = time.perf_counter()
    async with _gpu_sem:
        loop = asyncio.get_running_loop()
        result = await loop.run_in_executor(
            None, lambda: _engine.infer(wav.astype(np.float32, copy=False))
        )
    elapsed = time.perf_counter() - t0

    return AsrLanguageDetectionResponse(
        language=AsrLanguageInfo(code=result.language_code, confidence=result.confidence, source="detected"),
        meta=AsrMeta(
            engine=_engine_name,
            model=_model_label,
            inference_seconds=round(elapsed, 3),
            extra={
                "name": result.language_name,
                "iso639_3": result.iso639_3,
                "top5": result.top5,
            },
        ),
    )


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8010"))
    uvicorn.run("main:app", host="0.0.0.0", port=port, reload=False)
