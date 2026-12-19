Qwen3-ASR-1.7B weights (NOT in Docker image — mount at run time).

Required file:
  models\qwen3-asr-1.7b-f16.gguf

Container path: /models/qwen3-asr-1.7b-f16.gguf (AC_MODEL_PATH)

Offline pack:
  1) docker\qwen3-asr-audiocpp-upstream.tar   — runtime image (~3 GB tar, ~8 GB unpacked)
  2) this folder with the GGUF on the host (~4.1 GB)

Weights are mounted read-only (-v models:/models:ro), not baked into the image.