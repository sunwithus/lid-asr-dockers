# -*- coding: utf-8 -*-
"""Нарезка VAD-речи и восстановление исходных таймкодов."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Sequence

import numpy as np

SAMPLE_RATE = 16000


@dataclass(frozen=True)
class Span:
    """Полуинтервал исходного аудио в сэмплах: [start, end)."""

    start: int
    end: int

    @property
    def length(self) -> int:
        return self.end - self.start


@dataclass(frozen=True)
class Piece:
    """Участок исходного аудио внутри одного packed-окна Whisper."""

    source_start: int
    source_end: int
    packed_start: int
    packed_end: int


@dataclass(frozen=True)
class PackedChunk:
    spans: tuple[Span, ...]
    pieces: tuple[Piece, ...]

    @property
    def packed_samples(self) -> int:
        return self.pieces[-1].packed_end if self.pieces else 0


def _quiet_split_point(pcm: np.ndarray, target: int, search_start: int) -> int:
    frame = SAMPLE_RATE // 20
    hop = SAMPLE_RATE // 40
    lo = max(search_start, target - 3 * SAMPLE_RATE)
    hi = max(lo + frame, target)
    if hi - lo < frame:
        return target
    segment = pcm[lo : hi + frame].astype(np.float64)
    best_pos = target
    best_energy = None
    for pos in range(lo, hi, hop):
        window = segment[pos - lo : pos - lo + frame]
        energy = float(np.mean(window * window))
        if best_energy is None or energy <= best_energy * 0.98:
            best_energy = energy
            best_pos = pos + frame // 2
    return best_pos


def _split_span(start: int, end: int, max_samples: int, pcm: np.ndarray | None) -> list[Span]:
    if end - start <= max_samples:
        return [Span(start, end)]
    parts: list[Span] = []
    cursor = start
    while end - cursor > max_samples:
        target = cursor + max_samples
        cut = _quiet_split_point(pcm, target, cursor + max_samples // 2) if pcm is not None else target
        cut = max(cursor + max_samples // 2, min(cut, target))
        parts.append(Span(cursor, cut))
        cursor = cut
    if end > cursor:
        parts.append(Span(cursor, end))
    return parts


def plan_chunks(
    spans: Iterable[Span],
    total_samples: int,
    max_samples: int,
    pcm: np.ndarray | None = None,
) -> list[PackedChunk]:
    """Склеивает VAD-участки в окна не длиннее max_samples.

    Участки короче max_samples не разрезаются ради заполнения окна: при
    переполнении начинается новое окно. Длинные участки делятся по локальной
    паузе (минимуму энергии) вблизи границы окна.
    """
    if max_samples <= 0:
        raise ValueError("max_samples must be positive")
    groups: list[list[Span]] = []
    current: list[Span] = []
    used = 0

    for raw in spans:
        start = max(0, min(total_samples, int(raw.start)))
        end = max(start, min(total_samples, int(raw.end)))
        if start >= end:
            continue
        if end - start > max_samples:
            if current:
                groups.append(current)
                current, used = [], 0
            groups.extend([[part] for part in _split_span(start, end, max_samples, pcm)])
            continue
        length = end - start
        if current and used + length > max_samples:
            groups.append(current)
            current, used = [], 0
        current.append(Span(start, end))
        used += length
    if current:
        groups.append(current)

    chunks: list[PackedChunk] = []
    for group in groups:
        pieces: list[Piece] = []
        packed = 0
        for span in group:
            pieces.append(Piece(span.start, span.end, packed, packed + span.length))
            packed += span.length
        chunks.append(PackedChunk(tuple(group), tuple(pieces)))
    return chunks


def map_sample(position: int, pieces: Sequence[Piece], *, is_end: bool = False) -> int:
    """Переводит сэмпл packed-окна обратно на исходную временную шкалу."""
    if not pieces:
        return 0
    position = max(0, min(position, pieces[-1].packed_end))
    if position == 0:
        return pieces[0].source_start
    if position == pieces[-1].packed_end:
        return pieces[-1].source_end

    for index, piece in enumerate(pieces):
        if is_end and index > 0 and position == piece.packed_start:
            return pieces[index - 1].source_end
        if piece.packed_start <= position < piece.packed_end:
            return piece.source_start + position - piece.packed_start
        if position < piece.packed_start:
            if index == 0:
                return piece.source_start
            return pieces[index - 1].source_end if is_end else piece.source_start
    return pieces[-1].source_end


def map_milliseconds(milliseconds: int, pieces: Sequence[Piece], *, is_end: bool = False) -> float:
    samples = max(0, int(round(milliseconds * SAMPLE_RATE / 1000.0)))
    return map_sample(samples, pieces, is_end=is_end) / float(SAMPLE_RATE)


def map_segment_milliseconds(
    start_ms: int,
    end_ms: int,
    pieces: Sequence[Piece],
) -> tuple[float, float]:
    """Восстанавливает границы сегмента, включая точки рядом со склейкой VAD.

    Whisper может поставить начало фразы на несколько десятков миллисекунд раньше
    packed-границы. Линейный перенос такой точки ошибочно относит её к предыдущей
    фразе через удалённую паузу. Если сегмент пересекает границу и находится от неё
    не дальше 500 мс, привязываем границу к соответствующему исходному VAD-участку.
    """
    start_samples = max(0, int(round(start_ms * SAMPLE_RATE / 1000.0)))
    end_samples = max(start_samples, int(round(end_ms * SAMPLE_RATE / 1000.0)))
    start = map_sample(start_samples, pieces)
    end = map_sample(end_samples, pieces, is_end=True)
    tolerance = SAMPLE_RATE // 2

    for piece in pieces[1:]:
        distance = piece.packed_start - start_samples
        if 0 < distance <= tolerance and start_samples < piece.packed_start <= end_samples:
            start = piece.source_start
            break
    return start / float(SAMPLE_RATE), end / float(SAMPLE_RATE)


def join_text(parts: Iterable[str]) -> str:
    """Соединяет тексты окон без склейки слов и лишних пробелов в CJK."""
    result = ""
    punctuation = set(",.;:!?)]}，。！？；：、,.!?»”’")
    for raw in parts:
        part = raw.strip()
        if not part:
            continue
        if not result:
            result = part
            continue
        cjk_last = "\u3040" <= result[-1] <= "\u9fff"
        cjk_first = "\u3040" <= part[0] <= "\u9fff"
        separator = "" if part[0] in punctuation or (cjk_last and cjk_first) else " "
        result += separator + part
    return result


def deduplicate_adjacent(segments: list[dict]) -> tuple[list[dict], int]:
    """Убирает только точные подряд идущие повторы, не режет легитимный текст."""
    if not segments:
        return segments, 0
    output = [segments[0]]
    dropped = 0
    previous_segment = segments[0]
    previous = " ".join(str(segments[0].get("text", "")).lower().split())
    for segment in segments[1:]:
        normalized = " ".join(str(segment.get("text", "")).lower().split())
        try:
            # Одинаковые фразы в разных частях записи — легитимный текст.
            separated = float(segment["start"]) - float(previous_segment["end"]) > 1.0
        except (KeyError, TypeError, ValueError):
            separated = False
        if normalized and normalized == previous and not separated:
            dropped += 1
            continue
        output.append(segment)
        previous_segment = segment
        previous = normalized
    return output, dropped
