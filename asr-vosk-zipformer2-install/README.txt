# asr-vosk-zipformer2-install — Vosk Tajik 0.63 (sherpa-onnx, CPU)

Модель: alphacep/vosk-model-tajik (offline Zipformer2, layout am-onnx + lang/tokens.txt).
API:     Shield ASR v1 — D:\_Install\_Api-shield-asr\
Образ:   vosk-zipformer2-asr-cpu:local
Порт:    2712

Установка:
  scripts\download_model.ps1
  scripts\build_image_online.cmd
  scripts\run_container.cmd

Оффлайн: scripts\export_image.cmd, scripts\import_offline.cmd

Тест FLEURS: scripts\compare_tajik_fleurs.py (D:\LanguagesTest\Таджикский.язык)

VAD:     D:\_Install\VAD\silero_vad_v6.onnx -> models\vad\silero_vad_v6.onnx (Silero VAD v6.3)
ENV: SHERPA_MODEL_PATH=/model, MODEL_LANGUAGE=tg, SHERPA_DECODING_METHOD=modified_beam_search