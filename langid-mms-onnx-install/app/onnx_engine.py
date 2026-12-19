# -*- coding: utf-8 -*-
"""facebook/mms-lid-126 — ONNX Runtime backend."""

from __future__ import annotations

import logging
import os

import numpy as np
import onnxruntime as ort

from lid_common import LidResult, MODEL_ID, result_from_probs, softmax
from wav2vec_features import load_id2label, wav2vec2_input_arrays

_log = logging.getLogger("onnx_engine")

ENGINE_NAME = "mms-lid-onnx"


class MmsOnnxLidEngine:
    def __init__(self) -> None:
        local = os.environ.get("ONNX_MODEL_LOCAL", "").strip()
        self.model_dir = local if local else os.environ.get("ONNX_MODEL_ID", "models/mms-lid-126-onnx")
        self.model_src = self.model_dir

        policy = os.environ.get("LID_DEVICE", "auto").strip().lower()
        self._providers = self._resolve_providers(policy)
        self._session: ort.InferenceSession | None = None
        self._id2: dict[int, str] = {}
        self._input_dtype = np.float32

    @property
    def engine_name(self) -> str:
        return ENGINE_NAME

    @staticmethod
    def _resolve_providers(policy: str) -> list[str]:
        avail = set(ort.get_available_providers())
        if policy == "cpu":
            return ["CPUExecutionProvider"]
        if policy == "cuda":
            return ["CUDAExecutionProvider", "CPUExecutionProvider"] if "CUDAExecutionProvider" in avail else ["CPUExecutionProvider"]
        if "CUDAExecutionProvider" in avail:
            return ["CUDAExecutionProvider", "CPUExecutionProvider"]
        return ["CPUExecutionProvider"]

    def load_models(self) -> None:
        onnx_path = os.path.join(self.model_dir, "model.onnx")
        if not os.path.isfile(onnx_path):
            raise FileNotFoundError(f"ONNX model not found: {onnx_path}")

        _log.info("Загрузка MMS LID (onnx) %s providers=%s", onnx_path, self._providers)
        so = ort.SessionOptions()
        so.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
        self._session = ort.InferenceSession(onnx_path, sess_options=so, providers=self._providers)
        self._id2 = load_id2label(self.model_dir)
        self._input_dtype = self._resolve_input_dtype()
        _log.info(
            "ONNX active providers: %s input_dtype=%s",
            self._session.get_providers(),
            self._input_dtype,
        )

    @staticmethod
    def _resolve_input_dtype_from_type(type_str: str) -> np.dtype:
        if "float16" in type_str:
            return np.float16
        return np.float32

    def _resolve_input_dtype(self) -> np.dtype:
        assert self._session is not None
        env = os.environ.get("ONNX_INPUT_DTYPE", "").strip().lower()
        if env in ("float16", "fp16", "half"):
            return np.float16
        if env in ("float32", "fp32", "float"):
            return np.float32
        return self._resolve_input_dtype_from_type(self._session.get_inputs()[0].type)

    def _forward(self, wav16k: np.ndarray) -> np.ndarray:
        assert self._session is not None
        input_values, attention_mask = wav2vec2_input_arrays(wav16k, self.model_dir)
        if self._input_dtype == np.float16:
            input_values = input_values.astype(np.float16)
        outputs = self._session.run(
            None,
            {
                "input_values": input_values,
                "attention_mask": attention_mask,
            },
        )
        return np.asarray(outputs[0][0])

    def infer(self, wav16k_mono_float32: np.ndarray) -> LidResult:
        if self._session is None:
            raise RuntimeError("ONNX session не инициализирована")
        if wav16k_mono_float32.dtype != np.float32:
            wav16k_mono_float32 = wav16k_mono_float32.astype(np.float32)
        probs = softmax(self._forward(wav16k_mono_float32))
        return result_from_probs(probs, self._id2)
