# -*- coding: utf-8 -*-
"""JSON-ошибки Shield ASR API: {"error":{"code","message"}}."""

from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException


def shield_error_response(status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse(status_code=status, content={"error": {"code": code, "message": message}})


def _status_to_code(status: int) -> str:
    if status == 501:
        return "not_supported"
    if status == 422 or status == 400:
        return "bad_request"
    if status == 404:
        return "not_found"
    if status == 413:
        return "payload_too_large"
    if status == 503:
        return "unavailable"
    if status >= 500:
        return "internal_error"
    return "bad_request"


def register_shield_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(StarletteHTTPException)
    async def shield_http_exception_handler(_request: Request, exc: StarletteHTTPException):
        detail = exc.detail
        if isinstance(detail, dict) and "error" in detail:
            return JSONResponse(status_code=exc.status_code, content=detail)
        message = detail if isinstance(detail, str) else str(detail)
        return shield_error_response(exc.status_code, _status_to_code(exc.status_code), message)

    @app.exception_handler(RequestValidationError)
    async def shield_validation_handler(_request: Request, exc: RequestValidationError):
        parts = []
        for err in exc.errors():
            loc = ".".join(str(x) for x in err.get("loc", ()))
            parts.append(f"{loc}: {err.get('msg', 'invalid')}")
        message = "; ".join(parts) if parts else "validation error"
        return shield_error_response(400, "bad_request", message)

    @app.exception_handler(Exception)
    async def shield_unhandled_handler(_request: Request, exc: Exception):
        # Keep the Shield JSON error shape even for failures outside the
        # endpoint try/except blocks (middleware, static files, ASGI parse).
        print(
            f"[shield] unhandled {type(exc).__name__}: {exc}",
            flush=True,
        )
        return shield_error_response(500, "internal_error", "internal server error")
