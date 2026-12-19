# -*- coding: utf-8 -*-
"""Мост к tinylid (Rust) поверх общего ProcBridge.

Протокол (stdin/stdout, поля через TAB):

    hello
    load   <tinylid.bin>
    detect <pcm.f32> <langs_csv> <top_n>
    quit

Ответ: {"ok":true,...} или {"ok":false,"error":"..."}.
"""

from __future__ import annotations

from typing import Any

from bridge_base import BridgeError, ProcBridge

__all__ = ["BridgeError", "TinyLidBridge"]


class TinyLidBridge(ProcBridge):
    name = "tinylid-bridge"
    timeout_env = "LID_BRIDGE_TIMEOUT_SECONDS"
    default_timeout = 300.0

    def __init__(self, binary: str) -> None:
        self._model_path: str | None = None
        super().__init__(binary)

    def _after_start(self) -> None:
        if self._model_path:
            data = self._send(["load", self._model_path])
            if not data.get("ok"):
                raise BridgeError(f"не удалось перезагрузить модель {self._model_path}: {data.get('error')}")

    def load(self, path: str) -> list[str]:
        data = self.call(["load", path])
        self._model_path = path
        return list(data.get("langs") or [])

    def detect(self, pcm_path: str, candidates: str = "", top_n: int = 10) -> dict[str, Any]:
        return self.call(["detect", pcm_path, candidates, str(max(1, top_n))])
