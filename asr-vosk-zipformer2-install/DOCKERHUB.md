# vosk-zipformer2-shield-asr

CPU Docker image: Vosk Zipformer2 (sherpa-onnx) + Shield ASR API v1.

```bash
docker run --rm -p 2712:2712 \
  -e PORT=2712 \
  -e SHERPA_MODEL_NAME=vosk-model-tajik-0.63 \
  -e MODEL_LANGUAGE=tg \
  -v /path/to/vosk-model-tajik-0.63:/model:ro \
  -v /path/to/silero_vad_v6.onnx:/vad/silero_vad_v6.onnx:ro \
  emelyan/vosk-zipformer2-shield-asr:latest
```

Models: https://huggingface.co/alphacep/vosk-model-tajik