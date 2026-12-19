# -*- coding: utf-8 -*-
"""Text LID: GlotLID v3 (cis-lmu/glotlid) — лучшее покрытие low-resource / СНГ."""

from __future__ import annotations

import logging
import os
import re
from dataclasses import dataclass
from pathlib import Path

from language_map import glotlid_to_nllb, nllb_to_iso, strip_glotlid_label

log = logging.getLogger("lid_engine")

_WS_RE = re.compile(r"\s+")


@dataclass
class TextLidResult:
    iso_code: str
    nllb_code: str | None
    confidence: float
    glotlid_label: str


class GlotLidEngine:
    engine_name = "GlotLID"
    model_id = "cis-lmu/glotlid"

    def __init__(self) -> None:
        self._model = None
        self.model_path = os.environ.get("GLOTLID_MODEL_LOCAL", "/mnt/glotlid/model_v3.bin")

    def load_models(self) -> None:
        path = Path(self.model_path)
        if not path.is_file():
            # Допускаем каталог с model_v3.bin / model.bin
            if path.is_dir():
                for name in ("model_v3.bin", "model.bin"):
                    cand = path / name
                    if cand.is_file():
                        path = cand
                        break
            if not path.is_file():
                raise FileNotFoundError(
                    f"GlotLID model not found: {self.model_path} "
                    "(ожидается model_v3.bin)"
                )
        self.model_path = str(path)
        # fasttext или совместимый wheel для numpy2
        try:
            import fasttext
        except ImportError as e:
            raise ImportError(
                "Нужен пакет fasttext (или fasttext-numpy2-wheel)"
            ) from e

        log.info("Loading GlotLID from %s", self.model_path)
        # fasttext печатает warning про модель — глушим при желании
        self._model = fasttext.load_model(self.model_path)
        log.info("GlotLID ready")

    def predict(self, text: str, k: int = 1) -> TextLidResult:
        if self._model is None:
            raise RuntimeError("GlotLID not loaded")
        cleaned = _WS_RE.sub(" ", (text or "").replace("\n", " ").replace("\r", " ")).strip()
        if not cleaned:
            return TextLidResult("und", None, 0.0, "und")

        labels, probs = self._model.predict(cleaned, k=max(1, k))
        label = strip_glotlid_label(labels[0])
        conf = float(probs[0]) if len(probs) else 0.0
        nllb = glotlid_to_nllb(label, cleaned)
        iso = nllb_to_iso(nllb) if nllb else (label.split("_")[0][:3] if label else "und")
        # Нормализуем к 2-буквенному где возможно
        if iso and len(iso) == 3:
            iso = nllb_to_iso(nllb) or iso
        return TextLidResult(
            iso_code=iso or "und",
            nllb_code=nllb,
            confidence=max(0.0, min(1.0, conf)),
            glotlid_label=label,
        )
