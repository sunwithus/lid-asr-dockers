"""sherpa-onnx offline Zipformer2 (Vosk HF models: tg, tajik, …)."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import sherpa_onnx

SR = 16000
# Длиннее ~25 с за один decode — риск OOM/деградации; VAD режет на фразы.
_VAD_LONG_SEC = float(os.environ.get("SHERPA_VAD_AUTO_SEC", "22"))


@dataclass
class ZipformerSegment:
    start: float
    end: float
    text: str


@dataclass
class ZipformerResult:
    text: str
    duration_seconds: float
    segments: list[ZipformerSegment] = field(default_factory=list)
    words: list[tuple[float, float, str]] = field(default_factory=list)


def _model_root() -> Path:
    root = Path(os.environ.get("SHERPA_MODEL_PATH", "/model")).resolve()
    if not root.is_dir():
        raise FileNotFoundError(f"SHERPA_MODEL_PATH not found: {root}")
    enc = root / "am-onnx" / "encoder.onnx"
    tok = root / "lang" / "tokens.txt"
    if not enc.is_file() or not tok.is_file():
        raise FileNotFoundError(
            f"Ожидается layout Vosk Zipformer2: {root}/am-onnx/*.onnx и lang/tokens.txt"
        )
    return root


class VadUnavailableError(RuntimeError):
    """Silero VAD для sherpa-onnx недоступен (файл битый или не ONNX)."""


def _looks_like_onnx_file(path: Path) -> bool:
    head = path.read_bytes()[:64]
    if not head or head.lstrip()[:1] in (b"<", b"{"):
        return False
    return b"<!DOCTYPE" not in head and b"<html" not in head.lower()


def _vad_path() -> Path:
    p = Path(os.environ.get("SHERPA_VAD_MODEL", "/vad/silero_vad_v6.onnx"))
    if not p.is_file():
        raise VadUnavailableError(
            f"Silero VAD not found: {p}. Run scripts/download_model.ps1 on the host."
        )
    if not _looks_like_onnx_file(p):
        raise VadUnavailableError(
            f"{p} is not a valid ONNX file (often a failed HTML download). "
            "Re-run scripts/download_model.ps1 or fetch silero_vad_v6.onnx."
        )
    return p


def _parse_vad_parameters(data: dict | None) -> dict:
    if not data:
        return {}
    out = {}
    if "threshold" in data:
        out["threshold"] = float(data["threshold"])
    if "min_silence_duration_ms" in data:
        out["min_silence_duration"] = float(data["min_silence_duration_ms"]) / 1000.0
    elif "min_silence_duration" in data:
        out["min_silence_duration"] = float(data["min_silence_duration"])
    if "min_speech_duration_ms" in data:
        out["min_speech_duration"] = float(data["min_speech_duration_ms"]) / 1000.0
    elif "min_speech_duration" in data:
        out["min_speech_duration"] = float(data["min_speech_duration"])
    if "max_speech_duration_s" in data and data["max_speech_duration_s"] is not None:
        out["max_speech_duration"] = float(data["max_speech_duration_s"])
    elif "max_speech_duration" in data:
        out["max_speech_duration"] = float(data["max_speech_duration"])
    return out


def _decode_one(recognizer: sherpa_onnx.OfflineRecognizer, audio: np.ndarray, sr: int) -> str:
    stream = recognizer.create_stream()
    stream.accept_waveform(sr, audio)
    recognizer.decode_stream(stream)
    return (stream.result.text or "").strip()


def _result_words(stream, word_timestamps: bool) -> list[tuple[float, float, str]]:
    if not word_timestamps:
        return []
    result = stream.result
    tokens = getattr(result, "tokens", None) or []
    stamps = getattr(result, "timestamps", None) or []
    if not tokens or not stamps or len(tokens) != len(stamps):
        return []
    words: list[tuple[float, float, str]] = []
    for tok, t in zip(tokens, stamps):
        w = str(tok).strip()
        if not w:
            continue
        ts = float(t)
        words.append((ts, ts, w))
    return words


class ZipformerEngine:
    engine_name = "sherpa-onnx-zipformer2"

    def __init__(self) -> None:
        self._recognizer: sherpa_onnx.OfflineRecognizer | None = None
        self._vad_checked = False
        self.model_name = os.environ.get("SHERPA_MODEL_NAME", "vosk-zipformer2")
        self.model_language = os.environ.get("MODEL_LANGUAGE", "tg").strip() or "tg"
        self.sample_rate = int(os.environ.get("SHERPA_SAMPLE_RATE", "16000"))

    def _probe_vad(self) -> None:
        vp = _parse_vad_parameters(None)
        config = sherpa_onnx.VadModelConfig()
        config.silero_vad.model = str(_vad_path())
        config.silero_vad.threshold = float(vp.get("threshold", 0.5))
        config.sample_rate = self.sample_rate
        sherpa_onnx.VoiceActivityDetector(config, buffer_size_in_seconds=5)
        self._vad_checked = True

    def load_models(self) -> None:
        root = _model_root()
        provider = os.environ.get("SHERPA_PROVIDER", "cpu").strip() or "cpu"
        threads = max(1, int(os.environ.get("SHERPA_NUM_THREADS", "4")))
        decoding = os.environ.get("SHERPA_DECODING_METHOD", "modified_beam_search").strip()
        max_paths = max(1, int(os.environ.get("SHERPA_MAX_ACTIVE_PATHS", "4")))
        feature_dim = int(os.environ.get("SHERPA_FEATURE_DIM", "80"))

        self._recognizer = sherpa_onnx.OfflineRecognizer.from_transducer(
            encoder=str(root / "am-onnx" / "encoder.onnx"),
            decoder=str(root / "am-onnx" / "decoder.onnx"),
            joiner=str(root / "am-onnx" / "joiner.onnx"),
            tokens=str(root / "lang" / "tokens.txt"),
            num_threads=threads,
            sample_rate=self.sample_rate,
            feature_dim=feature_dim,
            decoding_method=decoding,
            max_active_paths=max_paths,
            provider=provider,
            debug=os.environ.get("SHERPA_DEBUG", "0") in ("1", "true", "yes"),
        )
        try:
            self._probe_vad()
        except (VadUnavailableError, RuntimeError) as exc:
            import logging

            logging.getLogger("vosk-zipformer-asr").warning(
                "Silero VAD not loaded (%s). vad_filter=true and long audio (>%.0fs) will fail.",
                exc,
                _VAD_LONG_SEC,
            )
            self._vad_checked = False

    @property
    def recognizer(self) -> sherpa_onnx.OfflineRecognizer:
        if self._recognizer is None:
            raise RuntimeError("Модель не загружена")
        return self._recognizer

    def _vad_segments(
        self,
        audio: np.ndarray,
        *,
        vad_parameters: dict | None,
    ) -> list[tuple[int, int, np.ndarray]]:
        vp = _parse_vad_parameters(vad_parameters)
        config = sherpa_onnx.VadModelConfig()
        config.silero_vad.model = str(_vad_path())
        config.silero_vad.threshold = float(vp.get("threshold", 0.5))
        config.silero_vad.min_silence_duration = float(vp.get("min_silence_duration", 0.25))
        config.silero_vad.min_speech_duration = float(vp.get("min_speech_duration", 0.25))
        config.silero_vad.max_speech_duration = float(vp.get("max_speech_duration", 20.0))
        config.sample_rate = self.sample_rate

        window = config.silero_vad.window_size
        try:
            vad = sherpa_onnx.VoiceActivityDetector(config, buffer_size_in_seconds=120)
        except RuntimeError as exc:
            raise VadUnavailableError(str(exc)) from exc

        cursor = 0
        samples = np.ascontiguousarray(audio, dtype=np.float32)
        while cursor + window <= len(samples):
            vad.accept_waveform(samples[cursor : cursor + window])
            cursor += window

        if cursor < len(samples):
            tail = samples[cursor:]
            pad = np.zeros(window, dtype=np.float32)
            pad[: len(tail)] = tail
            vad.accept_waveform(pad)

        vad.flush()

        chunks: list[tuple[int, int, np.ndarray]] = []
        while not vad.empty():
            seg = vad.front
            start = int(seg.start)
            end = start + len(seg.samples)
            chunk = np.asarray(seg.samples, dtype=np.float32)
            if chunk.size > self.sample_rate // 20:
                chunks.append((start, end, chunk))
            vad.pop()

        if not chunks and samples.size:
            chunks = [(0, len(samples), samples)]
        return chunks

    def transcribe(
        self,
        audio: np.ndarray,
        *,
        vad_filter: bool = False,
        vad_parameters: dict | None = None,
        word_timestamps: bool = False,
    ) -> ZipformerResult:
        audio = np.ascontiguousarray(audio, dtype=np.float32)
        duration = len(audio) / float(self.sample_rate)
        use_vad = vad_filter or duration > _VAD_LONG_SEC

        if use_vad:
            parts = self._vad_segments(audio, vad_parameters=vad_parameters)
            segments: list[ZipformerSegment] = []
            all_words: list[tuple[float, float, str]] = []
            texts: list[str] = []
            for start_i, end_i, chunk in parts:
                t0 = start_i / self.sample_rate
                if word_timestamps:
                    stream = self.recognizer.create_stream()
                    stream.accept_waveform(self.sample_rate, chunk)
                    self.recognizer.decode_stream(stream)
                    piece = (stream.result.text or "").strip()
                    for ws, we, w in _result_words(stream, True):
                        all_words.append((t0 + ws, t0 + we, w))
                else:
                    piece = _decode_one(self.recognizer, chunk, self.sample_rate)
                if piece:
                    texts.append(piece)
                    t1 = end_i / self.sample_rate
                    segments.append(ZipformerSegment(start=t0, end=t1, text=piece))
            return ZipformerResult(
                text=" ".join(texts).strip(),
                duration_seconds=duration,
                segments=segments,
                words=all_words,
            )

        stream = self.recognizer.create_stream()
        stream.accept_waveform(self.sample_rate, audio)
        self.recognizer.decode_stream(stream)
        text = (stream.result.text or "").strip()
        words = _result_words(stream, word_timestamps)
        seg = [ZipformerSegment(start=0.0, end=duration, text=text)] if text else []
        return ZipformerResult(
            text=text,
            duration_seconds=duration,
            segments=seg,
            words=words,
        )


def parse_vad_parameters_json(raw: str | None) -> dict | None:
    if raw is None or not str(raw).strip():
        return None
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError(f"vad_parameters: invalid JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError("vad_parameters must be a JSON object")
    return data