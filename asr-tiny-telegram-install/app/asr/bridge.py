# -*- coding: utf-8 -*-
"""Мост к tinyasr (Rust) поверх общего ProcBridge.

Протокол (stdin/stdout, поля через TAB):

    hello
    load       <id> <model.tzf> <threads>
    transcribe <id> <pcm.f32> <langs_csv> <beam>
    quit

Ответ: {"ok":true,...} или {"ok":false,"error":"..."}.
"""

from __future__ import annotations

from typing import Any

from bridge_base import BridgeError, ProcBridge

__all__ = ["BridgeError", "TinyAsrBridge"]


class TinyAsrBridge(ProcBridge):
    name = "tinyasr-bridge"
    timeout_env = "ASR_BRIDGE_TIMEOUT_SECONDS"
    default_timeout = 3600.0

    def __init__(self, binary: str) -> None:
        self._model: tuple[str, str, int] | None = None
        super().__init__(binary)

    def _after_start(self) -> None:
        if self._model:
            model_id, path, threads = self._model
            data = self._send(["load", model_id, path, str(max(1, threads))])
            if not data.get("ok"):
                raise BridgeError(f"не удалось перезагрузить модель {path}: {data.get('error')}")

    def load(self, model_id: str, path: str, threads: int) -> list[str]:
        data = self.call(["load", model_id, path, str(max(1, threads))])
        self._model = (model_id, path, max(1, threads))
        return list(data.get("langs") or [])

    def transcribe(self, model_id: str, pcm_path: str, langs: str, beam: int) -> dict[str, Any]:
        return self.call(["transcribe", model_id, pcm_path, langs, str(max(1, beam))])
