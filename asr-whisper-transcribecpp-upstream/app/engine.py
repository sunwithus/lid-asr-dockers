# -*- coding: utf-8 -*-
"""Whisper large-v3-turbo + Silero VAD на официальном Python API transcribe.cpp."""
from __future__ import annotations

import logging
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Optional

import numpy as np
import transcribe_cpp as tc

from .config import Settings
from .pipeline import PackedChunk, Span, deduplicate_adjacent, join_text, map_segment_milliseconds, plan_chunks
from .vad import OnnxSileroVad, native_vad_options, normalize_vad_parameters

logger = logging.getLogger("shield-transcribe-cpp")


class TranscribeEngine:
    def __init__(self) -> None:
        self.model: Optional[tc.Model] = None
        self.vad_model: Optional[tc.Model] = None
        self.onnx_vad: Optional[OnnxSileroVad] = None
        self.vad_backend: str = "native"
        self.capabilities: Optional[tc.Capabilities] = None
        self.backend: Optional[str] = None
        self.ready = False
        self.fatal: Optional[str] = None
        self._active_lock = threading.Lock()
        self._active_sessions: set[tc.Session] = set()

    @staticmethod
    def _load_asr_model(model_path: Path) -> tuple[tc.Model, str]:
        requested = Settings.BACKEND
        if requested != "auto":
            return tc.Model(model_path, backend=requested), requested
        if not tc.backend_available("cuda"):
            logger.info("AC_BACKEND=auto: no CUDA device detected; using CPU")
            return tc.Model(model_path, backend="cpu"), "cpu"
        try:
            return tc.Model(model_path, backend="cuda"), "cuda"
        except (tc.BackendError, tc.OutOfMemory) as exc:
            logger.warning("AC_BACKEND=auto: CUDA load failed (%s); falling back to CPU", exc)
            return tc.Model(model_path, backend="cpu"), "cpu"

    def load(self) -> None:
        model_path = Path(Settings.MODEL_PATH)
        vad_onnx_path = Path(Settings.VAD_ONNX_PATH)
        vad_gguf_path = Path(Settings.VAD_PATH)
        if not model_path.is_file():
            raise FileNotFoundError(f"ASR model not found: {model_path}")
        if Settings.VAD_BACKEND in ("auto", "onnx") and vad_onnx_path.is_file():
            self.onnx_vad = OnnxSileroVad(str(vad_onnx_path), n_threads=Settings.VAD_THREADS)
            self.vad_backend = "onnx"
            logger.info("VAD ready: Silero v6 ONNX (%s)", vad_onnx_path)
        elif Settings.VAD_BACKEND == "onnx":
            raise FileNotFoundError(f"ONNX Silero VAD model not found: {vad_onnx_path}")
        else:
            if not vad_gguf_path.is_file():
                raise FileNotFoundError(f"Silero VAD model not found: {vad_gguf_path}")
            self.vad_model = tc.Model(vad_gguf_path, backend="cpu")
            self.vad_backend = "native"
            logger.info("VAD ready: native transcribe.cpp (%s)", vad_gguf_path)

        devices = tc.backends()
        logger.info(
            "transcribe.cpp %s (%s), provider=%s, devices=%s",
            tc.native_version(),
            tc.native_commit(),
            tc.native_provider(),
            [(d.name, d.kind, d.device_id) for d in devices],
        )
        self.model, self.backend = self._load_asr_model(model_path)
        self.capabilities = self.model.capabilities
        if self.capabilities.native_sample_rate != 16000:
            raise RuntimeError("Whisper model must use 16 kHz input")
        logger.info(
            "ASR ready: model=%s backend=%s (requested=%s) threads=%d languages=%d translate=%s timestamps=%s",
            Settings.MODEL_NAME,
            self.backend,
            Settings.BACKEND,
            Settings.THREADS,
            len(self.capabilities.languages),
            self.capabilities.supports_translate,
            self.capabilities.max_timestamp_kind,
        )
        self.ready = True

    def close(self) -> None:
        self.ready = False
        for model in (self.vad_model, self.model):
            if model is not None:
                try:
                    model.close()
                except Exception:
                    pass
        self.vad_model = None
        self.onnx_vad = None
        self.model = None
        self.backend = None
        self.vad_backend = "native"

    def cancel_active(self) -> None:
        with self._active_lock:
            sessions = list(self._active_sessions)
        for session in sessions:
            try:
                session.cancel()
            except Exception:
                pass

    @contextmanager
    def _session(self):
        assert self.model is not None
        session = self.model.session(n_threads=Settings.THREADS, kv_type=Settings.KV_TYPE)
        with self._active_lock:
            self._active_sessions.add(session)
        try:
            yield session
        finally:
            with self._active_lock:
                self._active_sessions.discard(session)
            session.close()

    def _whisper_options(self, initial_prompt: Optional[str]) -> tc.WhisperRunOptions:
        return tc.WhisperRunOptions(
            initial_prompt=initial_prompt or None,
            condition_on_prev_tokens=Settings.CONDITION_ON_PREV,
            temperature=Settings.TEMPERATURE,
            temperature_inc=Settings.TEMPERATURE_INC,
            compression_ratio_thold=Settings.COMPRESSION_RATIO_THOLD,
            logprob_thold=Settings.LOGPROB_THOLD,
            no_speech_thold=Settings.NO_SPEECH_THOLD,
            max_prev_context_tokens=0 if not Settings.CONDITION_ON_PREV else None,
            max_initial_timestamp=1.0,
        )

    def _speech_spans(self, pcm: np.ndarray, vad_parameters: dict[str, Any]) -> list[Span]:
        if self.onnx_vad is not None:
            return [Span(s, e) for s, e in self.onnx_vad.speech_spans(pcm, vad_parameters)]
        assert self.vad_model is not None
        with self.vad_model.vad_session(n_threads=Settings.VAD_THREADS) as session:
            result = session.run(pcm, **native_vad_options(vad_parameters))
        return [Span(s.start_sample, s.end_sample) for s in result.segments]

    @staticmethod
    def _packed_audio(pcm: np.ndarray, chunk: PackedChunk) -> np.ndarray:
        if len(chunk.spans) == 1:
            span = chunk.spans[0]
            return np.ascontiguousarray(pcm[span.start:span.end], dtype=np.float32)
        return np.ascontiguousarray(
            np.concatenate([pcm[s.start:s.end] for s in chunk.spans]),
            dtype=np.float32,
        )

    @staticmethod
    def _segments_from_native(result: tc.Result, chunk: PackedChunk) -> list[dict[str, Any]]:
        segments: list[dict[str, Any]] = []
        for segment in result.segments:
            text = segment.text.strip()
            if not text:
                continue
            start, end = map_segment_milliseconds(segment.t0_ms, segment.t1_ms, chunk.pieces)
            segments.append({"start": start, "end": max(start, end), "text": text})
        if not segments and result.text.strip():
            segments.append(
                {
                    "start": chunk.pieces[0].source_start / 16000.0,
                    "end": chunk.pieces[-1].source_end / 16000.0,
                    "text": result.text.strip(),
                }
            )
        return segments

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
        if len(pcm) < 800:  # менее 50 мс — не отправляем в VAD/Whisper
            base.update(text="", segments=[], no_speech=True)
            base["inference_seconds"] = time.perf_counter() - started
            return base

        if vad_filter:
            spans = self._speech_spans(pcm, vad_parameters)
            if not spans:
                base.update(text="", segments=[], no_speech=True)
                base["inference_seconds"] = time.perf_counter() - started
                return base
            max_samples = int(Settings.CHUNK_SECONDS * 16000)
            chunks = plan_chunks(spans, len(pcm), max_samples, pcm=pcm)
        else:
            # Без VAD длинную запись тоже нельзя отправлять в Whisper целиком:
            # модель работает с окнами до 30 секунд.
            max_samples = int(Settings.CHUNK_SECONDS * 16000)
            chunks = plan_chunks([Span(0, len(pcm))], len(pcm), max_samples, pcm=pcm)

        detected = language
        texts: list[str] = []
        segments: list[dict[str, Any]] = []
        warnings: list[str] = []
        native_compute_ms = 0.0

        with self._session() as session:
            for index, chunk in enumerate(chunks):
                packed = self._packed_audio(pcm, chunk)
                run_language = detected if detected not in (None, "", "auto", "unknown") else None
                try:
                    result = session.run(
                        packed,
                        task=task,
                        language=run_language,
                        timestamps="segment",
                        family=self._whisper_options(initial_prompt),
                    )
                    truncated = False
                except tc.OutputTruncated as exc:
                    # OutputRepetition — частный случай. Сохраняем только уже
                    # материализованный движком текст и явно сообщаем в meta.
                    truncated = True
                    warning = "output_repetition_stopped" if isinstance(exc, tc.OutputRepetition) else "output_truncated"
                    warnings.append(warning)
                    logger.warning("Whisper chunk %d: %s", index + 1, warning)
                    result = getattr(exc, "partial_result", None)
                    if result is None:
                        continue

                if result.language and result.language != "unknown":
                    detected = result.language
                native_compute_ms += result.timings.mel_ms + result.timings.encode_ms + result.timings.decode_ms
                chunk_segments = self._segments_from_native(result, chunk)
                if truncated:
                    chunk_segments, dropped = deduplicate_adjacent(chunk_segments)
                    if dropped:
                        warnings.append(f"adjacent_repetitions_dropped:{dropped}")
                    chunk_text = join_text(s["text"] for s in chunk_segments)
                else:
                    chunk_text = result.text.strip()
                if chunk_text:
                    texts.append(chunk_text)
                segments.extend(chunk_segments)

        # Точные повторы на стыках окон почти всегда артефакт склейки.
        # Фильтр консервативный: только подряд идущие полные сегменты.
        segments, dropped = deduplicate_adjacent(segments)
        if dropped:
            warnings.append(f"adjacent_repetitions_dropped:{dropped}")
        final_text = join_text(s["text"] for s in segments)

        elapsed = time.perf_counter() - started
        return {
            "text": final_text,
            "segments": segments,
            "language": detected or "unknown",
            "inference_seconds": elapsed,
            "native_compute_seconds": native_compute_ms / 1000.0,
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
        with self._session() as session:
            result = session.run(
                packed,
                task="transcribe",
                language=None,
                timestamps="none",
                family=self._whisper_options(None),
            )
        return {
            "code": result.language or "unknown",
            "confidence": None,
            "no_speech": False,
            "inference_seconds": time.perf_counter() - started,
        }

    def runtime_info(self) -> dict[str, Any]:
        return {
            "backend": self.backend or Settings.BACKEND,
            "requested_backend": Settings.BACKEND,
            "engine_version": tc.native_version(),
            "engine_commit": tc.native_commit(),
            "native_provider": tc.native_provider(),
            "kv_type": Settings.KV_TYPE,
            "threads": Settings.THREADS,
            "condition_on_previous_text": Settings.CONDITION_ON_PREV,
            "temperature": Settings.TEMPERATURE,
            "temperature_increment": Settings.TEMPERATURE_INC,
            "no_speech_threshold": Settings.NO_SPEECH_THOLD,
            "compression_ratio_threshold": Settings.COMPRESSION_RATIO_THOLD,
            "logprob_threshold": Settings.LOGPROB_THOLD,
            "vad_backend": self.vad_backend,
            "vad_model": "silero-vad-v6-onnx" if self.vad_backend == "onnx" else "silero-vad-v6.2",
            "max_timestamp_kind": self.capabilities.max_timestamp_kind if self.capabilities else "unknown",
        }
