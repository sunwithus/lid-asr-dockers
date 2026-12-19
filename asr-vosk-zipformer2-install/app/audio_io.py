"""FFmpeg: произвольный вход → float32 моно 16 kHz PCM в памяти."""

from __future__ import annotations

import subprocess

import numpy as np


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


def raw_pcm16_mono_16k_to_f32(audio_bytes: bytes) -> np.ndarray:
    if len(audio_bytes) % 2 != 0:
        raise ValueError("PCM16 размер не кратен 2")
    pcm = np.frombuffer(audio_bytes, dtype=np.int16)
    return (pcm.astype(np.float32) / 32768.0).copy()