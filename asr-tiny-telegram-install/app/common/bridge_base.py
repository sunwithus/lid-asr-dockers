# -*- coding: utf-8 -*-
"""Долгоживущий процесс-мост к Rust-движку: одна команда — одна JSON-строка.

Общая часть для tinyasr и tinylid:
  * stdin/stdout, поля через TAB, ответ — одна JSON-строка;
  * ответ читает отдельный поток, поэтому запрос не может зависнуть навсегда:
    по таймауту процесс сбрасывается и поднимается заново;
  * stderr моста пишется в лог (паники Rust больше не теряются);
  * ping() — дешёвая проверка живости для /health.
"""

from __future__ import annotations

import json
import logging
import os
import queue
import subprocess
import threading
from typing import Any, Iterable


class BridgeError(RuntimeError):
    def __init__(self, message: str, retryable: bool = False) -> None:
        super().__init__(message)
        self.retryable = retryable


class ProcBridge:
    """Базовый мост. Наследники задают имя, таймаут и команды."""

    name = "tiny-bridge"
    timeout_env = "BRIDGE_TIMEOUT_SECONDS"
    default_timeout = 600.0
    ping_timeout = 5.0

    def __init__(self, binary: str, timeout: float | None = None) -> None:
        self._binary = binary
        self._timeout = timeout if timeout else self._env_timeout()
        self._proc: subprocess.Popen[str] | None = None
        self._lock = threading.Lock()
        self._queue: queue.Queue[dict[str, Any] | None] = queue.Queue()
        self.log = logging.getLogger(self.name)
        self._start()

    # ---- настройки ----

    def _env_timeout(self) -> float:
        try:
            v = float(os.environ.get(self.timeout_env, str(self.default_timeout)))
            return v if v > 0 else self.default_timeout
        except ValueError:
            return self.default_timeout

    # ---- процесс ----

    def _start(self) -> None:
        self.log.info("Запуск моста: %s (таймаут ответа %.0f с)", self._binary, self._timeout)
        q: queue.Queue[dict[str, Any] | None] = queue.Queue()
        try:
            proc = subprocess.Popen(
                [self._binary],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
            )
        except OSError as e:
            raise BridgeError(f"не удалось запустить мост {self._binary}: {e}") from e

        self._proc = proc
        self._queue = q
        threading.Thread(target=self._pump_stdout, args=(proc, q), daemon=True).start()
        threading.Thread(target=self._pump_stderr, args=(proc,), daemon=True).start()

        hello = self._send(["hello"], timeout=min(60.0, self._timeout))
        if not hello.get("ok"):
            raise BridgeError(f"мост не отвечает: {hello.get('error')}")
        self.log.info("Мост готов: protocol=%s engine=%s", hello.get("protocol"), hello.get("engine"))
        self._after_start()

    def _after_start(self) -> None:
        """Хук: восстановить состояние (загрузить модель) после старта/перезапуска."""

    def _pump_stdout(self, proc: subprocess.Popen[str], q: queue.Queue) -> None:
        try:
            if proc.stdout is None:
                return
            for line in proc.stdout:
                line = line.strip()
                if not line:
                    continue
                try:
                    q.put(json.loads(line))
                except json.JSONDecodeError:
                    self.log.error("некорректная строка моста: %r", line[:300])
                    q.put({"ok": False, "error": f"некорректный ответ моста: {line[:200]!r}"})
        except Exception:  # noqa: BLE001 - поток-читатель не должен падать
            pass
        finally:
            q.put(None)

    def _pump_stderr(self, proc: subprocess.Popen[str]) -> None:
        try:
            if proc.stderr is None:
                return
            for line in proc.stderr:
                line = line.rstrip()
                if line:
                    self.log.warning("мост stderr: %s", line)
        except Exception:  # noqa: BLE001
            pass

    def _kill(self) -> None:
        proc = self._proc
        self._proc = None
        if proc is None:
            return
        try:
            if proc.poll() is None:
                proc.kill()
        except Exception:  # noqa: BLE001
            pass
        try:
            proc.wait(timeout=5)
        except Exception:  # noqa: BLE001
            pass

    def _send(self, fields: Iterable[str], timeout: float | None = None) -> dict[str, Any]:
        proc = self._proc
        if proc is None or proc.stdin is None:
            raise BridgeError("мост не запущен", retryable=True)
        limit = timeout if timeout else self._timeout
        line = "\t".join(str(f) for f in fields)
        try:
            proc.stdin.write(line + "\n")
            proc.stdin.flush()
        except OSError as e:
            self._kill()
            raise BridgeError(f"мост не принимает команды: {e}", retryable=True) from e

        try:
            reply = self._queue.get(timeout=limit)
        except queue.Empty:
            self._kill()
            raise BridgeError(f"мост не ответил за {limit:.0f} с — процесс сброшен и будет перезапущен")

        if reply is None:
            code = proc.poll()
            self._kill()
            raise BridgeError(f"мост завершился (код {code})", retryable=True)
        return reply

    def call(self, fields: Iterable[str]) -> dict[str, Any]:
        """Команда с проверкой ok; при падении процесса — перезапуск и повтор загрузки модели."""
        fields = list(fields)
        with self._lock:
            for attempt in (1, 2):
                if self._proc is None or self._proc.poll() is not None:
                    if self._proc is not None:
                        self.log.warning("Мост упал (код %s), перезапуск", self._proc.returncode)
                    self._start()
                try:
                    data = self._send(fields)
                except BridgeError as e:
                    # повторяем только если команда точно не выполнялась (процесс умер до ответа)
                    if attempt == 1 and e.retryable:
                        continue
                    raise
                if not data.get("ok"):
                    raise BridgeError(str(data.get("error") or "неизвестная ошибка"))
                return data
        raise BridgeError("мост недоступен")

    # ---- служебное ----

    def ping(self, timeout: float | None = None) -> bool:
        """Живость моста. Если мост занят работой — считаем живым (не мешаем)."""
        if not self._lock.acquire(blocking=False):
            return True
        try:
            if self._proc is None or self._proc.poll() is not None:
                try:
                    self._start()
                except BridgeError as e:
                    self.log.error("Мост не поднимается: %s", e)
                    return False
            try:
                data = self._send(["hello"], timeout=timeout or self.ping_timeout)
            except BridgeError as e:
                self.log.error("Мост не отвечает на ping: %s", e)
                return False
            return bool(data.get("ok"))
        finally:
            self._lock.release()

    def close(self) -> None:
        with self._lock:
            proc = self._proc
            self._proc = None
            if proc is None:
                return
            try:
                if proc.poll() is None and proc.stdin is not None:
                    proc.stdin.write("quit\n")
                    proc.stdin.flush()
            except Exception:  # noqa: BLE001
                pass
            try:
                proc.wait(timeout=5)
            except Exception:  # noqa: BLE001
                try:
                    proc.kill()
                except Exception:  # noqa: BLE001
                    pass
