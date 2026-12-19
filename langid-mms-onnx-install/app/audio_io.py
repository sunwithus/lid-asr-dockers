"""FFmpeg: произвольный вход → float32 моно 16 kHz PCM в память."""

from __future__ import annotations

import subprocess

import numpy as np


def raw_f32le_mono_16k_to_array(audio_bytes: bytes) -> np.ndarray:
    """Вход уже в формате float32 little-endian, mono 16 kHz."""
    if len(audio_bytes) % 4 != 0:
        raise ValueError("Размер raw float32 потока не кратен 4 байтам")
    if len(audio_bytes) < 4 * 800:
        raise ValueError("Слишком короткое raw-аудио")
    return np.frombuffer(audio_bytes, dtype=np.float32).copy()


def ffmpeg_to_mono_16k_f32(audio_bytes: bytes, filename_hint: str = "input") -> np.ndarray:
    cmd = [
        "ffmpeg",
        "-nostdin",
        "-loglevel",
        "error",
        "-i",
        "pipe:0",
        "-ac",
        "1",
        "-ar",
        "16000",
        "-f",
        "f32le",
        "pipe:1",
    ]
    proc = subprocess.run(cmd, input=audio_bytes, capture_output=True, check=False)
    if proc.returncode != 0:
        err = (proc.stderr or b"").decode("utf-8", errors="ignore")
        raise RuntimeError(f"ffmpeg ошибка ({filename_hint}): {err[:800]}")
    raw = proc.stdout or b""
    if len(raw) < 800:
        raise ValueError("Слишком короткое аудио после FFmpeg")
    return np.frombuffer(raw, dtype=np.float32).copy()


def truncate_seconds(wav: np.ndarray, max_sec: float) -> np.ndarray:
    nmax = int(max_sec * 16000)
    if len(wav) > nmax:
        return wav[:nmax]
    return wav
