# -*- coding: utf-8 -*-
"""Whisper large-v3-turbo + Silero VAD на whisper.cpp (CLI)."""
from __future__ import annotations

import glob
import json
import logging
import os
import subprocess
import tempfile
import threading
import time
import wave
from pathlib import Path
from typing import Any, Optional

import numpy as np

from .config import Settings
from .pipeline import PackedChunk, Span, deduplicate_adjacent, join_text, map_segment_milliseconds, plan_chunks
from .vad import OnnxSileroVad

logger = logging.getLogger("shield-whisper-cpp")


def _write_wav(path: str, pcm: np.ndarray) -> None:
    data = np.clip(pcm, -1.0, 1.0)
    pcm16 = (data * 32767.0).astype("<i2")
    with wave.open(path, "wb") as target:
        target.setnchannels(1)
        target.setsampwidth(2)
        target.setframerate(16000)
        target.writeframes(pcm16.tobytes())


class WhisperCppEngine:
    def __init__(self) -> None:
        self.onnx_vad: Optional[OnnxSileroVad] = None
        self.vad_backend: str = "onnx"
        self.backend: Optional[str] = None
        self.version: str = os.getenv("WHISPER_CPP_VERSION", "unknown")
        self.ready = False
        self.fatal: Optional[str] = None
        self._proc_lock = threading.Lock()
        self._current: Optional[subprocess.Popen] = None

    def _resolve_backend(self) -> str:
        requested = Settings.BACKEND
        if requested == "cuda":
            return "cuda"
        if requested == "cpu":
            return "cpu"
        # auto: probe for nvidia GPU devices inside the container
        if glob.glob("/dev/nvidia*"):
            logger.info("AC_BACKEND=auto: NVIDIA GPU detected, using CUDA")
            return "cuda"
        logger.info("AC_BACKEND=auto: no NVIDIA GPU devices, using CPU")
        return "cpu"

    def load(self) -> None:
        self.backend = self._resolve_backend()
        model_path = Path(Settings.MODEL_PATH)
        cli_path = Path(Settings.WHISPER_CLI)
        vad_path = Path(Settings.VAD_ONNX_PATH)
        if not model_path.is_file():
            raise FileNotFoundError(f"ASR model not found: {model_path}")
        if not cli_path.is_file():
            raise FileNotFoundError(f"whisper-cli not found: {cli_path}")
        if not vad_path.is_file():
            raise FileNotFoundError(f"Silero VAD ONNX model not found: {vad_path}")
        version_file = Path(Settings.WHISPER_VERSION_FILE)
        if version_file.is_file():
            self.version = version_file.read_text(encoding="utf-8").strip()
        self.onnx_vad = OnnxSileroVad(str(vad_path), n_threads=Settings.VAD_THREADS)
        logger.info(
            "whisper.cpp %s ready: model=%s backend=%s (requested=%s) threads=%d beam=%d best_of=%d vad=onnx",
            self.version,
            Settings.MODEL_NAME,
            self.backend,
            Settings.BACKEND,
            Settings.THREADS,
            Settings.BEAM_SIZE,
            Settings.BEST_OF,
        )
        self.ready = True

    def close(self) -> None:
        self.ready = False
        self.onnx_vad = None

    def cancel_active(self) -> None:
        with self._proc_lock:
            proc = self._current
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
            except Exception:
                pass

    def _speech_spans(self, pcm: np.ndarray, vad_parameters: dict[str, Any]) -> list[Span]:
        assert self.onnx_vad is not None
        return [Span(s, e) for s, e in self.onnx_vad.speech_spans(pcm, vad_parameters)]

    @staticmethod
    def _packed_audio(pcm: np.ndarray, chunk: PackedChunk) -> np.ndarray:
        if len(chunk.spans) == 1:
            span = chunk.spans[0]
            return np.ascontiguousarray(pcm[span.start:span.end], dtype=np.float32)
        return np.ascontiguousarray(
            np.concatenate([pcm[s.start:s.end] for s in chunk.spans]),
            dtype=np.float32,
        )

    def _run_cli(
        self,
        wav_path: str,
        out_base: str,
        *,
        language: Optional[str],
        task: str,
        initial_prompt: Optional[str],
        full_json: bool,
        detect_only: bool = False,
    ) -> dict[str, Any]:
        cmd = [
            Settings.WHISPER_CLI,
            "--model", Settings.MODEL_PATH,
            "--file", wav_path,
            "--threads", str(Settings.THREADS),
            "--language", language or "auto",
            "--no-prints",
            "--beam-size", str(Settings.BEAM_SIZE),
            "--best-of", str(Settings.BEST_OF),
            "--max-context", "0" if not Settings.CONDITION_ON_PREV else "-1",
            "--temperature", str(Settings.TEMPERATURE),
            "--temperature-inc", str(Settings.TEMPERATURE_INC),
            "--entropy-thold", str(Settings.COMPRESSION_RATIO_THOLD),
            "--logprob-thold", str(Settings.LOGPROB_THOLD),
            "--no-speech-thold", str(Settings.NO_SPEECH_THOLD),
            "--output-file", out_base,
        ]
        if Settings.BACKEND == "cpu" or self.backend == "cpu":
            cmd.append("--no-gpu")
        if task == "translate":
            cmd.append("--translate")
        if initial_prompt:
            cmd.extend(["--prompt", initial_prompt])
        if detect_only:
            cmd.append("--no-timestamps")
        else:
            cmd.append("--output-json-full" if full_json else "--output-json")

        def _spawn(extra: list[str]) -> tuple[int, bytes, bytes]:
            full_cmd = cmd + extra
            with self._proc_lock:
                proc = subprocess.Popen(full_cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                self._current = proc
            try:
                out, err = proc.communicate(timeout=Settings.INFER_TIMEOUT_SEC)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.communicate()
                raise TimeoutError("whisper.cpp inference timed out")
            finally:
                with self._proc_lock:
                    self._current = None
            return proc.returncode, out, err

        returncode, stdout, stderr = _spawn([])
        if returncode != 0 and self.backend == "cuda":
            detail = (stderr or stdout).decode("utf-8", errors="replace").strip()
            logger.warning(
                "whisper-cli CUDA run failed (rc=%d), retrying with --no-gpu: %s",
                returncode,
                detail[-400:],
            )
            self.backend = "cpu"
            returncode, stdout, stderr = _spawn(["--no-gpu"])
        if returncode != 0:
            detail = (stderr or stdout).decode("utf-8", errors="replace").strip()
            raise RuntimeError(f"whisper-cli failed ({returncode}): {detail[-800:]}")

        json_path = out_base + ".json"
        try:
            with open(json_path, "r", encoding="utf-8") as source:
                return json.load(source)
        except (OSError, json.JSONDecodeError) as exc:
            raise RuntimeError(f"cannot read whisper-cli JSON output: {exc}") from exc

    @staticmethod
    def _result_language(data: dict[str, Any]) -> Optional[str]:
        lang = (data.get("result") or {}).get("language")
        return lang or None

    @staticmethod
    def _segments_from_json(data: dict[str, Any], chunk: PackedChunk) -> list[dict[str, Any]]:
        segments: list[dict[str, Any]] = []
        for item in data.get("transcription") or []:
            text = str(item.get("text", "")).strip()
            if not text:
                continue
            offsets = item.get("offsets") or {}
            t0 = int(offsets.get("from", 0))
            t1 = int(offsets.get("to", t0))
            start, end = map_segment_milliseconds(t0, t1, chunk.pieces)
            segments.append({"start": start, "end": max(start, end), "text": text})
        if not segments:
            fallback = " ".join(str(item.get("text", "")).strip() for item in data.get("transcription") or []).strip()
            if fallback:
                segments.append(
                    {
                        "start": chunk.pieces[0].source_start / 16000.0,
                        "end": chunk.pieces[-1].source_end / 16000.0,
                        "text": fallback,
                    }
                )
        return segments

    @staticmethod
    def _words_from_json(data: dict[str, Any], chunk: PackedChunk) -> list[dict[str, Any]]:
        words: list[dict[str, Any]] = []
        for item in data.get("transcription") or []:
            tokens = item.get("tokens") or []
            current_text = ""
            current_start: Optional[int] = None
            current_end: Optional[int] = None
            for token in tokens:
                raw = str(token.get("text", ""))
                if not raw.strip() or (raw.strip().startswith("[_") and raw.strip().endswith("]")):
                    continue
                offsets = token.get("offsets") or {}
                t0 = int(offsets.get("from", 0))
                t1 = int(offsets.get("to", t0))
                if raw[:1].isspace() and current_text.strip():
                    start, end = map_segment_milliseconds(current_start or t0, current_end or t1, chunk.pieces)
                    words.append({"start": start, "end": max(start, end), "word": current_text.strip()})
                    current_text, current_start, current_end = "", None, None
                current_text += raw
                if current_start is None:
                    current_start = t0
                current_end = t1
            if current_text.strip():
                start, end = map_segment_milliseconds(current_start or 0, current_end or current_start or 0, chunk.pieces)
                words.append({"start": start, "end": max(start, end), "word": current_text.strip()})
        return words

    def transcribe(
        self,
        pcm: np.ndarray,
        *,
        language: Optional[str],
        task: str,
        initial_prompt: Optional[str],
        vad_filter: bool,
        vad_parameters: dict[str, Any],
        word_timestamps: bool,
    ) -> dict[str, Any]:
        if not self.ready:
            raise RuntimeError("engine is not ready")
        started = time.perf_counter()
        duration = len(pcm) / 16000.0
        base = {
            "language": language or "unknown",
            "inference_seconds": 0.0,
            "chunks": 0,
            "vad_audio_seconds": 0.0,
            "no_speech": False,
            "warnings": [],
        }
        if len(pcm) < 800:
            base.update(text="", segments=[], no_speech=True)
            base["inference_seconds"] = time.perf_counter() - started
            return base

        max_samples = int(Settings.CHUNK_SECONDS * 16000)
        if vad_filter:
            spans = self._speech_spans(pcm, vad_parameters)
            if not spans:
                base.update(text="", segments=[], no_speech=True)
                base["inference_seconds"] = time.perf_counter() - started
                return base
            chunks = plan_chunks(spans, len(pcm), max_samples, pcm=pcm)
        else:
            chunks = plan_chunks([Span(0, len(pcm))], len(pcm), max_samples, pcm=pcm)

        detected = language
        segments: list[dict[str, Any]] = []
        words: list[dict[str, Any]] = []
        warnings: list[str] = []

        with tempfile.TemporaryDirectory(prefix="shield_wcpp_", dir=Settings.TMP_DIR if os.path.isdir(Settings.TMP_DIR) else None) as workdir:
            for index, chunk in enumerate(chunks):
                packed = self._packed_audio(pcm, chunk)
                wav_path = os.path.join(workdir, f"chunk_{index:03d}.wav")
                out_base = os.path.join(workdir, f"chunk_{index:03d}")
                _write_wav(wav_path, packed)
                run_language = detected if detected not in (None, "", "auto", "unknown") else None
                try:
                    data = self._run_cli(
                        wav_path,
                        out_base,
                        language=run_language,
                        task=task,
                        initial_prompt=initial_prompt,
                        full_json=word_timestamps,
                    )
                except TimeoutError:
                    raise
                lang = self._result_language(data)
                if lang and lang != "unknown":
                    detected = lang
                chunk_segments = self._segments_from_json(data, chunk)
                segments.extend(chunk_segments)
                if word_timestamps:
                    words.extend(self._words_from_json(data, chunk))

        segments, dropped = deduplicate_adjacent(segments)
        if dropped:
            warnings.append(f"adjacent_repetitions_dropped:{dropped}")
        final_text = join_text(s["text"] for s in segments)
        elapsed = time.perf_counter() - started
        return {
            "text": final_text,
            "segments": segments,
            "words": words if word_timestamps else None,
            "language": detected or "unknown",
            "inference_seconds": elapsed,
            "chunks": len(chunks),
            "vad_audio_seconds": sum(c.packed_samples for c in chunks) / 16000.0,
            "no_speech": not bool(final_text),
            "warnings": warnings,
            "duration_seconds": duration,
            "word_timestamps_requested": word_timestamps,
        }

    def detect_language(self, pcm: np.ndarray) -> dict[str, Any]:
        if not self.ready:
            raise RuntimeError("engine is not ready")
        started = time.perf_counter()
        spans = self._speech_spans(pcm, Settings.VAD_PARAMETERS)
        if not spans:
            return {"code": "unknown", "no_speech": True, "inference_seconds": time.perf_counter() - started}
        chunks = plan_chunks(spans, len(pcm), int(Settings.CHUNK_SECONDS * 16000), pcm=pcm)
        packed = self._packed_audio(pcm, chunks[0])
        with tempfile.TemporaryDirectory(prefix="shield_wcpp_", dir=Settings.TMP_DIR if os.path.isdir(Settings.TMP_DIR) else None) as workdir:
            wav_path = os.path.join(workdir, "detect.wav")
            out_base = os.path.join(workdir, "detect")
            _write_wav(wav_path, packed)
            data = self._run_cli(
                wav_path,
                out_base,
                language=None,
                task="transcribe",
                initial_prompt=None,
                full_json=False,
                detect_only=True,
            )
        return {
            "code": self._result_language(data) or "unknown",
            "confidence": None,
            "no_speech": False,
            "inference_seconds": time.perf_counter() - started,
        }

    def runtime_info(self) -> dict[str, Any]:
        return {
            "backend": self.backend or Settings.BACKEND,
            "requested_backend": Settings.BACKEND,
            "engine_version": self.version,
            "beam_size": Settings.BEAM_SIZE,
            "best_of": Settings.BEST_OF,
            "threads": Settings.THREADS,
            "condition_on_previous_text": Settings.CONDITION_ON_PREV,
            "temperature": Settings.TEMPERATURE,
            "temperature_increment": Settings.TEMPERATURE_INC,
            "no_speech_threshold": Settings.NO_SPEECH_THOLD,
            "compression_ratio_threshold": Settings.COMPRESSION_RATIO_THOLD,
            "logprob_threshold": Settings.LOGPROB_THOLD,
            "vad_backend": self.vad_backend,
            "vad_model": "silero-vad-v6-onnx",
        }
