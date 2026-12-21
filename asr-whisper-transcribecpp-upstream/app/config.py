# -*- coding: utf-8 -*-
"""Настройки Shield Whisper на transcribe.cpp."""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any


def _bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() not in ("0", "false", "off", "no")


def _int(name: str, default: int, minimum: int = 0) -> int:
    value = int(os.getenv(name, str(default)))
    if value < minimum:
        raise ValueError(f"{name} must be >= {minimum}")
    return value


def _float(name: str, default: float, minimum: float = 0.0) -> float:
    value = float(os.getenv(name, str(default)))
    if value < minimum:
        raise ValueError(f"{name} must be >= {minimum}")
    return value


def _json_object(name: str) -> dict[str, Any]:
    raw = os.getenv(name, "").strip()
    if not raw:
        return {}
    value = json.loads(raw)
    if not isinstance(value, dict):
        raise ValueError(f"{name} must be a JSON object")
    return value


def _requested_backend() -> str:
    """AC_BACKEND=cuda|cpu|auto. Legacy ASR_BACKEND=cuda|cpu is still accepted."""
    backend = os.getenv("AC_BACKEND", "").strip().lower()
    if not backend:
        legacy = os.getenv("ASR_BACKEND", "").strip().lower()
        backend = legacy if legacy in ("cuda", "cpu") else "auto"
    if backend == "gpu":
        backend = "cuda"
    if backend not in ("cuda", "cpu", "auto"):
        raise ValueError(f"Invalid AC_BACKEND: {backend!r}. Choose 'cuda', 'cpu', or 'auto'.")
    return backend


class Settings:
    PORT = _int("PORT", 8000, 1)
    MODEL_PATH = os.getenv(
        "ASR_MODEL_PATH",
        "/models/whisper-large-v3-turbo-Q8_0-v0.6.0.gguf",
    )
    MODEL_NAME = os.getenv("ASR_MODEL_NAME", "whisper-large-v3-turbo-Q8_0")
    BACKEND = _requested_backend()
    THREADS = _int("ASR_THREADS", 8, 1)
    VAD_THREADS = _int("ASR_VAD_THREADS", 2, 1)
    KV_TYPE = os.getenv("ASR_KV_TYPE", "f16").strip().lower()
    VAD_BACKEND = os.getenv("ASR_VAD_BACKEND", "auto").strip().lower()
    VAD_ONNX_PATH = os.getenv("ASR_VAD_ONNX_PATH", "/opt/shield/vad/silero_vad_v6.onnx")
    VAD_PATH = os.getenv("ASR_VAD_PATH", "/opt/shield/vad/silero-vad-v6.2-F32.gguf")
    VAD_DEFAULT = _bool("ASR_VAD_DEFAULT", True)

    CHUNK_SECONDS = _float("ASR_CHUNK_SECONDS", 30.0, 1.0)
    MAX_UPLOAD_MB = _float("ASR_MAX_UPLOAD_MB", 256.0, 1.0)
    MAX_AUDIO_SECONDS = _float("ASR_MAX_AUDIO_SECONDS", 7200.0, 1.0)
    DECODE_TIMEOUT_SEC = _float("ASR_DECODE_TIMEOUT_SEC", 120.0, 1.0)
    QUEUE_TIMEOUT_SEC = _float("ASR_QUEUE_TIMEOUT_SEC", 120.0, 1.0)
    INFER_TIMEOUT_SEC = _float("ASR_INFER_TIMEOUT_SEC", 3600.0, 1.0)
    CANCEL_GRACE_SEC = _float("ASR_CANCEL_GRACE_SEC", 10.0, 1.0)
    TMP_DIR = os.getenv("ASR_TMP_DIR", "/tmp")

    CONDITION_ON_PREV = _bool("ASR_CONDITION_ON_PREV", False)
    TEMPERATURE = _float("ASR_TEMPERATURE", 0.0, 0.0)
    TEMPERATURE_INC = _float("ASR_TEMPERATURE_INC", 0.2, 0.0)
    COMPRESSION_RATIO_THOLD = _float("ASR_COMPRESSION_RATIO_THOLD", 2.4, 0.0)
    LOGPROB_THOLD = float(os.getenv("ASR_LOGPROB_THOLD", "-1.0"))
    NO_SPEECH_THOLD = _float("ASR_NO_SPEECH_THOLD", 0.6, 0.0)

    # Профиль Silero VAD для пения: низкий порог ловит тихие вокальные строки,
    # которые порог 0.5 пропускал, а короткие паузы режут длинные участки на
    # фразы, чтобы окна Whisper не обрывали строку посередине.
    VAD_PARAMETERS: dict[str, Any] = {
        "threshold": 0.2,
        "neg_threshold": None,
        "min_speech_duration_ms": 250,
        "max_speech_duration_s": min(CHUNK_SECONDS, 15.0),
        "min_silence_duration_ms": 1000,
        "speech_pad_ms": 800,
    }
    VAD_PARAMETERS.update(_json_object("ASR_VAD_PARAMETERS"))
    # Участок с низким порогом сохраняется, только если внутри него есть хотя бы
    # один кадр Silero с уверенной речью >= этого значения. Так музыкальный
    # проигрыш (интро/аутро) не попадает в Whisper и не даёт галлюцинаций.
    VAD_CONFIRM_THRESHOLD = _float("ASR_VAD_CONFIRM_THRESHOLD", 0.5, 0.0)

    STATIC_DIR = os.getenv(
        "ASR_STATIC_DIR",
        str(Path(__file__).resolve().parent.parent / "static"),
    )

    @classmethod
    def validate(cls) -> None:
        if cls.BACKEND not in ("cpu", "cuda", "auto"):
            raise ValueError("AC_BACKEND must be cuda, cpu or auto")
        if cls.VAD_BACKEND not in ("auto", "onnx", "native"):
            raise ValueError("ASR_VAD_BACKEND must be auto, onnx or native")
        if cls.KV_TYPE not in ("auto", "f16", "f32"):
            raise ValueError("ASR_KV_TYPE must be auto, f16 or f32")
        if cls.CHUNK_SECONDS > 30.0:
            raise ValueError("ASR_CHUNK_SECONDS must be <= 30 for Whisper windows")
        if not 0.0 <= cls.NO_SPEECH_THOLD <= 1.0:
            raise ValueError("ASR_NO_SPEECH_THOLD must be in [0, 1]")


Settings.validate()
