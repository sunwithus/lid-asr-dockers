# NLLB-200 + GlotLID — Shield Translate

Self-hosted **Meta NLLB-200** (CTranslate2) machine translation with **GlotLID v3** text language ID and ISO↔NLLB mapping.

Pipeline:

```text
text → GlotLID (confidence) → optional ASR source_language fallback → NLLB-200 → translation
```

The container exposes:

```text
POST /v1/text/translations          ← translation (response.text)
POST /v1/text/language-detection    ← LID only (no translation)
GET  /v1/languages
GET  /health
```

## Image

```bash
docker pull emelyan/nllb-shield-translate:latest
# CPU tag (optional):
docker pull emelyan/nllb-shield-translate:cpu
```

Push from this package (after `scripts\build_image_gpu.cmd` + `docker login`):

```bat
scripts\push_to_dockerhub.cmd
```

## Model Files (not in image)

Download/convert on the host:

```powershell
# all sizes
powershell -ExecutionPolicy Bypass -File scripts\download_models.ps1

# or one size
powershell -ExecutionPolicy Bypass -File scripts\download_models.ps1 -Variants "1.3B"
powershell -ExecutionPolicy Bypass -File scripts\download_models.ps1 -Variants "3.3B"
```

Layout:

```text
models/GlotLID/model_v3.bin                 # cis-lmu/glotlid
models/nllb-200-distilled-600M-ct2/         # facebook/nllb-200-distilled-600M
models/nllb-200-1.3B-ct2/                   # facebook/nllb-200-1.3B
models/nllb-200-3.3B-ct2/                   # facebook/nllb-200-3.3B
```

Each NLLB folder must contain CT2 `model.bin` + tokenizer files (`tokenizer_config.json`, `sentencepiece.bpe.model`, …).

| Variant | HF repo | Local CT2 | VRAM | Port |
|---------|---------|-----------|------|------|
| 600M | `facebook/nllb-200-distilled-600M` | float16 ~1.2 GB | ~1–2 GB | 8020 |
| 1.3B | `facebook/nllb-200-1.3B` | float16 ~2.7 GB | ~3 GB | 8021 |
| 3.3B int8 | `facebook/nllb-200-3.3B` | int8 ~3.3 GB (рекомендуется на 8GB) | ~4–5 GB | 8022 |
| 3.3B float16 | `facebook/nllb-200-3.3B` | float16 ~6.7 GB | ~6–7+ GB | 8023 |

Для 1.3B/3.3B при зависании HF hub:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\download_nllb_curl.ps1 -Variant 1.3B
powershell -ExecutionPolicy Bypass -File scripts\download_nllb_curl.ps1 -Variant 3.3B
```

## Run GPU

600M (default):

```bash
docker run --rm --gpus all -p 8020:8020 \
  -e NLLB_DEVICE=cuda \
  -e NLLB_COMPUTE_TYPE=float16 \
  -e NLLB_MODEL_NAME=facebook/nllb-200-distilled-600M \
  -e GLOTLID_MODEL_LOCAL=/mnt/glotlid/model_v3.bin \
  -e NLLB_MODEL_LOCAL=/mnt/nllb \
  -e LID_ACCEPT_THRESHOLD=0.55 \
  -v /path/to/models/GlotLID:/mnt/glotlid:ro \
  -v /path/to/models/nllb-200-distilled-600M-ct2:/mnt/nllb:ro \
  emelyan/nllb-shield-translate:latest
```

1.3B:

```bash
docker run --rm --gpus all -p 8021:8020 \
  -e NLLB_DEVICE=cuda -e NLLB_COMPUTE_TYPE=float16 \
  -e NLLB_MODEL_NAME=facebook/nllb-200-1.3B \
  -e GLOTLID_MODEL_LOCAL=/mnt/glotlid/model_v3.bin \
  -e NLLB_MODEL_LOCAL=/mnt/nllb \
  -v /path/to/models/GlotLID:/mnt/glotlid:ro \
  -v /path/to/models/nllb-200-1.3B-ct2:/mnt/nllb:ro \
  emelyan/nllb-shield-translate:latest
```

3.3B (int8 recommended on 8GB VRAM):

```bash
docker run --rm --gpus all -p 8022:8020 \
  -e NLLB_DEVICE=cuda -e NLLB_COMPUTE_TYPE=int8 \
  -e NLLB_MODEL_NAME=facebook/nllb-200-3.3B \
  -e GLOTLID_MODEL_LOCAL=/mnt/glotlid/model_v3.bin \
  -e NLLB_MODEL_LOCAL=/mnt/nllb \
  -v /path/to/models/GlotLID:/mnt/glotlid:ro \
  -v /path/to/models/nllb-200-3.3B-ct2:/mnt/nllb:ro \
  emelyan/nllb-shield-translate:latest
```

Local helper scripts:

```bat
scripts\run_container_gpu.cmd
scripts\run_container_gpu_1.3B.cmd
scripts\run_container_gpu_3.3B.cmd
scripts\run_container_gpu_3.3B_int8.cmd
```

OpenAPI docs (offline Swagger):

```text
http://localhost:8020/docs
```

## Test

```bash
curl -X POST http://localhost:8020/v1/text/translations \
  -H "Content-Type: application/json" \
  -d "{\"text\":\"Саламатсызбы!\",\"source_language\":\"ky\",\"target_language\":\"ru\"}"
```

Response: JSON with **`text`** = translation string.

## Environment

- `NLLB_DEVICE=cuda|cpu`
- `NLLB_COMPUTE_TYPE=float16|int8|float32`
- `NLLB_MODEL_LOCAL` — CT2 model dir
- `NLLB_MODEL_NAME` — label in `/health` / meta
- `GLOTLID_MODEL_LOCAL` — path to `model_v3.bin`
- `LID_ACCEPT_THRESHOLD` (default `0.55`)
- `LID_MIN_CHARS` / `LID_MIN_CHARS_CJK`
- `MAX_PARALLEL`

## License

- NLLB-200 weights: **CC-BY-NC 4.0** (check before commercial use)
- GlotLID: see [cis-lmu/glotlid](https://huggingface.co/cis-lmu/glotlid)
