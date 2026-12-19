# -*- coding: utf-8 -*-
"""FFmpeg: произвольный вход → raw float32le mono 16 kHz во временном файле (tmpfs).

Вход подаётся в ffmpeg через memfd (/proc/self/fd/N) — анонимный файл в RAM,
поэтому MP4/M4A/MOV (демуксеру нужен seek) работают без записи на диск.
Выходной raw лежит в tmpfs (ASR_TMP_DIR или /dev/shm), его читает Rust-мост.
"""

from __future__ import annotations

import logging
import os
import subprocess
import tempfile

log = logging.getLogger("tiny-audio-io")

DEFAULT_FFMPEG_TIMEOUT = 300.0


def _tmp_dir() -> str | None:
    """Каталог для временных файлов: env → /dev/shm (tmpfs) → системный tmp."""
    for name in ("ASR_TMP_DIR", "TINY_TMP_DIR"):
        d = os.environ.get(name, "").strip()
        if d:
            try:
                os.makedirs(d, exist_ok=True)
                return d
            except OSError:
                log.warning("каталог %s из %s недоступен, использую /dev/shm/tmp", d, name)
    if os.path.isdir("/dev/shm") and os.access("/dev/shm", os.W_OK):
        return "/dev/shm"
    return None


def _ffmpeg_timeout() -> float:
    try:
        v = float(os.environ.get("FFMPEG_TIMEOUT_SECONDS", str(DEFAULT_FFMPEG_TIMEOUT)))
        return v if v > 0 else DEFAULT_FFMPEG_TIMEOUT
    except ValueError:
        return DEFAULT_FFMPEG_TIMEOUT


def _count_samples(path: str) -> int:
    return os.path.getsize(path) // 4


def _run_ffmpeg(cmd: list[str], out_path: str, pass_fds: tuple[int, ...] = ()) -> None:
    """Запуск ffmpeg с таймаутом; при ошибке/таймауте чистит out_path и бросает ValueError."""
    try:
        proc = subprocess.run(
            cmd,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            timeout=_ffmpeg_timeout(),
            pass_fds=pass_fds,
        )
    except subprocess.TimeoutExpired:
        _unlink(out_path)
        raise ValueError(f"ffmpeg не уложился в {_ffmpeg_timeout():.0f} с — файл повреждён или слишком сложный")
    except OSError as e:
        _unlink(out_path)
        raise ValueError(f"не удалось запустить ffmpeg: {e}") from e

    if proc.returncode != 0:
        err = (proc.stderr or b"").decode("utf-8", "replace").strip()
        _unlink(out_path)
        raise ValueError(err or f"ffmpeg exited with code {proc.returncode}")
    # ffmpeg иногда выходит с кодом 0, но с предупреждениями и пустым выходом
    # (например, «partial file» для не-потокового MP4, поданного в pipe).
    bad = [ln for ln in (proc.stderr or b"").decode("utf-8", "replace").splitlines()
           if "Error" in ln or "Invalid data" in ln or "partial file" in ln]
    for ln in bad[:3]:
        log.warning("ffmpeg: %s", ln.strip())


def _unlink(path: str) -> None:
    try:
        os.unlink(path)
    except OSError:
        pass


def _write_all(fd: int, data: bytes) -> None:
    view = memoryview(data)
    while view:
        n = os.write(fd, view)
        view = view[n:]


def decode_to_raw_file(
    audio_bytes: bytes,
    max_seconds: int | None = None,
    encode: bool = True,
) -> tuple[str, int]:
    """Пишет raw float32le mono 16 kHz в temp-файл в tmpfs.

    Возвращает (путь, число сэмплов). Файл удаляет вызывающий.
    """
    tmp_dir = _tmp_dir()
    fd_out, out_path = tempfile.mkstemp(prefix="tinyasr-", suffix=".f32", dir=tmp_dir)
    os.close(fd_out)

    if not encode:
        # Вход уже raw float32le mono 16 kHz.
        if len(audio_bytes) % 4 != 0:
            _unlink(out_path)
            raise ValueError("raw float32 поток: размер не кратен 4 байтам")
        with open(out_path, "wb") as f:
            f.write(audio_bytes)
        return out_path, len(audio_bytes) // 4

    tail = ["-vn", "-ac", "1", "-ar", "16000"]
    if max_seconds and max_seconds > 0:
        tail += ["-t", str(int(max_seconds))]
    tail += ["-f", "f32le", "-acodec", "pcm_f32le", out_path]

    # Вход: memfd (анонимный файл в RAM, seekable). Fallback — файл в tmpfs.
    in_fd: int | None = None
    in_path: str | None = None
    if hasattr(os, "memfd_create"):
        try:
            in_fd = os.memfd_create("tinyasr-input")
            _write_all(in_fd, audio_bytes)
            os.lseek(in_fd, 0, os.SEEK_SET)
            in_path = f"/proc/self/fd/{in_fd}"
        except OSError as e:
            log.warning("memfd недоступен (%s), пишу вход в tmpfs", e)
            if in_fd is not None:
                try:
                    os.close(in_fd)
                except OSError:
                    pass
                in_fd = None
    if in_path is None:
        fd_in, in_path = tempfile.mkstemp(prefix="tinyasr-in-", suffix=".bin", dir=tmp_dir)
        try:
            _write_all(fd_in, audio_bytes)
        finally:
            os.close(fd_in)

    cmd = ["ffmpeg", "-nostdin", "-y", "-loglevel", "error", "-i", in_path] + tail
    try:
        _run_ffmpeg(cmd, out_path, pass_fds=(in_fd,) if in_fd is not None else ())
    except ValueError as e:
        # не светим внутренние пути (/proc/self/fd/N, /dev/shm/...) в ответе клиенту
        raise ValueError(str(e).replace(in_path, "upload")) from None
    finally:
        if in_fd is not None:
            try:
                os.close(in_fd)
            except OSError:
                pass
        if in_fd is None:
            _unlink(in_path)

    return out_path, _count_samples(out_path)


def write_raw_file(audio_bytes: bytes) -> tuple[str, int]:
    """Сохраняет готовый raw float32le (без перекодирования)."""
    return decode_to_raw_file(audio_bytes, encode=False)
