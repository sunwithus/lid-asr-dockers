# -*- coding: utf-8 -*-
"""Shield ASR API — tinyasr (INT4 Zipformer2/TDT, CPU, пунктуация и таймкоды слов)."""

from __future__ import annotations

import asyncio
import logging
import os
import re
import shutil
import time
from contextlib import asynccontextmanager
from typing import Optional

from fastapi import File, Form, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import RedirectResponse
from fastapi_offline import FastAPIOffline as FastAPI

from audio_io import decode_to_raw_file
from bridge import BridgeError, TinyAsrBridge
from http_io import max_upload_bytes, read_upload_limited
from langs import ENGINE, base_code, display_name, resolve_request
from shield_asr_schema import (
    API_VERSION,
    AsrHealthResponse,
    AsrLanguageInfo,
    AsrMeta,
    AsrSegment,
    AsrTranscriptionResponse,
    AsrWord,
)
from shield_errors import register_shield_exception_handlers

logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"))
log = logging.getLogger("shield-asr-tinyasr")

MODEL_ID = "main"


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, str(default)))
    except ValueError:
        return default


MODEL_PATH = os.environ.get("ASR_MODEL_PATH", "/models/uz.tzf")
MODEL_NAME = os.environ.get("ASR_MODEL_NAME") or os.path.splitext(os.path.basename(MODEL_PATH))[0]
THREADS = _env_int("ASR_THREADS", 0) or min(4, os.cpu_count() or 1)
BEAM = _env_int("ASR_BEAM", 4)
MAX_AUDIO_SECONDS = _env_int("MAX_AUDIO_SECONDS", 600)
MAX_PARALLEL = max(1, _env_int("MAX_PARALLEL", 1))
DEFAULT_LANGS = os.environ.get("ASR_DEFAULT_LANGS", "").strip()

_bridge: Optional[TinyAsrBridge] = None
_model_langs: list[str] = []
_format_version = 9
_sem: Optional[asyncio.Semaphore] = None


def _bridge_binary() -> str:
    explicit = os.environ.get("TINYASR_BRIDGE_PATH", "").strip()
    if explicit:
        return explicit
    found = shutil.which("tinyshield-asr-bridge")
    if found:
        return found
    for cand in ("/usr/local/bin/tinyshield-asr-bridge", "/app/bin/tinyshield-asr-bridge"):
        if os.path.exists(cand):
            return cand
    return "tinyshield-asr-bridge"


def _text_of(words: list[dict]) -> str:
    out: list[str] = []
    for w in words:
        if out and not w.get("join") and not out[-1].endswith("\n"):
            out.append(" ")
        out.append(str(w.get("text", "")))
    return "".join(out)


_SENT_END = re.compile(r"[.!?…。！？]\s*$")
_TRAIL = "\"'»”’)]}，,;:"


def _segments(words: list[dict]) -> list[AsrSegment]:
    segs: list[AsrSegment] = []
    cur: list[dict] = []

    def flush() -> None:
        if not cur:
            return
        text = _text_of(cur).replace("\n", " ").strip()
        if text:
            segs.append(AsrSegment(start=float(cur[0]["start"]), end=float(cur[-1]["end"]), text=text))
        cur.clear()

    for w in words:
        text = str(w.get("text", ""))
        if not text.strip():
            # tinypar: "\n" / "\n\n" — граница абзаца, не слово
            flush()
            continue
        cur.append(w)
        if _SENT_END.search(text.rstrip().rstrip(_TRAIL)):
            flush()
    flush()
    return segs


def _language(raw: str, requested: bool) -> AsrLanguageInfo:
    code = base_code(raw) if raw else "unknown"
    return AsrLanguageInfo(
        code=code,
        confidence=None,
        source="requested" if requested else "model",
    )


@asynccontextmanager
async def lifespan(app: FastAPI):
    global _bridge, _model_langs, _format_version, _sem
    _sem = asyncio.Semaphore(MAX_PARALLEL)
    if not os.path.exists(MODEL_PATH):
        raise RuntimeError(f"модель не найдена: {MODEL_PATH}")
    _bridge = TinyAsrBridge(_bridge_binary())
    info = _bridge.call(["hello"])
    _model_langs = _bridge.load(MODEL_ID, MODEL_PATH, THREADS)
    log.info(
        "Модель %s (%s): языки %s, потоки %s, beam %s, protocol %s",
        MODEL_NAME,
        MODEL_PATH,
        ", ".join(_model_langs),
        THREADS,
        BEAM,
        info.get("protocol"),
    )
    yield
    if _bridge is not None:
        _bridge.close()
    _bridge = None
    _sem = None


app = FastAPI(
    title="Shield ASR API — tinyasr",
    description=(
        "Распознавание речи моделями **tinyasr** (Telegram): INT4 Zipformer2/TDT, CPU, "
        "пунктуация, капитализация, абзацы и таймкоды слов. Эталон — "
        "[dkaraush/tinyasr](https://github.com/dkaraush/tinyasr), модели — "
        "[LifeAi-dev/tinyasr](https://huggingface.co/LifeAi-dev/tinyasr)."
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
    # liveness: пинг моста (hello). Если мост завис — ping сбросит его и вернёт False;
    # если мост занят распознаванием — считаем живым, чтобы не мешать работе.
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


@app.post("/v1/audio/transcriptions/stream")
async def transcriptions_stream():
    raise HTTPException(
        status_code=501,
        detail=(
            "Потоковая транскрибация (SSE) не поддерживается: tinyasr в этом образе работает "
            "по offline-контракту POST /v1/audio/transcriptions"
        ),
    )


@app.post("/v1/audio/transcriptions", response_model=AsrTranscriptionResponse)
async def transcriptions(
    request: Request,
    file: Optional[UploadFile] = File(default=None, description="Аудиофайл (WAV, MP3, OGG, M4A и др.)"),
    audio_file: Optional[UploadFile] = File(default=None, description="Алиас поля file"),
    language: str = Form(default="auto", description="Код языка (ru, uz, uz-Cyrl, ...) или auto"),
    task: str = Form(default="transcribe", description="transcribe (translate не поддерживается)"),
    word_timestamps: bool = Form(default=False, description="Добавить массив words с таймкодами"),
    vad_filter: bool = Form(default=True, description="Silero VAD: в tinyasr встроен и активен всегда"),
    encode: bool = Form(default=True, description="Перекодировать через ffmpeg (false — raw float32le mono 16 kHz)"),
    vad_parameters: Optional[str] = Form(default=None, description="Не используется: VAD встроен в tinyasr"),
    segmentation: str = Form(default="auto", description="Не используется: tinyasr сам режет по паузам/end-of-turn"),
):
    upload = file or audio_file
    if upload is None:
        raise HTTPException(status_code=400, detail="поле 'file' (или алиас 'audio_file') обязательно")

    task_norm = (task or "transcribe").strip().lower()
    if task_norm not in ("transcribe",):
        raise HTTPException(
            status_code=501,
            detail=f"task='{task}' не поддерживается: tinyasr не переводит речь, только распознаёт",
        )

    if _bridge is None or _sem is None:
        raise HTTPException(status_code=503, detail="движок не инициализирован")

    model_langs = list(_model_langs)
    hint = (language or "auto").strip()
    try:
        langs, matched = resolve_request(hint, model_langs)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    if not matched and DEFAULT_LANGS:
        try:
            langs, matched = resolve_request(DEFAULT_LANGS, model_langs)
        except ValueError:
            pass
    langs_csv = ",".join(langs)

    raw = await read_upload_limited(upload, max_upload_bytes(), request)
    if len(raw) < 128:
        raise HTTPException(status_code=400, detail="пустой или слишком короткий аудиофайл")

    tmp_path: Optional[str] = None
    elapsed = 0.0
    try:
        # Декодирование и инференс — в executor под тем же семафором: event loop
        # не блокируется (ffmpeg больше не «вешает» /health), а число одновременных
        # временных файлов в tmpfs ограничено MAX_PARALLEL.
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
            if samples < 1600:
                raise HTTPException(status_code=400, detail="аудио короче 0.1 с — распознавать нечего")

            t0 = time.perf_counter()
            try:
                result = await loop.run_in_executor(
                    None,
                    lambda: _bridge.transcribe(MODEL_ID, tmp_path, langs_csv, BEAM),  # type: ignore[union-attr]
                )
            except BridgeError as e:
                raise HTTPException(status_code=500, detail=f"ошибка движка tinyasr: {e}") from e
            elapsed = time.perf_counter() - t0
    finally:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.unlink(tmp_path)
            except OSError:
                pass

    words_raw = list(result.get("words") or [])
    text = _text_of(words_raw)
    segments = _segments(words_raw)
    words_out = [
        AsrWord(start=float(w["start"]), end=float(w["end"]), word=str(w["text"]))
        for w in words_raw
        if str(w.get("text", "")).strip()
    ]

    model_lang = str(result.get("lang") or "")
    duration = float(result.get("duration") or 0.0)
    if samples:
        duration = samples / 16000.0

    return AsrTranscriptionResponse(
        text=text,
        language=_language(model_lang, matched),
        duration_seconds=round(duration, 3),
        segments=segments or None,
        words=(words_out or None) if word_timestamps else None,
        meta=AsrMeta(
            engine=ENGINE,
            model=MODEL_NAME,
            inference_seconds=round(elapsed, 3),
            extra={
                "model_lang": model_lang,
                "model_languages": model_langs,
                "requested_language": hint,
                "resolution": "requested" if matched else "auto",
                "beam": BEAM,
                "threads": THREADS,
                "vad": "silero (built-in, always on)",
                "tinypar": True,
                "audio_seconds": round(duration, 3),
                "runtime": "CPU (INT4)",
                "format_version": _format_version,
            },
        ),
    )


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("main:app", host="0.0.0.0", port=_env_int("PORT", 9004), reload=False)
