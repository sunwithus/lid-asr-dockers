# -*- coding: utf-8 -*-
"""
NLLB-200 + GlotLID — HTTP API перевода текста (Shield-style).
Text LID (GlotLID v3) с порогом confidence; при низком пороге — язык из ASR (source_language).
Swagger offline: /docs
"""

from __future__ import annotations

import asyncio
import logging
import os
import time
from contextlib import asynccontextmanager

import uvicorn
from fastapi import HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import RedirectResponse
from fastapi_offline import FastAPIOffline as FastAPI

from language_map import (
    DEFAULT_TARGET_NLLB,
    iso_to_nllb,
    list_supported_iso,
    list_supported_nllb,
    nllb_language_count,
    nllb_to_iso,
    resolve_target_nllb,
)
from lid_engine import GlotLidEngine
from nllb_engine import NllbEngine
from schema import (
    API_VERSION,
    HealthResponse,
    LanguageInfo,
    LanguagesResponse,
    LidOnlyResponse,
    LidRequest,
    TranslateMeta,
    TranslateRequest,
    TranslateResponse,
)

logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"))
log = logging.getLogger("main")

_lid: GlotLidEngine | None = None
_nllb: NllbEngine | None = None
_infer_sem: asyncio.Semaphore | None = None


def _lid_threshold() -> float:
    return float(os.environ.get("LID_ACCEPT_THRESHOLD", "0.55"))


def _lid_min_chars() -> int:
    return max(0, int(os.environ.get("LID_MIN_CHARS", "8")))


def _lid_min_chars_cjk() -> int:
    return max(0, int(os.environ.get("LID_MIN_CHARS_CJK", "4")))


def _significant_len(text: str) -> tuple[int, bool]:
    n = 0
    cjk = False
    for ch in text or "":
        if ch.isalnum():
            n += 1
            o = ord(ch)
            if (
                0x3040 <= o <= 0x30FF
                or 0x3400 <= o <= 0x9FFF
                or 0xAC00 <= o <= 0xD7AF
            ):
                cjk = True
    return n, cjk


def _lid_trustworthy(text: str, confidence: float, nllb_code: str | None) -> bool:
    if not nllb_code:
        return False
    n, cjk = _significant_len(text)
    need = _lid_min_chars_cjk() if cjk else _lid_min_chars()
    if n < need:
        return False
    return confidence >= _lid_threshold()


@asynccontextmanager
async def lifespan(app: FastAPI):
    global _lid, _nllb, _infer_sem
    mx = max(1, int(os.environ.get("MAX_PARALLEL", "1")))
    _infer_sem = asyncio.Semaphore(mx)
    log.info(
        "MAX_PARALLEL=%s LID_ACCEPT_THRESHOLD=%s LID_MIN_CHARS=%s",
        mx,
        _lid_threshold(),
        _lid_min_chars(),
    )

    _lid = GlotLidEngine()
    _lid.load_models()
    _nllb = NllbEngine()
    _nllb.load_models()
    yield
    _lid = None
    _nllb = None
    _infer_sem = None


app = FastAPI(
    title="NLLB-200 Translate + GlotLID",
    description=(
        "## Главное\n"
        "- **Перевод текста:** `POST /v1/text/translations` → в ответе поле **`text`** (строка перевода).\n"
        "- **Только язык (без перевода):** `POST /v1/text/language-detection` → поля `language` / `nllb`, "
        "**строки перевода нет**.\n\n"
        "## Языки\n"
        "Модель **NLLB-200** поддерживает **~200 языков** (полный список в `GET /v1/languages` → `supported_nllb`).\n"
        "В запросе можно писать короткий ISO (`ky`, `uz`, `zh`) или код NLLB (`kir_Cyrl`).\n\n"
        "## Text LID\n"
        "GlotLID v3. Если confidence ниже порога или текст короткий — берётся `source_language` от ASR."
    ),
    version=API_VERSION,
    lifespan=lifespan,
    swagger_ui_parameters={"defaultModelsExpandDepth": -1},
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=os.environ.get("CORS_ORIGINS", "*").split(","),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/", include_in_schema=False)
async def root():
    return RedirectResponse(url="/docs")


@app.get(
    "/health",
    response_model=HealthResponse,
    tags=["Service"],
    summary="Health",
)
async def health():
    return HealthResponse(
        status="ok",
        api_version=API_VERSION,
        engine="NLLB-200",
        model=(_nllb.model_name if _nllb else "not_ready"),
        lid_engine="GlotLID",
        device=(_nllb.device if _nllb else "not_ready"),
    )


@app.get(
    "/v1/languages",
    response_model=LanguagesResponse,
    tags=["Service"],
    summary="Список языков (ISO + полный NLLB-200)",
    description=(
        "`supported_nllb` — полный список ~200 кодов модели. "
        "`supported_iso` — удобные короткие алиасы (en, ky, uz…)."
    ),
)
async def languages():
    return LanguagesResponse(
        count_nllb=nllb_language_count(),
        supported_iso=list_supported_iso(),
        supported_nllb=list_supported_nllb(),
        default_target_nllb=DEFAULT_TARGET_NLLB,
        lid_model="cis-lmu/glotlid",
        mt_model=_nllb.model_name if _nllb else None,
        lid_accept_threshold=_lid_threshold(),
    )


def _resolve_source(
    text: str,
    source_language: str | None,
    force_source_language: bool,
) -> tuple[LanguageInfo, str]:
    assert _lid is not None
    thr = _lid_threshold()
    lid = _lid.predict(text)

    if force_source_language:
        nllb = iso_to_nllb(source_language, text)
        if not nllb:
            raise HTTPException(
                422,
                f"force_source_language=true, но source_language не маппится в NLLB: {source_language!r}",
            )
        return (
            LanguageInfo(
                code=nllb_to_iso(nllb) or (source_language or "und"),
                confidence=1.0,
                source="provided",
            ),
            nllb,
        )

    if _lid_trustworthy(text, lid.confidence, lid.nllb_code):
        return (
            LanguageInfo(
                code=lid.iso_code,
                confidence=round(lid.confidence, 4),
                source="detected",
            ),
            lid.nllb_code,  # type: ignore[arg-type]
        )

    nllb = iso_to_nllb(source_language, text)
    if nllb:
        return (
            LanguageInfo(
                code=nllb_to_iso(nllb) or (source_language or "und"),
                confidence=round(lid.confidence, 4),
                source="provided",
            ),
            nllb,
        )

    if lid.nllb_code:
        return (
            LanguageInfo(
                code=lid.iso_code,
                confidence=round(lid.confidence, 4),
                source="fallback",
            ),
            lid.nllb_code,
        )

    # Последний шанс для UI/коротких фраз (hi → zxx): DEFAULT_SOURCE_LANGUAGE=en
    default_src = (os.environ.get("DEFAULT_SOURCE_LANGUAGE") or "").strip()
    nllb_default = iso_to_nllb(default_src, text) if default_src else None
    if nllb_default:
        return (
            LanguageInfo(
                code=nllb_to_iso(nllb_default) or default_src,
                confidence=round(lid.confidence, 4),
                source="fallback",
            ),
            nllb_default,
        )

    raise HTTPException(
        422,
        (
            f"Не удалось определить язык: LID confidence={lid.confidence:.3f} "
            f"< threshold={thr:.3f} (label={lid.glotlid_label!r}), "
            f"а source_language не задан/неизвестен ({source_language!r}). "
            "Передайте ISO-код от ASR в source_language "
            "или задайте DEFAULT_SOURCE_LANGUAGE (например en)."
        ),
    )


@app.post(
    "/v1/text/translations",
    response_model=TranslateResponse,
    tags=["1. Translate — перевод"],
    summary="★ ПЕРЕВОД текста → ответ.text",
    description=(
        "Переводит `text` на `target_language` (по умолчанию русский).\n\n"
        "**В ответе главное поле `text` — строка перевода.**\n\n"
        "Не путать с `/v1/text/language-detection` (там перевода нет)."
    ),
    response_description="JSON: text = перевод, language = инфо об исходном языке",
)
async def translate(body: TranslateRequest):
    if _lid is None or _nllb is None or _infer_sem is None:
        raise HTTPException(503, "Движок не инициализирован")

    text = (body.text or "").strip()
    if not text:
        raise HTTPException(400, "Пустой text")

    lang_info, src_nllb = _resolve_source(
        text, body.source_language, body.force_source_language
    )
    tgt_nllb = resolve_target_nllb(body.target_language)

    start = time.perf_counter()
    async with _infer_sem:
        loop = asyncio.get_running_loop()

        def _run() -> str:
            return _nllb.translate(text, src_nllb, tgt_nllb)

        translated = await loop.run_in_executor(None, _run)
    elapsed = time.perf_counter() - start

    return TranslateResponse(
        text=translated,
        language=lang_info,
        source_nllb=src_nllb,
        target_nllb=tgt_nllb,
        meta=TranslateMeta(
            engine="NLLB-200",
            model=_nllb.model_name,
            inference_seconds=round(elapsed, 3),
            extra={
                "lid_accept_threshold": _lid_threshold(),
                "device": _nllb.device,
                "force_source_language": body.force_source_language,
            },
        ),
    )


@app.post(
    "/v1/text/language-detection",
    response_model=LidOnlyResponse,
    tags=["2. Language detection — БЕЗ перевода"],
    summary="Только определить язык (перевода НЕТ)",
    description=(
        "Возвращает `language` и код NLLB. **Поля с переводом нет.**\n\n"
        "Для перевода используйте **`POST /v1/text/translations`** → смотрите `response.text`."
    ),
)
async def detect_text_language(body: LidRequest):
    if _lid is None or _infer_sem is None:
        raise HTTPException(503, "Движок не инициализирован")
    text = (body.text or "").strip()
    if not text:
        raise HTTPException(400, "Пустой text")

    start = time.perf_counter()
    async with _infer_sem:
        loop = asyncio.get_running_loop()
        lid = await loop.run_in_executor(None, lambda: _lid.predict(text))
    elapsed = time.perf_counter() - start

    thr = _lid_threshold()
    if _lid_trustworthy(text, lid.confidence, lid.nllb_code):
        lang = LanguageInfo(code=lid.iso_code, confidence=round(lid.confidence, 4), source="detected")
        nllb = lid.nllb_code
    else:
        nllb = iso_to_nllb(body.source_language, text) or lid.nllb_code
        if nllb and body.source_language and not _lid_trustworthy(
            text, lid.confidence, lid.nllb_code
        ):
            lang = LanguageInfo(
                code=nllb_to_iso(nllb) or lid.iso_code,
                confidence=round(lid.confidence, 4),
                source="provided",
            )
        else:
            lang = LanguageInfo(
                code=lid.iso_code,
                confidence=round(lid.confidence, 4),
                source="fallback" if lid.nllb_code else "detected",
            )

    return LidOnlyResponse(
        language=lang,
        nllb=nllb,
        meta=TranslateMeta(
            engine="NLLB-200",
            model=_nllb.model_name if _nllb else "",
            inference_seconds=round(elapsed, 3),
            extra={
                "glotlid_label": lid.glotlid_label,
                "lid_accept_threshold": thr,
                "lid_min_chars": _lid_min_chars(),
                "hint": "Это LID. Перевод: POST /v1/text/translations → поле text",
            },
        ),
    )


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8020"))
    uvicorn.run("main:app", host="0.0.0.0", port=port, reload=False)
