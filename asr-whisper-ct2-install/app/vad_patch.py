"""Local Silero VAD weights for faster-whisper when VAD_MODEL is set (Silero v6, FW 1.2+)."""

from __future__ import annotations

import functools
import logging
from pathlib import Path

from app.config import CONFIG

logger = logging.getLogger("vad-patch")

# faster-whisper 1.2.1 bundles silero_vad_v6.onnx (Silero VAD v6 LSTM).
_V6_PREFERRED_NAMES = ("silero_vad_v6.onnx", "silero-vad-v6.onnx")


def _is_valid_onnx_file(path: Path) -> bool:
    """Reject HTML error pages and truncated downloads."""
    if not path.is_file() or path.stat().st_size < 4096:
        return False
    head = path.read_bytes()[:512].lstrip()
    if not head:
        return False
    lower = head[:128].lower()
    if lower.startswith(b"<") or b"<!doctype" in lower or b"<html" in lower:
        return False
    return True


def _resolve_silero_vad_onnx(vad_root: str) -> Path:
    root = Path(vad_root).expanduser()
    if not root.exists():
        raise ValueError(f"VAD_MODEL path does not exist: {vad_root}")

    if root.is_file():
        if root.suffix.lower() != ".onnx":
            raise ValueError(f"VAD_MODEL must be a directory or a .onnx file, got: {root}")
        if not _is_valid_onnx_file(root):
            raise ValueError(f"VAD_MODEL file is not a valid ONNX model (corrupt or HTML): {root}")
        return root

    for name in _V6_PREFERRED_NAMES:
        candidate = root / name
        if candidate.is_file() and _is_valid_onnx_file(candidate):
            return candidate

    legacy_single = root / "silero_vad.onnx"
    if legacy_single.is_file() and _is_valid_onnx_file(legacy_single):
        logger.warning(
            "VAD_MODEL: %s is legacy Silero v5; faster-whisper 1.2+ expects silero_vad_v6.onnx. "
            "Copy silero_vad_v6.onnx into %s.",
            legacy_single.name,
            root,
        )
        return legacy_single

    enc = root / "silero_encoder_v5.onnx"
    dec = root / "silero_decoder_v5.onnx"
    if enc.is_file() or dec.is_file():
        raise ValueError(
            "VAD_MODEL: split silero_encoder_v5 + silero_decoder_v5 is not supported with "
            "faster-whisper 1.2+ (single silero_vad_v6.onnx required). "
            "Copy silero_vad_v6.onnx into the VAD directory."
        )

    onnx_files = sorted(f for f in root.glob("*.onnx") if _is_valid_onnx_file(f))
    if not onnx_files:
        raise ValueError(
            f"VAD_MODEL directory has no valid .onnx files: {root}. "
            f"Expected one of: {', '.join(_V6_PREFERRED_NAMES)}."
        )
    if len(onnx_files) == 1:
        return onnx_files[0]

    preferred = [f for f in onnx_files if "v6" in f.name.lower() and "vad" in f.name.lower()]
    if len(preferred) == 1:
        return preferred[0]

    raise ValueError(
        f"VAD_MODEL directory has multiple .onnx files; keep silero_vad_v6.onnx or point VAD_MODEL at one file: {root}"
    )


class LocalSileroVADModel:
    """faster-whisper compatible Silero VAD model.

    Supports both the Silero v6.0 ONNX layout (inputs input/h/c) and the
    Silero v6.3 ONNX layout (inputs input/state/sr, stateful LSTM). The call
    signature matches faster_whisper.vad.SileroVADModel.__call__.
    """

    def __init__(self, path: str) -> None:
        import onnxruntime

        opts = onnxruntime.SessionOptions()
        opts.inter_op_num_threads = 1
        opts.intra_op_num_threads = 1
        opts.enable_cpu_mem_arena = False
        opts.log_severity_level = 4
        self.session = onnxruntime.InferenceSession(
            str(path),
            providers=["CPUExecutionProvider"],
            sess_options=opts,
        )
        self._input_names = {i.name for i in self.session.get_inputs()}
        self._uses_state = "state" in self._input_names
        logger.info(
            "Silero VAD %s: %s",
            "v6.3 (state/sr)" if self._uses_state else "v6.0 (h/c)",
            path,
        )

    def __call__(
        self, audio, num_samples: int = 512, context_size_samples: int = 64
    ):
        import numpy as np

        assert audio.ndim == 1, "Input should be a 1D array"
        assert (
            audio.shape[0] % num_samples == 0
        ), "Input size should be a multiple of num_samples"

        batched_audio = audio.reshape(-1, num_samples)
        context = batched_audio[..., -context_size_samples:]
        context[-1] = 0
        context = np.roll(context, 1, 0)
        batched_audio = np.concatenate([context, batched_audio], 1)
        batched_audio = batched_audio.reshape(-1, num_samples + context_size_samples)

        if self._uses_state:
            # Silero v6.3: run the LSTM state sequentially across windows.
            state = np.zeros((2, 1, 128), dtype=np.float32)
            sr = np.array(16000, dtype=np.int64)
            outputs = []
            for row in batched_audio:
                out, state = self.session.run(
                    None, {"input": row[None, :], "state": state, "sr": sr}
                )
                outputs.append(out)
            return np.concatenate(outputs, axis=0).reshape(-1)

        h = np.zeros((1, 1, 128), dtype="float32")
        c = np.zeros((1, 1, 128), dtype="float32")
        encoder_batch_size = 10000
        num_segments = batched_audio.shape[0]
        outputs = []
        for i in range(0, num_segments, encoder_batch_size):
            output, h, c = self.session.run(
                None,
                {"input": batched_audio[i : i + encoder_batch_size], "h": h, "c": c},
            )
            outputs.append(output)
        return np.concatenate(outputs, axis=0).reshape(-1)


def apply_vad_model_from_config() -> None:
    """If CONFIG.VAD_MODEL is set, bind faster_whisper.vad.get_vad_model to local v6 weights."""
    if not CONFIG.VAD_MODEL:
        return

    import faster_whisper.vad as vad

    try:
        onnx_path = _resolve_silero_vad_onnx(CONFIG.VAD_MODEL)
    except ValueError as e:
        logger.warning("%s — using faster-whisper bundled Silero VAD from package assets.", e)
        return

    logger.info("Silero VAD v6: local weights %s", onnx_path)

    path_str = str(onnx_path)

    @functools.lru_cache(maxsize=1)
    def get_vad_model_local():
        return LocalSileroVADModel(path_str)

    vad.get_vad_model = get_vad_model_local
