import importlib.metadata
import json
import logging

import click
import uvicorn
from fastapi_offline import FastAPIOffline as FastAPI
from fastapi.openapi.utils import get_openapi
from fastapi.responses import RedirectResponse

from app.asr_models.faster_whisper_engine import FasterWhisperASR
from app.config import CONFIG, ENGINE_NAME
from app.shield_asr_routes import register_shield_routes
from app.shield_errors import register_shield_exception_handlers
from app.vad_patch import apply_vad_model_from_config

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-7s | %(name)s | %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger("asr-webservice")

apply_vad_model_from_config()

asr_model = FasterWhisperASR()
asr_model.load_model()

logger.info("=" * 72)
logger.info("Whisper ASR API")
logger.info("=" * 72)
logger.info("Engine              : %s", ENGINE_NAME)
logger.info("Backend (AC_BACKEND): %s", CONFIG.BACKEND)
logger.info("Device              : %s", CONFIG.DEVICE)
logger.info("Model name          : %s", CONFIG.MODEL_NAME)
logger.info("Model path          : %s", CONFIG.MODEL_PATH)
logger.info("Model quantization  : %s", CONFIG.MODEL_QUANTIZATION)
logger.info("Beam size           : %s", CONFIG.BEAM_SIZE)
logger.info("Sample rate         : %s Hz", CONFIG.SAMPLE_RATE)
logger.info("Idle timeout        : %s s", CONFIG.MODEL_IDLE_TIMEOUT if CONFIG.MODEL_IDLE_TIMEOUT else "disabled (0)")
logger.info("VAD model           : %s", CONFIG.VAD_MODEL or "default (faster-whisper bundled)")
logger.info("VAD parameters (env): %s", json.dumps(CONFIG.VAD_PARAMETERS) if CONFIG.VAD_PARAMETERS else "default")
logger.info("=" * 72)


def _parse_optional_json_object(raw, field_name: str):
    if raw is None or str(raw).strip() == "":
        return None
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as e:
        from fastapi import HTTPException

        raise HTTPException(status_code=400, detail=f"{field_name}: invalid JSON ({e})") from e
    if not isinstance(data, dict):
        from fastapi import HTTPException

        raise HTTPException(status_code=400, detail=f"{field_name}: JSON must be an object")
    return data


def _merge_vad_parameters(query_overrides):
    base = CONFIG.VAD_PARAMETERS
    if base is None and query_overrides is None:
        return None
    merged = {}
    if base:
        merged.update(base)
    if query_overrides:
        merged.update(query_overrides)
    return merged or None


SHIELD_API_DESCRIPTION = (
    "Whisper ASR — Shield ASR API v1.1. "
    "GET /health; POST /v1/audio/transcriptions; POST /v1/audio/language-detection; "
    "POST /v1/audio/transcriptions/stream → 501 (не поддерживается). "
    "Движок: faster-whisper (CTranslate2). Silero VAD v6 через VAD_MODEL."
)

projectMetadata = importlib.metadata.metadata("whisper-asr-webservice")
app = FastAPI(
    title="Whisper ASR API",
    description=SHIELD_API_DESCRIPTION,
    version=projectMetadata["Version"],
    swagger_ui_parameters={"defaultModelsExpandDepth": -1},
    license_info={"name": "MIT License", "url": "https://github.com/ahmetoner/whisper-asr-webservice/blob/main/LICENCE"},
)


def custom_openapi():
    """Expose UploadFile as a real file input in Swagger UI.

    Pydantic v2 emits anyOf/contentMediaType for optional UploadFile; Swagger
    UI then shows broken/duplicate pickers. Normalize to a single required
    `file` binary field (like gigaam-audiocpp) and keep `audio_file` accepted
    by the endpoint but hidden from the form.
    """
    if app.openapi_schema:
        return app.openapi_schema
    schema = get_openapi(
        title=app.title,
        version=app.version,
        description=app.description,
        routes=app.routes,
    )
    schema["openapi"] = "3.0.3"
    for name, model in schema.get("components", {}).get("schemas", {}).items():
        if not name.startswith("Body_"):
            continue
        props = model.get("properties", {})
        if "file" not in props:
            continue
        props["file"] = {
            "title": "Audio file",
            "description": "Audio file (WAV, MP3, OGG, etc.).",
            "type": "string",
            "format": "binary",
        }
        # Alias accepted by the endpoint; hide to avoid two identical pickers.
        props.pop("audio_file", None)
        required = model.setdefault("required", [])
        if "file" not in required:
            required.append("file")
    app.openapi_schema = schema
    return app.openapi_schema


app.openapi = custom_openapi

register_shield_exception_handlers(app)


@app.get("/", response_class=RedirectResponse, include_in_schema=False)
async def index():
    return "/docs"


register_shield_routes(
    app,
    asr_model,
    parse_vad_json=_parse_optional_json_object,
    merge_vad_parameters=_merge_vad_parameters,
)


@click.command()
@click.option("-h", "--host", metavar="HOST", default="0.0.0.0", help="Host (default: 0.0.0.0)")
@click.option("-p", "--port", metavar="PORT", default=9000, help="Port (default: 9000)")
@click.version_option(version=projectMetadata["Version"])
def start(host: str, port: int | None = None):
    uvicorn.run(app, host=host, port=port)


if __name__ == "__main__":
    start()
