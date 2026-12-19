models\
  GlotLID\model_v3.bin                         (~1.6 GB)  — text LID (cis-lmu/glotlid v3)
  nllb-200-distilled-600M-ct2\                 (~1.2 GB)  — float16  facebook/nllb-200-distilled-600M
  nllb-200-1.3B-ct2\                           (~2.7 GB)  — float16  facebook/nllb-200-1.3B
  nllb-200-3.3B-ct2\                           (~3.3 GB)  — int8     facebook/nllb-200-3.3B
  nllb-200-3.3B-ct2-float16\                   (~6.7 GB)  — float16  facebook/nllb-200-3.3B  (largest quality)
  _hf_nllb-200-*\                              (HF snapshots; can delete after CT2 convert)

Download:
  powershell -ExecutionPolicy Bypass -File scripts\download_models.ps1
  powershell -ExecutionPolicy Bypass -File scripts\download_nllb_curl.ps1 -Variant 1.3B
  powershell -ExecutionPolicy Bypass -File scripts\download_nllb_curl.ps1 -Variant 3.3B

Note: 3.3B converted as int8 (float16 convert needs a lot of host RAM).
Weights are NOT inside the Docker image — mount with -v.
