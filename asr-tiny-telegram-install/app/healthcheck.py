# -*- coding: utf-8 -*-
"""Проверка /health для контейнера с одним образом и разными SERVICE.

Проверяется не только HTTP-код, но и поле status == "ok" в JSON
(health = liveness моста: зависший Rust-процесс даёт status="error").
"""

from __future__ import annotations

import json
import os
import sys
import urllib.request


def _check(port: str) -> None:
    url = f"http://127.0.0.1:{port}/health"
    with urllib.request.urlopen(url, timeout=10) as response:
        body = response.read()
        if response.status != 200:
            raise RuntimeError(f"{url}: HTTP {response.status}")
    try:
        data = json.loads(body)
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError(f"{url}: не JSON ({exc})") from exc
    if data.get("status") != "ok":
        raise RuntimeError(f"{url}: status={data.get('status')!r} (мост не отвечает)")


def main() -> int:
    service = (os.environ.get("SERVICE") or "asr").strip().lower()
    try:
        if service in ("both", "all"):
            for port in (os.environ.get("PORT_ASR", "9004"), os.environ.get("PORT_LID", "8012")):
                _check(port)
        elif service in ("lid", "langid"):
            _check(os.environ.get("PORT") or os.environ.get("PORT_LID") or "8012")
        else:
            _check(os.environ.get("PORT") or os.environ.get("PORT_ASR") or "9004")
    except Exception as exc:  # noqa: BLE001 - healthcheck: любая ошибка = unhealthy
        print(f"unhealthy: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
