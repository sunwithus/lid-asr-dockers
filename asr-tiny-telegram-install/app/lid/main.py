# -*- coding: utf-8 -*-
"""Shield LID API — tinylid (Telegram): определение языка речи, INT4 Whisper-tiny encoder."""

from __future__ import annotations

import asyncio
import logging
import os
import shutil
import time
from contextlib import asynccontextmanager
from typing import Optional

from fastapi import File, Form, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import RedirectResponse
from fastapi_offline import FastAPIOffline as FastAPI

from audio_io import decode_to_raw_file
from bridge import BridgeError, TinyLidBridge
from http_io import max_upload_bytes, read_upload_limited
from language_names import ENGINE, base_code, display_name
from shield_asr_schema import (
    API_VERSION,
    AsrHealthResponse,
    AsrLanguageDetectionResponse,
    AsrLanguageInfo,
    AsrMeta,
)
from shield_errors import register_shield_exception_handlers

logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"))
log = logging.getLogger("shield-lid-tinylid")


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, str(default)))
    except ValueError:
        return default


MODEL_PATH = os.environ.get("LID_MODEL_PATH", "/models/tinylid.bin")
MODEL_NAME = os.environ.get("LID_MODEL_NAME") or os.path.basename(MODEL_PATH)
MAX_AUDIO_SECONDS = _env_int("LID_MAX_AUDIO_SECONDS", 30)
MAX_PARALLEL = max(1, _env_int("MAX_PARALLEL", 1))

_bridge: Optional[TinyLidBridge] = None
_model_langs: list[str] = []
_sem: Optional[asyncio.Semaphore] = None


def _bridge_binary() -> str:
    explicit = os.environ.get("TINYLID_BRIDGE_PATH", "").strip()
    if explicit:
        return explicit
    found = shutil.which("tinyshield-lid-bridge")
    if found:
        return found
    for cand in ("/usr/local/bin/tinyshield-lid-bridge", "/app/bin/tinyshield-lid-bridge"):
        if os.path.exists(cand):
            return cand
    return "tinyshield-lid-bridge"


def _none_response(reason: str, top5: Optional[list[dict]] = None) -> AsrLanguageDetectionResponse:
    return AsrLanguageDetectionResponse(
        language=AsrLanguageInfo(code="none", confidence=0.0, source="detected"),
        meta=AsrMeta(
            engine=ENGINE,
            model=MODEL_NAME,
            inference_seconds=0.0,
            extra={"reason": reason, "name": "undefined", "top5": top5 or []},
        ),
    )


@asynccontextmanager
async def lifespan(app: FastAPI):
    global _bridge, _model_langs, _sem
    _sem = asyncio.Semaphore(MAX_PARALLEL)
    if not os.path.exists(MODEL_PATH):
        raise RuntimeError(f"модель не найдена: {MODEL_PATH}")
    _bridge = TinyLidBridge(_bridge_binary())
    _model_langs = _bridge.load(MODEL_PATH)
    log.info("Модель %s (%s): %s языков", MODEL_NAME, MODEL_PATH, len(_model_langs))
    yield
    if _bridge is not None:
        _bridge.close()
    _bridge = None
    _sem = None


app = FastAPI(
    title="Shield Language Detection API — tinylid",
    description=(
        "Определение языка речи моделью **tinylid** (Telegram): 4-bit Whisper-tiny encoder, 4.4 MB, CPU. "
        "78 языков (ISO 639-1), включая русский, узбекский, английский, украинский, казахский, китайский и кантонский. "
        "Эталон — [dkaraush/tinyasr](https://github.com/dkaraush/tinyasr) (tinylid), "
        "модель — [LifeAi-dev/tinyasr](https://huggingface.co/LifeAi-dev/tinyasr)."
    ),
    version=API_VERSION,
    lifespan=lifespan,
)
# CORS: с allow_origins=["*"] браузеры не принимают credentials — отключаем их.
_CORS_ORIGINS = [o.strip() for o in os.environ.get("CORS_ORIGINS", "*").split(",") if o.strip()] or ["*"]
app.add_middleware(
    CORSMiddleware,
    allow_origins=_CORS_ORIGINS,
    allow_credentials="*" not in _CORS_ORIGINS,
    allow_methods=["*"],
    allow_headers=["*"],
)
register_shield_exception_handlers(app)


@app.get("/", response_class=RedirectResponse, include_in_schema=False)
async def root():
    return "/docs"


@app.get("/health", response_model=AsrHealthResponse)
async def health():
    # liveness: пинг моста (hello). Зависший мост будет сброшен и перезапущен.
    alive = _bridge is not None and _bridge.ping()
    return AsrHealthResponse(
        status="ok" if alive else "error",
        api_version=API_VERSION,
        engine=ENGINE,
        model=MODEL_NAME,
    )


@app.get("/v1/languages")
async def list_languages():
    rows = [
        {"code": base_code(c), "name": display_name(c), "engine_code": c, "script_variant": c != base_code(c)}
        for c in _model_langs
    ]
    return {"engine": ENGINE, "model": MODEL_NAME, "languages": rows, "count": len(rows)}


@app.post("/v1/audio/language-detection", response_model=AsrLanguageDetectionResponse)
async def detect_language(
    request: Request,
    file: UploadFile = File(..., description="Аудиофайл (WAV, MP3, OGG, M4A и др.)"),
    encode: bool = Form(default=True, description="Перекодировать через ffmpeg (false — raw float32le mono 16 kHz)"),
    candidates: Optional[str] = Form(
        default=None,
        description=(
            "Расширение: ограничить набор языков через запятую (например 'ru,uz,en'), "
            "как клавиатурные языки пользователя в Telegram"
        ),
    ),
):
    raw = await read_upload_limited(file, max_upload_bytes(), request)
    if len(raw) < 256:
        return _none_response("empty_or_too_short_file")

    cand = (candidates or "").strip()
    known = {c.lower() for c in _model_langs}
    cand_codes = [c.strip() for c in cand.split(",") if c.strip()]
    unknown = [c for c in cand_codes if base_code(c) not in {base_code(k) for k in known}]
    if unknown:
        raise HTTPException(
            status_code=400,
            detail="неизвестные языки в candidates: %s (доступны: %s)"
            % (", ".join(unknown), ", ".join(sorted(_model_langs))),
        )

    if _bridge is None or _sem is None:
        raise HTTPException(status_code=503, detail="движок не инициализирован")

    tmp_path: Optional[str] = None
    elapsed = 0.0
    try:
        # Декодирование и инференс — в executor под семафором: event loop свободен,
        # число временных файлов в tmpfs ограничено MAX_PARALLEL.
        async with _sem:
            loop = asyncio.get_running_loop()
            try:
                tmp_path, samples = await loop.run_in_executor(
                    None, lambda: decode_to_raw_file(raw, MAX_AUDIO_SECONDS, encode=encode)
                )
            except Exception as e:
                mode = "ffmpeg" if encode else "raw float32le mono 16 kHz"
                raise HTTPException(status_code=400, detail=f"не удалось декодировать аудио ({mode}): {e}") from e
            raw = b""
            if samples == 0:
                raise HTTPException(
                    status_code=400,
                    detail="ffmpeg декодировал 0 сэмплов: формат не поддерживается или файл повреждён",
                )
            if samples < 3200:  # 0.2 с
                return _none_response("insufficient_samples_after_decode")

            t0 = time.perf_counter()
            try:
                result = await loop.run_in_executor(
                    None,
                    lambda: _bridge.detect(tmp_path, ",".join(cand_codes), 10),  # type: ignore[union-attr]
                )
            except BridgeError as e:
                raise HTTPException(status_code=500, detail=f"ошибка движка tinylid: {e}") from e
            elapsed = time.perf_counter() - t0
    finally:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.unlink(tmp_path)
            except OSError:
                pass

    top_raw = list(result.get("top") or [])
    if not top_raw:
        return _none_response("no_probabilities")

    top5 = [
        {
            "code": base_code(str(item["code"])),
            "name": display_name(str(item["code"])),
            "engine_code": str(item["code"]),
            "confidence": round(float(item["p"]), 6),
        }
        for item in top_raw[:5]
    ]

    best = top_raw[0]
    engine_code = str(best["code"])
    if engine_code == "other":
        return _none_response("no_supported_language", top5)

    return AsrLanguageDetectionResponse(
        language=AsrLanguageInfo(
            code=base_code(engine_code),
            confidence=float(best["p"]),
            source="detected",
        ),
        meta=AsrMeta(
            engine=ENGINE,
            model=MODEL_NAME,
            inference_seconds=round(elapsed, 3),
            extra={
                "name": display_name(engine_code),
                "engine_code": engine_code,
                "top5": top5,
                "candidates": cand_codes or None,
                "model_languages": len(_model_langs),
                "audio_seconds": round(samples / 16000.0, 3),
                "runtime": "CPU (INT4, single thread)",
            },
        ),
    )


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("main:app", host="0.0.0.0", port=_env_int("PORT", 8012), reload=False)
