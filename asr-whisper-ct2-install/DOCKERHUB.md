# Whisper Shield ASR

Self-hosted Whisper / faster-whisper ASR container with Shield ASR API and Silero VAD support.

One image runs on GPU and CPU:

- `AC_BACKEND=cuda` - GPU (CUDA 12, run with `--gpus all`)
- `AC_BACKEND=cpu` - CPU only
- `AC_BACKEND=auto` - default; tries CUDA first, falls back to CPU

The container exposes:

```text
POST /v1/audio/transcriptions
```

## Image

```bash
docker pull emelyan/whisper-shield-asr:latest
```

## Model Files

Whisper CTranslate2 model files are not bundled into the image. Mount a local CT2 model directory to `/models` (read-only), for example a Systran faster-whisper model or a converted Whisper model:

```bash
-v /path/to/ct2-model:/models:ro -e ASR_MODEL=/models -e ASR_MODEL_PATH=/models
```

Silero VAD ONNX files are also mounted separately (optional, faster-whisper has a bundled fallback):

```text
silero_vad_v6.onnx
```

## Run GPU

```bash
docker run --rm --gpus all -p 9002:9000 \
  -e AC_BACKEND=cuda \
  -e ASR_MODEL=/models \
  -e ASR_MODEL_PATH=/models \
  -e VAD_MODEL=/vad/silero_vad_v6.onnx \
  -v /path/to/ct2-model:/models:ro \
  -v /path/to/vad:/vad:ro \
  emelyan/whisper-shield-asr:latest
```

## Run CPU (same image)

```bash
docker run --rm -p 9001:9000 \
  -e AC_BACKEND=cpu \
  -e ASR_MODEL=/models \
  -e ASR_MODEL_PATH=/models \
  -e VAD_MODEL=/vad/silero_vad_v6.onnx \
  -v /path/to/ct2-model:/models:ro \
  -v /path/to/vad:/vad:ro \
  emelyan/whisper-shield-asr:latest
```

On CPU the default compute type is `int8`; on CUDA it is `float16`.

OpenAPI docs:

```text
http://localhost:9002/docs
```

## Test

```bash
curl -X POST http://localhost:9002/v1/audio/transcriptions \
  -F "file=@audio.mp3" \
  -F "language=auto" \
  -F "vad_filter=true"
```

## Environment

- Engine: `faster-whisper` (fixed)
- `AC_BACKEND=cuda|cpu|auto` (default `auto`; legacy `ASR_DEVICE` still accepted)
- `ASR_MODEL` (default `/models`)
- `ASR_MODEL_PATH` (default `/models`)
- `ASR_QUANTIZATION=float16|float32|int8` (default `float16` on CUDA, `int8` on CPU)
- `ASR_BEAM_SIZE` (default `5`)
- `VAD_MODEL`
- `VAD_PARAMETERS`
- `MODEL_IDLE_TIMEOUT`

## Response

Returns Shield ASR JSON with transcript text, language info, optional segments/words and inference metadata.
