Place GGUF weights here (not baked into the image, mounted at /models):

  gigaam-v4-rnnt-f16.gguf                  GigaAM v4 RNN-T (489 MB)
  gigaam-multilingual-v2-rnnt-f16.gguf     GigaAM Multilingual v2 RNN-T (1.58 GB)
  qwen3-asr-1.7b-f16.gguf                  Qwen3-ASR-1.7B F16 (4.1 GB)
  cohere-transcribe-2.0-bf16.gguf          Cohere Transcribe 2.0 2B BF16 (4.34 GB)

Source: HuggingFace audio-cpp/audio.cpp-gguf
  Cohere-Transcribe-2-GGUF/cohere-transcribe-2.0-bf16.gguf
  https://huggingface.co/audio-cpp/audio.cpp-gguf/resolve/main/Cohere-Transcribe-2-GGUF/cohere-transcribe-2.0-bf16.gguf
  (size 4341053024 bytes; Q8_0 variant is smaller but BF16 is the chosen one)
  Optional Q8_0 alternative (not used by the launchers):
  Cohere-Transcribe-2-GGUF/cohere-transcribe-2.0-q8_0.gguf (2365879904 bytes)
  https://huggingface.co/audio-cpp/audio.cpp-gguf/resolve/main/Cohere-Transcribe-2-GGUF/cohere-transcribe-2.0-q8_0.gguf

Launchers (each needs only its own weights):
  scripts\run_gigaam_v4.cmd / *_cpu.cmd        uses gigaam-v4-rnnt-f16.gguf
  scripts\run_gigaam_multi_v2.cmd / *_cpu.cmd  uses gigaam-multilingual-v2-rnnt-f16.gguf
  scripts\run_qwen3.cmd / *_cpu.cmd            uses qwen3-asr-1.7b-f16.gguf
  scripts\run_cohere_asr2.cmd / *_cpu.cmd      uses cohere-transcribe-2.0-bf16.gguf

All four files can live here together; mount the folder read-only at /models.
The image itself contains no model weights.
