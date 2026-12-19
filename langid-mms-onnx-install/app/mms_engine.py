# -*- coding: utf-8 -*-
"""facebook/mms-lid-126 — PyTorch backend."""

from __future__ import annotations

import logging
import os
from typing import Any

import numpy as np
import torch
from transformers import AutoFeatureExtractor, Wav2Vec2ForSequenceClassification

from lid_common import LidResult, MODEL_ID, result_from_probs, softmax
from wav2vec_features import load_id2label

_log = logging.getLogger("mms_engine")

ENGINE_NAME = "mms-lid"


class MmsLidEngine:
    def __init__(self) -> None:
        policy = os.environ.get("LID_DEVICE", "auto").strip().lower()
        if policy == "cpu":
            self.device = torch.device("cpu")
        elif policy == "cuda":
            self.device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
        else:
            self.device = torch.device("cuda" if torch.cuda.is_available() else "cpu")

        offline = os.environ.get("TRANSFORMERS_OFFLINE", "").lower() in ("1", "true", "yes")
        self._preload_kw: dict[str, Any] = {}
        if offline:
            self._preload_kw["local_files_only"] = True

        local = os.environ.get("MMS_MODEL_LOCAL", "").strip()
        self.model_src = local if local else os.environ.get("MMS_MODEL_ID", MODEL_ID)
        self._use_fp16 = (
            os.environ.get("USE_FP16", "0").lower() in ("1", "true", "yes") and self.device.type == "cuda"
        )

        self._extractor: AutoFeatureExtractor | None = None
        self._model: Wav2Vec2ForSequenceClassification | None = None
        self._id2: dict[int, str] = {}

    @property
    def engine_name(self) -> str:
        return ENGINE_NAME

    def load_models(self) -> None:
        _log.info("Загрузка MMS LID (torch) %s → %s", self.model_src, self.device)
        self._extractor = AutoFeatureExtractor.from_pretrained(self.model_src, **self._preload_kw)
        self._model = Wav2Vec2ForSequenceClassification.from_pretrained(self.model_src, **self._preload_kw).to(
            self.device
        )
        self._model.eval()
        if self._use_fp16:
            self._model = self._model.half()
        self._id2 = load_id2label(self.model_src)

    def _forward(self, wav16k: np.ndarray) -> np.ndarray:
        assert self._model is not None and self._extractor is not None
        inputs = self._extractor(wav16k, sampling_rate=16000, return_tensors="pt", padding=True)
        inputs = {k: v.to(self.device) for k, v in inputs.items()}
        if self._use_fp16:
            inputs = {k: (v.half() if v.dtype == torch.float32 else v) for k, v in inputs.items()}
        with torch.inference_mode():
            logits = self._model(**inputs).logits
        return logits[0].float().cpu().numpy()

    def infer(self, wav16k_mono_float32: np.ndarray) -> LidResult:
        if self._model is None or self._extractor is None:
            raise RuntimeError("Модель не загружена")
        if wav16k_mono_float32.dtype != np.float32:
            wav16k_mono_float32 = wav16k_mono_float32.astype(np.float32)
        probs = softmax(self._forward(wav16k_mono_float32))
        return result_from_probs(probs, self._id2)
