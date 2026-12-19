# -*- coding: utf-8 -*-
"""Ответы HTTP API переводчика (стиль Shield ASR/LID)."""

from __future__ import annotations

from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

API_VERSION = "1.0.0"


class LanguageInfo(BaseModel):
    code: str = Field(
        ...,
        description="Код языка ISO 639-1 (как Whisper), напр. ky, uz, zh, en",
        examples=["ky"],
    )
    confidence: float = Field(..., ge=0.0, le=1.0, description="Уверенность text LID (0..1)")
    source: Literal["detected", "provided", "fallback"] = Field(
        ...,
        description=(
            "detected — язык взят из text LID; "
            "provided — из source_language (ASR), т.к. LID ниже порога/текст короткий; "
            "fallback — внешний язык не передан, best-effort LID"
        ),
    )


class TranslateMeta(BaseModel):
    engine: str = "NLLB-200"
    model: str
    lid_engine: str = "GlotLID"
    lid_model: str = "cis-lmu/glotlid"
    inference_seconds: float = 0.0
    extra: dict[str, Any] = Field(default_factory=dict)


class HealthResponse(BaseModel):
    status: str = "ok"
    api_version: str = API_VERSION
    engine: str = "NLLB-200"
    model: str
    lid_engine: str = "GlotLID"
    device: str = "cpu"


class TranslateRequest(BaseModel):
    """Тело запроса на ПЕРЕВОД. Результат — поле text в ответе."""

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "text": "Саламатсызбы! Менин атым Айбек.",
                    "source_language": "ky",
                    "target_language": "ru",
                    "force_source_language": False,
                },
                {
                    "text": "Hello, how are you?",
                    "source_language": "en",
                    "target_language": "ru",
                    "force_source_language": False,
                },
            ]
        }
    )

    text: str = Field(
        ...,
        min_length=1,
        description="Исходный текст для перевода",
        examples=["Hello, how are you?"],
    )
    source_language: Optional[str] = Field(
        default=None,
        description=(
            "Язык источника: ISO (en, ky, uz…) или NLLB (eng_Latn, kir_Cyrl…). "
            "Обычно приходит от ASR. Используется, если text LID неуверен."
        ),
        examples=["en"],
    )
    target_language: str = Field(
        default="ru",
        description="Язык перевода: ISO или NLLB (по умолчанию ru → rus_Cyrl)",
        examples=["ru"],
    )
    force_source_language: bool = Field(
        default=False,
        description="true — игнорировать text LID, всегда брать source_language",
    )


class LidRequest(BaseModel):
    """Только определение языка. Перевода НЕТ — смотрите POST /v1/text/translations."""

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "text": "Саламатсызбы!",
                    "source_language": "ky",
                }
            ]
        }
    )

    text: str = Field(..., min_length=1, description="Текст для определения языка", examples=["Hello"])
    source_language: Optional[str] = Field(
        default=None,
        description="Запасной ISO/NLLB от ASR, если LID ниже порога",
        examples=["en"],
    )


class TranslateResponse(BaseModel):
    """Ответ перевода. Главное поле — text (строка перевода)."""

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "text": "Здравствуйте! Меня зовут Айбек.",
                    "language": {"code": "ky", "confidence": 0.99, "source": "detected"},
                    "source_nllb": "kir_Cyrl",
                    "target_nllb": "rus_Cyrl",
                    "meta": {
                        "engine": "NLLB-200",
                        "model": "facebook/nllb-200-distilled-600M",
                        "lid_engine": "GlotLID",
                        "lid_model": "cis-lmu/glotlid",
                        "inference_seconds": 0.12,
                        "extra": {},
                    },
                }
            ]
        }
    )

    text: str = Field(
        ...,
        description="★ ПЕРЕВЕДЁННЫЙ ТЕКСТ (строка). Это главный результат API.",
        examples=["Здравствуйте! Как дела?"],
    )
    language: LanguageInfo = Field(..., description="Какой язык источника использован")
    source_nllb: str = Field(..., description="Внутренний код NLLB источника", examples=["eng_Latn"])
    target_nllb: str = Field(..., description="Внутренний код NLLB цели", examples=["rus_Cyrl"])
    meta: TranslateMeta


class LidOnlyResponse(BaseModel):
    """Ответ LID. Перевода здесь нет — только language / nllb."""

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "language": {"code": "en", "confidence": 0.93, "source": "detected"},
                    "nllb": "eng_Latn",
                    "meta": {
                        "engine": "NLLB-200",
                        "model": "facebook/nllb-200-distilled-600M",
                        "lid_engine": "GlotLID",
                        "lid_model": "cis-lmu/glotlid",
                        "inference_seconds": 0.001,
                        "extra": {"glotlid_label": "eng_Latn"},
                    },
                }
            ]
        }
    )

    language: LanguageInfo
    nllb: Optional[str] = Field(default=None, description="Код NLLB источника (не перевод!)")
    meta: TranslateMeta


class LanguagesResponse(BaseModel):
    count_nllb: int = Field(..., description="Число языков NLLB-200 (~200)")
    supported_iso: list[str] = Field(
        ...,
        description="Удобные короткие коды (ISO/Whisper) для source_language / target_language",
    )
    supported_nllb: list[str] = Field(
        ...,
        description="Полный список кодов NLLB-200 (FLORES), напр. kir_Cyrl, uzn_Latn, zho_Hans",
    )
    default_target_nllb: str = "rus_Cyrl"
    lid_model: str = "cis-lmu/glotlid"
    mt_model: Optional[str] = None
    lid_accept_threshold: float = 0.55
    note: str = (
        "Модель переводит между любыми кодами из supported_nllb. "
        "В запросе можно писать ISO (ky) или NLLB (kir_Cyrl)."
    )
