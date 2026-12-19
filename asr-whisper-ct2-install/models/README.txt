Models are NOT baked into the image. Mount a CTranslate2 Whisper model
directory to /models (read-only), for example:

  docker run --gpus all -p 9002:9000 \
    -e AC_BACKEND=cuda \
    -e ASR_MODEL=/models -e ASR_MODEL_PATH=/models \
    -v D:\_Install\asr-whisper-ct2-install\models\whisper-podlodka-turbo-ct2-float16:/models:ro \
    whisper-asr:local

or use scripts\run_container_gpu.cmd / run_container_cpu.cmd /
run_container_auto.cmd (set MODEL_NAME or MODEL_DIR to choose the model).

Expected layout inside /models: model.bin, config.json, tokenizer.json, ...
