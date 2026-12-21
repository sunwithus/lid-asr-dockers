"""
Shield ASR API — общая схема ответа для всех self-hosted ASR-контейнеров.
Копируйте этот файл в app/shield_asr_schema.py каждого docker-пакета.
"""
from __future__ import annotations

from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field

API_VERSION = "1.1.0"
TRANSCRIPTIONS_PATH = "/v1/audio/transcriptions"
TRANSCRIPTIONS_STREAM_PATH = "/v1/audio/transcriptions/stream"
LANGUAGE_DETECTION_PATH = "/v1/audio/language-detection"


class AsrLanguageInfo(BaseModel):
    code: str = Field(description="ISO 639-1/639-3 или engine-specific код")
    confidence: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    source: Literal["detected", "requested", "model", "unknown"] = "unknown"


class AsrSegment(BaseModel):
    start: float
    end: float
    text: str


class AsrWord(BaseModel):
    start: float
    end: float
    word: str


class AsrMeta(BaseModel):
    engine: str
    model: Optional[str] = None
    inference_seconds: Optional[float] = None
    extra: Optional[Dict[str, Any]] = None


class AsrTranscriptionResponse(BaseModel):
    text: str
    language: Optional[AsrLanguageInfo] = None
    duration_seconds: Optional[float] = None
    segments: Optional[List[AsrSegment]] = None
    words: Optional[List[AsrWord]] = None
    meta: AsrMeta


class AsrLanguageDetectionResponse(BaseModel):
    language: AsrLanguageInfo
    meta: AsrMeta


class AsrErrorBody(BaseModel):
    code: str
    message: str


class AsrErrorResponse(BaseModel):
    error: AsrErrorBody


class AsrHealthResponse(BaseModel):
    status: Literal["ok", "degraded", "error"] = "ok"
    api_version: str = API_VERSION
    engine: str
    model: Optional[str] = None
