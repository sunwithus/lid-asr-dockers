# -*- coding: utf-8 -*-
"""Совместимость полей Shield/faster-whisper с Silero API transcribe.cpp."""
from __future__ import annotations

import json
from typing import Any, Optional

import numpy as np

from .config import Settings
from .pipeline import SAMPLE_RATE


class VadParameterError(ValueError):
    pass


_KEYS = {
    "threshold",
    "neg_threshold",
    "min_speech_duration_ms",
    "max_speech_duration_s",
    "min_silence_duration_ms",
    "speech_pad_ms",
}


def parse_vad_json(raw: Optional[str]) -> dict[str, Any]:
    if raw is None or not raw.strip():
        return {}
    try:
        value = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise VadParameterError(f"vad_parameters: invalid JSON ({exc})") from exc
    if not isinstance(value, dict):
        raise VadParameterError("vad_parameters must be a JSON object")
    return value


def normalize_vad_parameters(overrides: Optional[dict[str, Any]] = None) -> dict[str, Any]:
    merged = dict(Settings.VAD_PARAMETERS)
    incoming = dict(overrides or {})
    if "onset" in incoming and "threshold" not in incoming:
        incoming["threshold"] = incoming.pop("onset")
    if "offset" in incoming and "neg_threshold" not in incoming:
        incoming["neg_threshold"] = incoming.pop("offset")
    incoming.pop("onset", None)
    incoming.pop("offset", None)
    unknown = sorted(set(incoming) - _KEYS)
    if unknown:
        raise VadParameterError(f"unknown vad_parameters keys: {', '.join(unknown)}")
    merged.update(incoming)

    try:
        threshold = float(merged["threshold"])
        neg_raw = merged.get("neg_threshold")
        neg_threshold = None if neg_raw is None else float(neg_raw)
        min_speech = int(merged["min_speech_duration_ms"])
        min_silence = int(merged["min_silence_duration_ms"])
        speech_pad = int(merged["speech_pad_ms"])
        max_raw = merged.get("max_speech_duration_s")
        max_speech = None if max_raw is None else float(max_raw)
    except (KeyError, TypeError, ValueError) as exc:
        raise VadParameterError(f"invalid vad_parameters value: {exc}") from exc

    if not 0.0 <= threshold <= 1.0:
        raise VadParameterError("threshold must be in [0, 1]")
    if neg_threshold is not None and not 0.0 <= neg_threshold <= threshold:
        raise VadParameterError("neg_threshold must be null or in [0, threshold]")
    if min(min_speech, min_silence, speech_pad) < 0:
        raise VadParameterError("VAD millisecond values must be >= 0")
    if speech_pad > 5000:
        raise VadParameterError("speech_pad_ms must be <= 5000")
    if max_speech is not None and max_speech <= 0:
        raise VadParameterError("max_speech_duration_s must be null or > 0")
    return {
        "threshold": threshold,
        "neg_threshold": neg_threshold,
        "min_speech_duration_ms": min_speech,
        "max_speech_duration_s": max_speech,
        "min_silence_duration_ms": min_silence,
        "speech_pad_ms": speech_pad,
    }


def native_vad_options(parameters: dict[str, Any]) -> dict[str, Any]:
    p = normalize_vad_parameters(parameters)
    return {
        "threshold": p["threshold"],
        "neg_threshold": p["neg_threshold"] if p["neg_threshold"] is not None else -1.0,
        "min_speech_ms": p["min_speech_duration_ms"],
        "min_silence_ms": p["min_silence_duration_ms"],
        "speech_pad_ms": p["speech_pad_ms"],
        "max_speech_ms": int(round(p["max_speech_duration_s"] * 1000)) if p["max_speech_duration_s"] else 0,
    }


def default_vad_json() -> str:
    return json.dumps(normalize_vad_parameters(), indent=2, ensure_ascii=False)


class OnnxSileroVad:
    """Silero VAD v6 ONNX (алгоритм get_speech_timestamps из Silero / faster-whisper, MIT)."""

    WINDOW = 512
    CONTEXT = 64

    def __init__(self, model_path: str, n_threads: int = 1) -> None:
        import onnxruntime as ort

        opts = ort.SessionOptions()
        opts.inter_op_num_threads = max(1, n_threads)
        opts.intra_op_num_threads = max(1, n_threads)
        opts.enable_cpu_mem_arena = False
        opts.log_severity_level = 4
        self.session = ort.InferenceSession(
            model_path,
            providers=["CPUExecutionProvider"],
            sess_options=opts,
        )
        input_names = {i.name for i in self.session.get_inputs()}
        self._uses_state = "state" in input_names and "sr" in input_names
        self._uses_hc = "h" in input_names and "c" in input_names
        if not (self._uses_state or self._uses_hc):
            raise RuntimeError(f"unsupported Silero VAD ONNX inputs: {sorted(input_names)}")

    def _probabilities(self, pcm: np.ndarray) -> np.ndarray:
        window = self.WINDOW
        padded = np.pad(pcm, (0, (-len(pcm)) % window)).astype(np.float32, copy=False)
        batched = padded.reshape(-1, window)
        context = batched[..., -self.CONTEXT :]
        context[-1] = 0
        context = np.roll(context, 1, axis=0)
        inputs = np.concatenate([context, batched], axis=1)

        outputs: list[np.ndarray] = []
        if self._uses_hc:
            # Silero v6.0/v6.2 ONNX: h/c inputs. Windows are processed in batches.
            h = np.zeros((1, 1, 128), dtype=np.float32)
            c = np.zeros((1, 1, 128), dtype=np.float32)
            for i in range(0, len(inputs), 2000):
                out, h, c = self.session.run(None, {"input": inputs[i : i + 2000], "h": h, "c": c})
                outputs.append(out.reshape(-1))
            return np.concatenate(outputs)

        if self._uses_state:
            # Silero v6.3 ONNX: stateful LSTM with inputs input/state/sr.
            state = np.zeros((2, 1, 128), dtype=np.float32)
            sr = np.array(SAMPLE_RATE, dtype=np.int64)
            for row in inputs:
                out, state = self.session.run(
                    None, {"input": row[None, :], "state": state, "sr": sr}
                )
                outputs.append(out.reshape(-1))
            return np.concatenate(outputs)

        # Unreachable: the model inputs are checked above.
        return np.concatenate(outputs)

    def speech_spans(self, pcm: np.ndarray, params: dict[str, Any]) -> list[tuple[int, int]]:
        p = normalize_vad_parameters(params)
        threshold = p["threshold"]
        neg_threshold = p["neg_threshold"]
        if neg_threshold is None:
            neg_threshold = max(threshold - 0.15, 0.01)
        min_speech_samples = SAMPLE_RATE * p["min_speech_duration_ms"] / 1000.0
        min_silence_samples = SAMPLE_RATE * p["min_silence_duration_ms"] / 1000.0
        speech_pad_samples = int(SAMPLE_RATE * p["speech_pad_ms"] / 1000.0)
        max_speech_s = p["max_speech_duration_s"]
        max_speech_samples = (
            SAMPLE_RATE * max_speech_s - self.WINDOW - 2 * speech_pad_samples
            if max_speech_s
            else float("inf")
        )
        min_silence_at_max = int(SAMPLE_RATE * 98 / 1000)

        probs = self._probabilities(pcm)
        triggered = False
        temp_end = 0
        prev_end = 0
        next_start = 0
        start = 0
        raw_spans: list[list[int]] = []

        for i, prob in enumerate(probs):
            pos = self.WINDOW * i
            if prob >= threshold and temp_end:
                temp_end = 0
                if next_start < prev_end:
                    next_start = pos
            if prob >= threshold and not triggered:
                triggered = True
                start = pos
                continue
            if triggered and pos - start > max_speech_samples:
                if prev_end:
                    raw_spans.append([start, prev_end])
                    triggered = next_start >= prev_end
                    if triggered:
                        start = next_start
                    prev_end = next_start = temp_end = 0
                else:
                    raw_spans.append([start, pos])
                    triggered = False
                    prev_end = next_start = temp_end = 0
                continue
            if prob < neg_threshold and triggered:
                if not temp_end:
                    temp_end = pos
                if pos - temp_end > min_silence_at_max:
                    prev_end = temp_end
                if pos - temp_end < min_silence_samples:
                    continue
                if temp_end - start > min_speech_samples:
                    raw_spans.append([start, temp_end])
                triggered = False
                prev_end = next_start = temp_end = 0

        if triggered and len(pcm) - start > min_speech_samples:
            raw_spans.append([start, len(pcm)])

        spans: list[tuple[int, int]] = []
        for i, (s, e) in enumerate(raw_spans):
            if i == 0:
                s = max(0, s - speech_pad_samples)
            if i + 1 < len(raw_spans):
                gap = raw_spans[i + 1][0] - e
                if gap < 2 * speech_pad_samples:
                    e += gap // 2
                    raw_spans[i + 1][0] = max(0, raw_spans[i + 1][0] - gap // 2)
                else:
                    e = min(len(pcm), e + speech_pad_samples)
                    raw_spans[i + 1][0] = max(0, raw_spans[i + 1][0] - speech_pad_samples)
            else:
                e = min(len(pcm), e + speech_pad_samples)
            if e > s:
                spans.append((s, e))

        # Подтверждение речи: низкий порог ловит тихий вокал, но музыкальные
        # проигрыши без голоса должны быть отброшены (иначе Whisper
        # галлюцинирует на них «музыка», «песня» и т.п.).
        confirm = float(getattr(Settings, "VAD_CONFIRM_THRESHOLD", 0.0))
        if confirm > 0.0 and spans:
            confirmed: list[tuple[int, int]] = []
            for s, e in spans:
                first = max(0, s // self.WINDOW)
                last = min(len(probs), max(first + 1, (e + self.WINDOW - 1) // self.WINDOW))
                if last > first and float(np.max(probs[first:last])) >= confirm:
                    confirmed.append((s, e))
            spans = confirmed
        return spans
