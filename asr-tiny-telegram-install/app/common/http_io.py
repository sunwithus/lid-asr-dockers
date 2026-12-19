# -*- coding: utf-8 -*-
"""Приём upload с ограничением размера (413) и защитой от больших Content-Length."""

from __future__ import annotations

from typing import Optional

from fastapi import HTTPException, Request, UploadFile

CHUNK = 1024 * 1024
# Запас на multipart-обвязку при проверке Content-Length.
_OVERHEAD = 64 * 1024


def max_upload_bytes() -> int:
    import os

    try:
        mb = int(os.environ.get("MAX_UPLOAD_MB", "128"))
    except ValueError:
        mb = 128
    return max(1, mb) * 1024 * 1024


def _too_big(limit: int) -> HTTPException:
    return HTTPException(
        status_code=413,
        detail=f"файл слишком большой: максимум {limit // (1024 * 1024)} МБ (MAX_UPLOAD_MB)",
    )


async def read_upload_limited(
    upload: UploadFile,
    max_bytes: Optional[int] = None,
    request: Optional[Request] = None,
) -> bytes:
    """Читает файл целиком, но не больше max_bytes; иначе HTTP 413."""
    limit = max_bytes or max_upload_bytes()
    if request is not None:
        cl = request.headers.get("content-length")
        if cl and cl.isdigit() and int(cl) > limit + _OVERHEAD:
            raise _too_big(limit)
    buf = bytearray()
    while True:
        part = await upload.read(CHUNK)
        if not part:
            break
        if len(buf) + len(part) > limit:
            raise _too_big(limit)
        buf.extend(part)
    return bytes(buf)
