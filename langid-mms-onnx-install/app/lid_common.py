# -*- coding: utf-8 -*-
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np

from language_map import whisper_from_iso639_3

MODEL_ID = "facebook/mms-lid-126"


@dataclass
class LidResult:
    language_code: str
    language_name: str
    confidence: float
    iso639_3: str
    top5: list[dict[str, Any]]


def softmax(logits: np.ndarray) -> np.ndarray:
    x = logits.astype(np.float64)
    x = x - x.max()
    e = np.exp(x)
    return (e / e.sum()).astype(np.float32)


def top5_from_probs(probs: np.ndarray, id2: dict[int, str]) -> list[dict[str, Any]]:
    idx = np.argsort(-probs)[:5]
    out = []
    for i in idx:
        lab = id2.get(int(i), str(int(i))).lower().strip()
        wc, nm, _ = whisper_from_iso639_3(lab)
        out.append({"iso639_3": lab, "code": wc, "name": nm, "confidence": float(probs[int(i)])})
    return out


def result_from_probs(probs: np.ndarray, id2: dict[int, str]) -> LidResult:
    best = int(probs.argmax())
    conf = float(probs[best])
    iso3 = str(id2.get(best, str(best))).lower().strip()
    code, name, _ = whisper_from_iso639_3(iso3)
    return LidResult(code, name, conf, iso3, top5_from_probs(probs, id2))
