# -*- coding: utf-8 -*-
"""Декодирование входного аудио в mono float32 PCM 16 kHz."""
from __future__ import annotations

import subprocess
import wave

import numpy as np


class AudioDecodeError(ValueError):
    pass


def decode_audio(path: str, *, encode: bool, timeout: float) -> np.ndarray:
    if not encode:
        return _read_pcm16_wav(path)
    command = [
        "ffmpeg",
        "-nostdin",
        "-v",
        "error",
        "-y",
        "-i",
        path,
        "-map",
        "0:a:0",
        "-vn",
        "-sn",
        "-dn",
        "-af",
        "aresample=resampler=soxr:precision=28:async=1:first_pts=0",
        "-ar",
        "16000",
        "-ac",
        "1",
        "-f",
        "f32le",
        "-acodec",
        "pcm_f32le",
        "pipe:1",
    ]
    try:
        completed = subprocess.run(
            command,
            check=True,
            capture_output=True,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired as exc:
        raise AudioDecodeError(f"ffmpeg exceeded {timeout:.0f}s") from exc
    except subprocess.CalledProcessError as exc:
        detail = exc.stderr.decode("utf-8", errors="replace").strip()
        raise AudioDecodeError(f"ffmpeg: {detail[-1000:] or 'cannot decode audio'}") from exc
    pcm = np.frombuffer(completed.stdout, dtype="<f4").astype(np.float32, copy=True)
    if pcm.size == 0:
        raise AudioDecodeError("decoded audio is empty")
    if not np.isfinite(pcm).all():
        pcm = np.nan_to_num(pcm, nan=0.0, posinf=0.0, neginf=0.0)
    return np.ascontiguousarray(np.clip(pcm, -1.0, 1.0), dtype=np.float32)


def _read_pcm16_wav(path: str) -> np.ndarray:
    try:
        with wave.open(path, "rb") as source:
            if source.getnchannels() != 1 or source.getframerate() != 16000 or source.getsampwidth() != 2:
                raise AudioDecodeError(
                    "encode=false requires a mono 16 kHz PCM16 WAV; use encode=true for other formats"
                )
            frames = source.readframes(source.getnframes())
    except (wave.Error, EOFError) as exc:
        raise AudioDecodeError(f"invalid WAV: {exc}") from exc
    pcm16 = np.frombuffer(frames, dtype="<i2")
    if pcm16.size == 0:
        raise AudioDecodeError("decoded audio is empty")
    return np.ascontiguousarray(pcm16.astype(np.float32) / 32768.0, dtype=np.float32)
