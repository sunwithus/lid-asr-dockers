"""Shield ASR API routes for whisper-asr-webservice."""
from __future__ import annotations

import asyncio
import json
import logging
import time
from dataclasses import asdict
from io import BytesIO
from typing import Optional

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from app.config import CONFIG, ENGINE_NAME
from app.shield_errors import shield_error_response
from app.shield_asr_schema import (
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
from app.utils import load_audio
from app.whisper_languages import LANGUAGES as WHISPER_LANGUAGES

logger = logging.getLogger("shield-asr-api")

router = APIRouter()


def _resolve_upload(file: Optional[UploadFile], audio_file: Optional[UploadFile]) -> UploadFile:
    upload = file or audio_file
    if upload is None:
        raise HTTPException(status_code=400, detail="field 'file' (or alias 'audio_file') is required")
    return upload


# faster-whisper VadOptions (Silero VAD v6) — значения по умолчанию для API/Swagger.
_VAD_PARAMETERS_BUILTIN: dict = {
    "threshold": 0.25,
    "neg_threshold": 0.05,
    "min_speech_duration_ms": 200,
    "max_speech_duration_s": 300,
    "min_silence_duration_ms": 300,
    "speech_pad_ms": 400,
}


_FASTER_WHISPER_VAD_KEYS = frozenset(
    {
        "threshold",
        "neg_threshold",
        "min_speech_duration_ms",
        "max_speech_duration_s",
        "min_silence_duration_ms",
        "speech_pad_ms",
    }
)


def _default_vad_parameters_json() -> str:
    """JSON для Swagger: builtin defaults + env VAD_PARAMETERS (если задан)."""
    merged = dict(_VAD_PARAMETERS_BUILTIN)
    if CONFIG.VAD_PARAMETERS:
        merged.update(CONFIG.VAD_PARAMETERS)
    return json.dumps(merged, indent=2, ensure_ascii=False)


def _normalize_vad_keys(data: dict) -> dict:
    """Приводит onset/offset (новые имена) к threshold/neg_threshold для faster-whisper 1.1.x."""
    out = dict(data)
    if "onset" in out and "threshold" not in out:
        out["threshold"] = out.pop("onset")
    if "offset" in out and "neg_threshold" not in out:
        out["neg_threshold"] = out.pop("offset")
    out.pop("onset", None)
    out.pop("offset", None)
    return {k: v for k, v in out.items() if k in _FASTER_WHISPER_VAD_KEYS}


def _prepare_vad_parameters(data: Optional[dict]) -> Optional[dict]:
    if not data:
        return None
    normalized = _normalize_vad_keys(data)
    # null в JSON → дефолт VadOptions (neg_threshold, max_speech_duration_s)
    return {k: v for k, v in normalized.items() if v is not None} or None


_VAD_PARAMETERS_FORM_DESCRIPTION = (
    "JSON-объект параметров Silero VAD v6 (faster-whisper `VadOptions`). "
    "**Используется только при `vad_filter=true`.**\n\n"
    "**Порядок слияния:** env `VAD_PARAMETERS` → это поле (переопределяет ключи).\n\n"
    "**Поля (можно опустить — останется значение по умолчанию):**\n"
    "- `threshold` (float 0–1) — порог начала речи (по умолчанию **0.25**); алиас: `onset`.\n"
    "- `neg_threshold` (float 0–1 или `null`) — порог конца речи; алиас: `offset`. "
    "При `null` библиотека использует `max(threshold - 0.15, 0.01)`.\n"
    "- `min_speech_duration_ms` (int) — минимальная длительность сегмента речи, мс (по умолчанию **200**).\n"
    "- `max_speech_duration_s` (float или `null`) — макс. длина сегмента, с; `null` = без лимита (`inf`).\n"
    "- `min_silence_duration_ms` (int) — мин. пауза между сегментами, мс (по умолчанию **300**).\n"
    "- `speech_pad_ms` (int) — отступ вокруг речи, мс (по умолчанию **400**).\n\n"
    "**Пример (значения по умолчанию):**\n"
    "```json\n"
    + _default_vad_parameters_json()
    + "\n```"
)


def _lang_source(requested: Optional[str], detected: Optional[str]) -> str:
    if requested and requested not in ("auto", ""):
        return "requested"
    if detected:
        return "detected"
    return "unknown"


def _map_whisper_result(
    result: dict,
    *,
    engine: str,
    model: str,
    inference_seconds: float,
    requested_language: Optional[str],
    language_probability: Optional[float] = None,
    duration_seconds: Optional[float] = None,
    extra: Optional[dict] = None,
) -> AsrTranscriptionResponse:
    lang_code = result.get("language") or "unknown"
    source = _lang_source(requested_language, lang_code if lang_code != "unknown" else None)

    segments: list[AsrSegment] = []
    words: list[AsrWord] = []
    for seg in result.get("segments") or []:
        if hasattr(seg, "start"):
            seg_d = asdict(seg) if hasattr(seg, "__dataclass_fields__") else seg
        else:
            seg_d = seg
        segments.append(
            AsrSegment(
                start=float(seg_d.get("start", 0)),
                end=float(seg_d.get("end", 0)),
                text=str(seg_d.get("text", "")).strip(),
            )
        )
        for w in seg_d.get("words") or []:
            if isinstance(w, dict):
                words.append(
                    AsrWord(
                        start=float(w.get("start", 0)),
                        end=float(w.get("end", 0)),
                        word=str(w.get("word", w.get("text", ""))),
                    )
                )

    conf = language_probability

    return AsrTranscriptionResponse(
        text=(result.get("text") or "").strip(),
        language=AsrLanguageInfo(code=str(lang_code), confidence=conf, source=source),
        duration_seconds=duration_seconds,
        segments=segments or None,
        words=words or None,
        meta=AsrMeta(
            engine=engine,
            model=model,
            inference_seconds=round(inference_seconds, 3),
            extra=extra,
        ),
    )


def _transcribe_internal(
    asr_model,
    audio_bytes: bytes,
    *,
    encode: bool,
    task: Optional[str],
    language: Optional[str],
    initial_prompt: Optional[str],
    vad_filter: bool,
    word_timestamps: bool,
    vad_parameters: Optional[dict],
) -> tuple[dict, float, Optional[float], Optional[float]]:
    t0 = time.perf_counter()
    audio = load_audio(BytesIO(audio_bytes), encode)
    duration = len(audio) / float(CONFIG.SAMPLE_RATE)

    lang = None if not language or language.strip().lower() in ("auto", "") else language.strip()

    stream = asr_model.transcribe(
        audio,
        task or "transcribe",
        lang,
        initial_prompt,
        vad_filter,
        word_timestamps,
        None,
        "json",
        vad_parameters=vad_parameters,
    )
    raw = stream.read()
    if isinstance(raw, bytes):
        raw = raw.decode("utf-8")
    result = json.loads(raw)
    elapsed = time.perf_counter() - t0

    return result, elapsed, duration, None


def _detect_language_internal(asr_model, audio_bytes: bytes, *, encode: bool) -> tuple[str, float]:
    audio = load_audio(BytesIO(audio_bytes), encode)
    return asr_model.language_detection(audio)


def register_shield_routes(app, asr_model, *, parse_vad_json, merge_vad_parameters):
    """Подключает Shield ASR API к существующему FastAPI app."""

    @router.get("/health", response_model=AsrHealthResponse)
    async def health():
        return AsrHealthResponse(
            status="ok",
            api_version=API_VERSION,
            engine=ENGINE_NAME,
            model=CONFIG.MODEL_NAME,
        )

    @router.post(TRANSCRIPTIONS_STREAM_PATH, include_in_schema=True)
    async def transcribe_stream():
        return shield_error_response(
            501,
            "not_supported",
            "streaming is not supported by faster-whisper; use POST /v1/audio/transcriptions",
        )

    @router.post("/v1/audio/transcriptions", response_model=AsrTranscriptionResponse)
    async def transcribe(
        file: Optional[UploadFile] = File(default=None, description="Аудиофайл (WAV, MP3, OGG и др.)"),
        audio_file: Optional[UploadFile] = File(
            default=None,
            description="Алиас поля file (Shield ASR API)",
        ),
        language: Optional[str] = Form(default=None),
        task: Optional[str] = Form(default="transcribe"),
        word_timestamps: bool = Form(default=False),
        vad_filter: bool = Form(default=False),
        encode: bool = Form(
            default=True,
            description="Перекодировать через ffmpeg перед распознаванием (false ≈ skip_ffmpeg)",
        ),
        initial_prompt: Optional[str] = Form(default=None),
        vad_parameters: Optional[str] = Form(
            default=_default_vad_parameters_json(),
            description=_VAD_PARAMETERS_FORM_DESCRIPTION,
        ),
    ):
        vad_params = None
        if vad_filter:
            vad_from_json = parse_vad_json(vad_parameters, "vad_parameters")
            vad_params = _prepare_vad_parameters(merge_vad_parameters(vad_from_json))

        upload = _resolve_upload(file, audio_file)
        audio_bytes = await upload.read()
        try:
            result, elapsed, duration, _ = await asyncio.to_thread(
                _transcribe_internal,
                asr_model,
                audio_bytes,
                encode=encode,
                task=task,
                language=language,
                initial_prompt=initial_prompt,
                vad_filter=vad_filter,
                word_timestamps=word_timestamps,
                vad_parameters=vad_params,
            )
        except Exception as e:
            logger.exception("Shield ASR transcribe failed")
            raise HTTPException(500, detail=str(e)) from e

        return _map_whisper_result(
            result,
            engine=ENGINE_NAME,
            model=CONFIG.MODEL_NAME,
            inference_seconds=elapsed,
            requested_language=language,
            duration_seconds=duration,
            extra={"task": task or "transcribe", "encode": encode, "vad_filter": vad_filter},
        )

    @router.post("/v1/audio/language-detection", response_model=AsrLanguageDetectionResponse)
    async def detect_language(
        file: Optional[UploadFile] = File(default=None, description="Аудиофайл"),
        audio_file: Optional[UploadFile] = File(default=None, description="Алиас file"),
        encode: bool = Form(default=True),
    ):
        upload = _resolve_upload(file, audio_file)
        audio_bytes = await upload.read()
        try:
            code, confidence = await asyncio.to_thread(
                _detect_language_internal,
                asr_model,
                audio_bytes,
                encode=encode,
            )
        except Exception as e:
            logger.exception("Shield ASR language-detection failed")
            raise HTTPException(500, detail=str(e)) from e
        name = WHISPER_LANGUAGES.get(code, code)
        return AsrLanguageDetectionResponse(
            language=AsrLanguageInfo(code=code, confidence=confidence, source="detected"),
            meta=AsrMeta(engine=ENGINE_NAME, model=CONFIG.MODEL_NAME, extra={"name": name}),
        )

    app.include_router(router)
