# -*- coding: utf-8 -*-
"""Минимальный Wav2Vec2 feature extractor (совместим с preprocessor_config.json)."""

from __future__ import annotations

import json
import os
from pathlib import Path

import numpy as np


def _load_preprocessor(model_dir: str) -> dict:
    path = Path(model_dir) / "preprocessor_config.json"
    with path.open(encoding="utf-8") as f:
        return json.load(f)


def wav2vec2_input_arrays(
    wav16k_mono: np.ndarray,
    model_dir: str,
    *,
    preprocessor: dict | None = None,
) -> tuple[np.ndarray, np.ndarray]:
    cfg = preprocessor or _load_preprocessor(model_dir)
    wav = np.asarray(wav16k_mono, dtype=np.float32).reshape(-1)
    if cfg.get("do_normalize", True):
        var = float(np.var(wav))
        wav = (wav - float(np.mean(wav))) / np.sqrt(var + 1e-5)

    input_values = wav.reshape(1, -1).astype(np.float32)
    if cfg.get("return_attention_mask", True):
        attention_mask = np.ones(input_values.shape, dtype=np.int32)
    else:
        attention_mask = np.ones((1, input_values.shape[1]), dtype=np.int32)
    return input_values, attention_mask


def load_id2label(model_dir: str) -> dict[int, str]:
    with (Path(model_dir) / "config.json").open(encoding="utf-8") as f:
        cfg = json.load(f)
    raw = cfg.get("id2label") or {}
    return {int(k): str(v) for k, v in raw.items()}
