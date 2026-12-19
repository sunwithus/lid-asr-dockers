import json
import os

ENGINE_NAME = "faster-whisper"

_VALID_BACKENDS = ("cuda", "cpu", "auto")
_VALID_QUANTIZATIONS = ("float32", "float16", "int8")


def _requested_backend() -> str:
    """AC_BACKEND=cuda|cpu|auto. Legacy ASR_DEVICE=cuda|cpu is still accepted."""
    backend = os.getenv("AC_BACKEND", "").strip().lower()
    if not backend:
        legacy = os.getenv("ASR_DEVICE", "").strip().lower()
        backend = legacy if legacy in ("cuda", "cpu") else "auto"
    if backend == "gpu":
        backend = "cuda"
    if backend not in _VALID_BACKENDS:
        raise ValueError(f"Invalid AC_BACKEND: {backend!r}. Choose 'cuda', 'cpu', or 'auto'.")
    return backend


class CONFIG:
    """
    Configuration for faster-whisper Shield ASR service.
    Reads environment variables for runtime configuration, with sensible defaults.
    """

    # cuda | cpu | auto (requested). DEVICE / MODEL_QUANTIZATION are resolved
    # when the model is loaded (auto may fall back from CUDA to CPU).
    BACKEND = _requested_backend()
    DEVICE = BACKEND if BACKEND in ("cuda", "cpu") else "auto"

    MODEL_NAME = os.getenv("ASR_MODEL", "").strip() or "/models"

    MODEL_PATH = os.getenv("ASR_MODEL_PATH", "").strip() or "/models"

    _quantization_raw = os.getenv("ASR_QUANTIZATION", "").strip().lower()
    if _quantization_raw and _quantization_raw not in _VALID_QUANTIZATIONS:
        raise ValueError("Invalid ASR_QUANTIZATION. Choose 'float32', 'float16', or 'int8'.")
    # Explicit value from env (None = pick a default for the resolved device).
    MODEL_QUANTIZATION_REQUESTED = _quantization_raw or None
    if _quantization_raw:
        MODEL_QUANTIZATION = _quantization_raw
    elif BACKEND == "cuda":
        MODEL_QUANTIZATION = "float16"
    elif BACKEND == "cpu":
        MODEL_QUANTIZATION = "int8"
    else:
        MODEL_QUANTIZATION = None

    _beam_size_raw = os.getenv("ASR_BEAM_SIZE", "5").strip()
    try:
        BEAM_SIZE = int(_beam_size_raw)
    except ValueError as e:
        raise ValueError(f"Invalid ASR_BEAM_SIZE: {_beam_size_raw!r}") from e
    if BEAM_SIZE < 1 or BEAM_SIZE > 10:
        raise ValueError("Invalid ASR_BEAM_SIZE. Choose an integer from 1 to 10.")

    MODEL_IDLE_TIMEOUT = int(os.getenv("MODEL_IDLE_TIMEOUT", 0))

    SAMPLE_RATE = int(os.getenv("SAMPLE_RATE", 16000))

    _vad_model_raw = os.getenv("VAD_MODEL", "").strip()
    VAD_MODEL = _vad_model_raw or None

    _vad_parameters_raw = os.getenv("VAD_PARAMETERS", "").strip()
    if _vad_parameters_raw:
        try:
            VAD_PARAMETERS = json.loads(_vad_parameters_raw)
        except json.JSONDecodeError as e:
            raise ValueError(f"Invalid VAD_PARAMETERS JSON: {e}") from e
        if not isinstance(VAD_PARAMETERS, dict):
            raise ValueError("VAD_PARAMETERS must be a JSON object (dict).")
        if "onset" in VAD_PARAMETERS and "threshold" not in VAD_PARAMETERS:
            VAD_PARAMETERS["threshold"] = VAD_PARAMETERS.pop("onset")
        if "offset" in VAD_PARAMETERS and "neg_threshold" not in VAD_PARAMETERS:
            VAD_PARAMETERS["neg_threshold"] = VAD_PARAMETERS.pop("offset")
        VAD_PARAMETERS.pop("onset", None)
        VAD_PARAMETERS.pop("offset", None)
    else:
        VAD_PARAMETERS = None
