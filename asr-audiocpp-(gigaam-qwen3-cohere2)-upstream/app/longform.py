"""Long-form helpers: GigaAM VAD boundaries + context-aware token stitching."""
from __future__ import annotations

import os
import wave
from dataclasses import dataclass
from typing import Any, List, Optional, Sequence

from .gigaam_vad import SR, Segment

ONE_PASS_SEC = 30.0
STRICT_LIMIT_SEC = float(os.environ.get("AC_STRICT_LIMIT", "25.0"))  # audio.cpp full-context limit
MERGE_GAP_SEC = float(os.environ.get("AC_MERGE_GAP", "2.0"))
VAD_PAD_SEC = float(os.environ.get("AC_VAD_PAD", "0.4"))
TRIM_PAD_SEC = 0.2
# Extra context on both sides of a forced 25 s split. Pre-experiment value is
# zero; kept configurable while tuning long-form segmentation.
SPLIT_CONTEXT_SEC = float(os.environ.get("AC_SPLIT_CONTEXT", "0.0"))


@dataclass
class Token:
    start: float
    end: float
    word: str
    center_dist: float
    span_index: int = 0


def _norm(word: str) -> str:
    return word.lower().strip(".,!?…:;\"'«»—–-()[]")


def stitch_tokens(groups: List[List[Token]]) -> List[Token]:
    flat = [tok for group in groups for tok in group]
    flat.sort(key=lambda tok: (tok.start, tok.end))
    kept: List[Token] = []
    for tok in flat:
        if not tok.word:
            continue
        if kept:
            prev = kept[-1]
            overlap = min(prev.end, tok.end) - max(prev.start, tok.start)
            prev_len = max(1e-3, prev.end - prev.start)
            if overlap > 0.5 * prev_len and _norm(prev.word) == _norm(tok.word):
                if tok.center_dist < prev.center_dist:
                    kept[-1] = tok
                continue
            if _norm(tok.word) == _norm(prev.word) and tok.start - prev.start < 0.4:
                if tok.center_dist < prev.center_dist:
                    kept[-1] = tok
                continue
        kept.append(tok)
    return kept


def read_pcm16(path: str) -> tuple[bytes, int]:
    with wave.open(path, "rb") as w:
        if w.getnchannels() != 1 or w.getsampwidth() != 2 or w.getframerate() != SR:
            raise ValueError("expected mono PCM16 16 kHz wav")
        frames = w.getnframes()
        return w.readframes(frames), frames


def write_wav_slice(src_pcm: bytes, dst: str, start: int, end: int) -> None:
    with wave.open(dst, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(src_pcm[start * 2 : end * 2])


def tokens_from_chunk(
    data: dict[str, Any],
    origin: int,
    segment: Segment,
    slack_sec: float = 0.08,
) -> List[Token]:
    sr = float(data.get("sample_rate") or SR)
    origin_s = origin / SR
    span_s, span_e = segment.start, segment.end
    mid_chunk = 0.5 * (span_s + span_e)
    tokens: List[Token] = []
    for word in data.get("words") or []:
        text = (word.get("word") or "").strip()
        if not text:
            continue
        start = origin_s + word["start_sample"] / sr
        end = origin_s + word["end_sample"] / sr
        mid = 0.5 * (start + end)
        if mid < span_s - slack_sec or mid > span_e + slack_sec:
            continue
        tokens.append(Token(start, end, text, abs(mid - mid_chunk)))
    if not tokens and (data.get("text") or "").strip():
        tokens.append(Token(span_s, span_e, data["text"].strip(), 0.0))
    return tokens


def longform_enabled() -> bool:
    return os.environ.get("AC_LONGFORM", "gigaam_vad").strip().lower() not in (
        "0", "off", "false", "no", "engine",
    )
