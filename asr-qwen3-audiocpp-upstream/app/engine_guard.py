"""Restart audiocpp_server when inference wedges.

GET /health on audio.cpp never takes the per-model lock, and busy_timeout_ms
only limits how long a *new* request waits for that lock. It does not cancel a
backend call that never returns. After hours or days a stuck CUDA/ggml submit
leaves /health green while every transcription sits on the lock until the
client gives up.

The entrypoint supervisor restarts the binary when this process SIGKILLs it.
"""
from __future__ import annotations

import asyncio
import os
import signal
import time
from typing import Optional

PIDFILE = os.environ.get("AC_PIDFILE", "/tmp/audiocpp_server.pid")


def infer_timeout_sec() -> float:
    raw = os.environ.get("AC_INFER_TIMEOUT_SEC", "").strip()
    if raw:
        try:
            return max(15.0, float(raw))
        except ValueError:
            pass
    return 90.0


def busy_timeout_ms() -> int:
    raw = os.environ.get("AC_BUSY_TIMEOUT_MS", "").strip()
    if raw:
        try:
            return max(0, int(raw))
        except ValueError:
            pass
    return int(infer_timeout_sec() * 1000)


def recycle_sec() -> float:
    raw = os.environ.get("AC_ENGINE_RECYCLE_SEC", "").strip()
    if not raw:
        return 12 * 3600.0
    try:
        return max(0.0, float(raw))
    except ValueError:
        return 12 * 3600.0


def read_server_pid() -> Optional[int]:
    try:
        text = open(PIDFILE, "r", encoding="ascii").read().strip()
    except OSError:
        return None
    try:
        pid = int(text)
    except ValueError:
        return None
    return pid if pid > 0 else None


def _is_audiocpp(pid: int) -> bool:
    try:
        with open(f"/proc/{pid}/cmdline", "rb") as fh:
            cmd = fh.read()
    except OSError:
        return False
    return b"audiocpp_server" in cmd


class EngineGuard:
    def __init__(self) -> None:
        self.timeout_sec = infer_timeout_sec()
        self.recycle_after = recycle_sec()
        self.inflight_since: Optional[float] = None
        self.inflight_pid: Optional[int] = None
        self.need_ready = False
        self.fatal: Optional[str] = None
        self.server_pid: Optional[int] = None
        self.server_since = time.monotonic()
        self._last_kill = 0.0
        self._lock = asyncio.Lock()

    def begin(self) -> None:
        self.inflight_since = time.monotonic()
        self.inflight_pid = read_server_pid()

    def touch(self) -> None:
        """Refresh the stall clock. Streaming calls this as SSE bytes arrive."""
        if self.inflight_since is not None:
            self.inflight_since = time.monotonic()

    def end(self) -> None:
        self.inflight_since = None
        self.inflight_pid = None

    def note_server(self) -> None:
        pid = read_server_pid()
        if pid is None or pid == self.server_pid:
            return
        self.server_pid = pid
        self.server_since = time.monotonic()

    def poll_reason(self, *, busy: bool) -> Optional[str]:
        self.note_server()
        if self.inflight_since is not None:
            age = time.monotonic() - self.inflight_since
            if age > self.timeout_sec:
                return f"inference exceeded {self.timeout_sec:.0f}s"
            return None
        if busy or self.recycle_after <= 0:
            return None
        age = time.monotonic() - self.server_since
        if age > self.recycle_after:
            hours = self.recycle_after / 3600.0
            return f"idle recycle after {hours:.1f}h"
        return None

    async def trip(self, reason: str) -> bool:
        """SIGKILL the audiocpp_server that owns the wedged call.

        Returns True when a kill was issued. A second call within a few
        seconds is ignored so the supervisor can start the replacement
        without this process shooting it too.
        """
        async with self._lock:
            now = time.monotonic()
            self.need_ready = True
            if now - self._last_kill < 5.0:
                return False
            pid = self.inflight_pid or read_server_pid()
            self._last_kill = now
            self.server_since = now
            if pid is None:
                print(f"[shield] engine restart skipped ({reason}): no pid", flush=True)
                return False
            if not _is_audiocpp(pid):
                print(
                    f"[shield] engine restart skipped ({reason}): pid {pid} is not audiocpp_server",
                    flush=True,
                )
                return False
            sig = getattr(signal, "SIGKILL", signal.SIGTERM)
            try:
                os.kill(pid, sig)
            except ProcessLookupError:
                print(f"[shield] audiocpp_server pid {pid} already gone ({reason})", flush=True)
                return False
            except PermissionError as exc:
                self.fatal = f"cannot kill audiocpp_server pid {pid}: {exc}"
                print(f"[shield] {self.fatal}", flush=True)
                return False
            self.server_pid = None
            print(f"[shield] killed audiocpp_server pid {pid}: {reason}", flush=True)
            return True


_guard = EngineGuard()
