"""Official GigaAM VAD in ONNX Runtime plus the official segmentation policy.

The ONNX graph is exported from GigaAM's own GigaAMVAD (``to_onnx``) and the
mel front-end below is a direct NumPy port of torchaudio's MelSpectrogram with
the checkpoint's HTK filterbank. Verified against GigaAM's PyTorch
``speech_probs`` to within 1e-6 on real audio.

Segmentation mirrors ``gigaam/vad_utils.py``: hysteresis, minimum-probability
cuts with margins, ``merge_gap``, ``pad`` and the strict chunk limit.
"""
from __future__ import annotations

import math
import os
from dataclasses import dataclass
from typing import List, Optional, Sequence, Tuple

import numpy as np
import onnxruntime as ort
from numpy.lib.stride_tricks import sliding_window_view

# Tuning knobs. Defaults are the chosen long-form values; the pre-experiment
# policy remains available by overriding these environment variables.
VAD_THRESHOLD = float(os.environ.get("AC_VAD_THRESHOLD", "0.5"))
VAD_NEG_THRESHOLD = float(os.environ.get("AC_VAD_NEG_THRESHOLD", "0.30"))
VAD_MIN_SPEECH = float(os.environ.get("AC_VAD_MIN_SPEECH", "0.1"))
VAD_MIN_SILENCE = float(os.environ.get("AC_VAD_MIN_SILENCE", "0.1"))
VAD_SMOOTH_SEC = float(os.environ.get("AC_VAD_SMOOTH", "0.2"))
FORCED_SPLIT = os.environ.get("AC_FORCED_SPLIT", "max").strip().lower()

SR = 16000
N_FFT = 320
HOP = 160
N_MELS = 64
STEP_SEC = 0.04
WINDOW_SEC = 10.0


def _hz_to_mel(hz: float) -> float:
    return 2595.0 * math.log10(1.0 + hz / 700.0)


def _mel_to_hz(mels: np.ndarray) -> np.ndarray:
    return 700.0 * (np.power(10.0, mels / 2595.0) - 1.0)


def _mel_filterbank() -> np.ndarray:
    """torchaudio.functional.melscale_fbanks(n_freqs, 0, 8000, 64, 16000, htk, None)."""
    n_freqs = N_FFT // 2 + 1
    all_freqs = np.linspace(0, SR // 2, n_freqs)
    m_pts = np.linspace(_hz_to_mel(0.0), _hz_to_mel(SR / 2), N_MELS + 2)
    f_pts = _mel_to_hz(m_pts)
    f_diff = f_pts[1:] - f_pts[:-1]
    slopes = f_pts[None, :] - all_freqs[:, None]
    down = -slopes[:, :-2] / f_diff[:-1]
    up = slopes[:, 2:] / f_diff[1:]
    return np.maximum(0.0, np.minimum(down, up)).astype(np.float32)


_FB = _mel_filterbank()
_WINDOW = (0.5 - 0.5 * np.cos(2.0 * np.pi * np.arange(N_FFT) / N_FFT)).astype(np.float32)
_STEP_SAMPLES = 4 * HOP  # subsampling_factor * hop_length


def logmel(pcm: np.ndarray) -> np.ndarray:
    """Return log-mel features [64, frames] for 16 kHz mono float32 audio.

    Frames are transformed in blocks. One index matrix for a whole hour of
    audio is hundreds of megabytes and, after a long uptime, can stall the
    only transcription slot while /health keeps answering.
    """
    pcm = np.ascontiguousarray(pcm, dtype=np.float32)
    if pcm.size < N_FFT:
        return np.zeros((N_MELS, 0), dtype=np.float32)
    frames = sliding_window_view(pcm, N_FFT)[::HOP]
    parts: List[np.ndarray] = []
    for start in range(0, frames.shape[0], 4096):
        block = frames[start : start + 4096] * _WINDOW
        spec = np.fft.rfft(block, n=N_FFT, axis=-1)
        power = spec.real.astype(np.float32) ** 2 + spec.imag.astype(np.float32) ** 2
        parts.append(np.log(np.clip(power @ _FB, 1e-9, 1e9)).astype(np.float32))
    if not parts:
        return np.zeros((N_MELS, 0), dtype=np.float32)
    return np.concatenate(parts, axis=0).T


@dataclass
class Segment:
    start: float
    end: float

    @property
    def start_sample(self) -> int:
        return round(self.start * SR)

    @property
    def end_sample(self) -> int:
        return round(self.end * SR)


class GigaAMVad:
    def __init__(self, onnx_path: str, threads: int = 1):
        options = ort.SessionOptions()
        options.intra_op_num_threads = max(1, threads)
        options.inter_op_num_threads = 1
        # The arena keeps every distinct input shape from a long-running
        # process. VAD windows vary, so the arena grows for days and later
        # runs stall. Recomputing the plan per call is cheap next to ASR.
        options.enable_cpu_mem_arena = False
        options.enable_mem_pattern = False
        try:
            options.add_session_config_entry("session.intra_op.allow_spinning", "0")
        except Exception:
            pass
        self.session = ort.InferenceSession(
            onnx_path, sess_options=options, providers=["CPUExecutionProvider"]
        )

    def speech_probs(self, pcm: np.ndarray, batch_size: int = 32) -> np.ndarray:
        feats = logmel(np.asarray(pcm, dtype=np.float32))
        frames = feats.shape[1]
        if frames == 0:
            return np.zeros(0, dtype=np.float32)
        window_steps = round(WINDOW_SEC * SR / _STEP_SAMPLES)
        window = window_steps * 4
        complete, tail = divmod(frames, window)

        parts: List[np.ndarray] = []
        for begin in range(0, complete, batch_size):
            count = min(batch_size, complete - begin)
            batch = (
                feats[:, begin * window : (begin + count) * window]
                .reshape(N_MELS, count, window)
                .transpose(1, 0, 2)
                .copy()
            )
            lengths = np.full((count,), window, dtype=np.int64)
            logits = self.session.run(None, {"features": batch, "lengths": lengths})[0]
            parts.append(_sigmoid(logits).reshape(-1))
        if tail:
            tail_feats = feats[:, complete * window :].copy()[None, :, :]
            logits = self.session.run(
                None, {"features": tail_feats, "lengths": np.array([tail], dtype=np.int64)}
            )[0]
            parts.append(_sigmoid(logits)[0])
        return np.concatenate(parts) if parts else np.zeros(0, dtype=np.float32)


def _sigmoid(x: np.ndarray) -> np.ndarray:
    x = np.asarray(x, dtype=np.float32)
    return (1.0 / (1.0 + np.exp(-x))).astype(np.float32)


def speech_timestamps(
    probs: np.ndarray,
    duration: float,
    threshold: float = 0.5,
    neg_threshold: float = 0.35,
    min_speech_duration: float = 0.1,
    min_silence_duration: float = 0.1,
) -> List[Segment]:
    if probs.size == 0:
        return []
    min_silence_steps = math.ceil(min_silence_duration / STEP_SEC - 1e-9)
    steps_per_sec = 1.0 / STEP_SEC
    speeches: List[Segment] = []
    triggered, start, temp_end = False, 0, None
    for step, prob in enumerate(probs.tolist()):
        if prob >= threshold:
            temp_end = None
            if not triggered:
                triggered, start = True, step
            continue
        if prob < neg_threshold and triggered:
            if temp_end is None:
                temp_end = step
            if step - temp_end + 1 < min_silence_steps:
                continue
            if (temp_end - start) * STEP_SEC > min_speech_duration:
                speeches.append(Segment(start / steps_per_sec, temp_end / steps_per_sec))
            temp_end, triggered = None, False
    if triggered and duration - start / steps_per_sec > min_speech_duration:
        speeches.append(Segment(start / steps_per_sec, duration))
    return speeches


def _smooth_probs(probs: np.ndarray, window_sec: float = 0.2) -> np.ndarray:
    """Centered moving average on the official 0.04 s probability grid."""
    steps = max(1, int(round(window_sec / STEP_SEC)))
    if steps == 1 or probs.size == 0:
        return probs
    kernel = np.full(steps, 1.0 / steps, dtype=np.float32)
    padded = np.pad(probs, (steps // 2, steps - steps // 2 - 1), mode="edge")
    return np.convolve(padded, kernel, mode="valid").astype(np.float32)


def _min_prob_cuts(
    start: float,
    end: float,
    probs: np.ndarray,
    steps_per_sec: float,
    limit: float,
    margin: float,
) -> List[float]:
    if end - start <= limit:
        return []
    parts = math.ceil((end - start) / limit)
    steps = [
        k
        for k in range(
            math.ceil((start + margin) * steps_per_sec - 1e-9),
            math.ceil((end - margin) * steps_per_sec - 1e-9),
        )
        if 0 <= k < len(probs)
        and math.ceil((k / steps_per_sec - start) / limit)
        + math.ceil((end - k / steps_per_sec) / limit)
        == parts
    ]
    if not steps:
        return [start + (end - start) * q / parts for q in range(1, parts)]
    cut = steps[int(np.argmin([probs[k] for k in steps]))] / steps_per_sec
    return [
        *_min_prob_cuts(start, cut, probs, steps_per_sec, limit, margin),
        cut,
        *_min_prob_cuts(cut, end, probs, steps_per_sec, limit, margin),
    ]


def plan_segments(
    probs: np.ndarray,
    duration: float,
    merge_gap: float = 2.0,
    pad: float = 0.4,
    strict_limit: float = 25.0,
    split_context: float = 0.0,
) -> List[Segment]:
    """Official GigaAM grouping, padded to `pad` and capped at `strict_limit`.

    `split_context` adds overlap around forced splits so words at a hard
    boundary are not stranded without left/right acoustic context. The
    splitting limit is reduced by twice this value so every emitted chunk
    still fits in `strict_limit`.
    """
    speech = speech_timestamps(
        probs,
        duration,
        threshold=VAD_THRESHOLD,
        neg_threshold=VAD_NEG_THRESHOLD,
        min_speech_duration=VAD_MIN_SPEECH,
        min_silence_duration=VAD_MIN_SILENCE,
    )
    if not speech:
        return [Segment(0.0, duration)]

    min_useful = 2.0 * pad + merge_gap + 0.1
    if split_context > 0.0 and strict_limit - 2.0 * split_context < min_useful:
        split_context = max(0.0, 0.5 * (strict_limit - min_useful))
    split_limit = strict_limit - 2.0 * split_context

    inner = split_limit - max(2.0 * pad, merge_gap) - 1e-3
    margin = 0.1 * split_limit
    smooth = _smooth_probs(probs, VAD_SMOOTH_SEC)
    pieces: List[Segment] = []
    for seg in speech:
        cuts = _min_prob_cuts(
            seg.start, seg.end, smooth, 1.0 / STEP_SEC, inner, margin
        )
        edges = [seg.start, *cuts, seg.end]
        pieces.extend(Segment(a, b) for a, b in zip(edges, edges[1:]))

    groups: List[List[int]] = []
    for i in range(len(pieces)):
        if groups and pieces[i].start - pieces[i - 1].end <= merge_gap + 1e-9:
            groups[-1][1] = i
        else:
            groups.append([i, i])

    boundaries: List[Segment] = []
    forced: List[int] = []
    for i, j in groups:
        start = max(0.0, pieces[i].start - pad)
        end = min(duration, pieces[j].end + pad)
        k = i
        while end - start > split_limit + 1e-9:
            cands = []
            for m in range(k, j):
                mid = (pieces[m].end + pieces[m + 1].start) / 2.0
                if mid - start > split_limit + 1e-9:
                    break
                cands.append((pieces[m + 1].start - pieces[m].end, mid, m))
            if not cands:
                break
            # Default: widest pause (pre-experiment behaviour). `min` keeps a
            # quiet phrase adjacent to the following words but can move many
            # other boundaries; kept as a tunable alternative.
            _, mid, m = min(cands) if FORCED_SPLIT == "min" else max(cands)
            boundaries.append(Segment(start, mid))
            forced.append(len(boundaries) - 1)
            start, k = mid, m + 1
        boundaries.append(Segment(start, end))

    if split_context > 0.0:
        for index in forced:
            if index + 1 >= len(boundaries):
                continue
            left, right = boundaries[index], boundaries[index + 1]
            mid = left.end
            left.end = min(duration, mid + split_context)
            right.start = max(0.0, mid - split_context)
    return boundaries


def trim_boundary(
    probs: np.ndarray,
    duration: float,
    pad: float = 0.2,
) -> Segment:
    """Leading/trailing silence trim for files that fit in one pass."""
    speech = speech_timestamps(probs, duration)
    if not speech:
        return Segment(0.0, duration)
    start = max(0.0, speech[0].start - pad)
    end = min(duration, speech[-1].end + pad)
    if end - start < 0.2:
        return Segment(0.0, duration)
    return Segment(start, end)
