================================================================
  D:\_Install\VAD — модели VAD для ASR-стека (обновлено 2026-12-19)
================================================================

[СОСТАВ]
  FireRedVAD-GGUF\
    firered-vad-f32.gguf          (2.37 МБ, offline)  — для audio.cpp
    firered-stream-vad-f32.gguf   (2.29 МБ, streaming)
    Источник: huggingface.co/audio-cpp/audio.cpp-gguf (FireRedVAD-GGUF).
    Скопированы в vad\ пакета asr-qwen3-audiocpp-upstream и запечены в его образ.
  FireRedVAD-upstream\
    VAD\        (model.pth.tar, cmvn.ark) — офлайн-модель для PyTorch
    Stream-VAD\ (model.pth.tar, cmvn.ark) — потоковая
    Источник: huggingface.co/FireRedTeam/FireRedVAD.
    В текущих asr-папках D:\_Install не используется (пакета asr-firered2-install нет).
  silero_vad_v6.onnx            — Silero VAD v6.3 (~2.2 МБ, 2 204 103 Б),
                                  sha256 f6f4407b41e05e277e7f5cfd9b9ae957b1dfe763c6076a934734c0b448e09b31
                                  Входы input/state/sr. Для faster-whisper 1.2+
                                  (VAD_MODEL=/vad или файл напрямую).
  silero_vad.onnx               — Silero v4/v5 (legacy, ~0.6 МБ), не используется
                                  современными загрузчиками — оставлен только как fallback.
  silero_encoder_v5.onnx / silero_decoder_v5.onnx — v5 split (старые torch-пакеты), не для FW 1.2+
  pyannote-segmentation-3.0\    — сегментация/диаризация (legacy torch-стек)

[ОБНОВЛЕНИЕ SILERO V6.3 (2026-12-19)]
  Было: Silero VAD v6.0 ONNX (входы input/h/c, 1.2 МБ).
  Стало: Silero VAD v6.3 ONNX (входы input/state/sr, 2.2 МБ).
  v6.3 — stateful LSTM: state [2, batch, 128], sr = 16000 (int64).
  Улучшена детекция коротких пауз (160–256 мс) и скорость определения конца речи.
  Загрузчики адаптированы:
    - asr-whisper-transcribecpp-upstream\app\vad.py (OnnxSileroVad)
    - asr-whisper-ct2-install\app\vad_patch.py (LocalSileroVADModel)
  Оба поддерживают и v6.3 (state/sr), и старый v6.0 (h/c) — выбор по именам входов ONNX.
  Файл обновлён в: VAD\silero_vad_v6.onnx и asr-whisper-transcribecpp-upstream\vad\silero_vad_v6.onnx.
  asr-vosk-zipformer2-install\models\vad\silero_vad_v6.onnx и
  asr-tiny-telegram-install\tinyasr-src\assets\silero_vad.onnx уже были v6.3 (тот же sha256).

[ГДЕ ЧТО ИСПОЛЬЗУЕТСЯ]
  asr-qwen3-audiocpp-upstream        -> FireRedVAD-GGUF (vad\firered-vad-f32.gguf), VAD в движке
  asr-gigaam-audiocpp-upstream       -> GigaAM VAD ONNX (vad\vad.onnx) offline;
                                       streaming — Silero safetensors (vad\silero_vad_16k.safetensors)
  asr-cohere-arabic-transcribecpp-upstream -> GigaAM VAD ONNX (vad\vad.onnx)
  asr-whisper-ct2-install            -> Silero v6.3 (монтируется D:\_Install\VAD -> /vad,
                                       VAD_MODEL=/vad/silero_vad_v6.onnx)
  asr-whisper-transcribecpp-upstream -> Silero v6.3 ONNX (vad\silero_vad_v6.onnx, основной);
                                       fallback — Silero v6.2 GGUF (vad\silero-vad-v6.2-F32.gguf)
  asr-vosk-zipformer2-install        -> models\vad\silero_vad_v6.onnx (Silero v6.3, sherpa-onnx)
  asr-tiny-telegram-install          -> Silero v6.3, вкомпилирован в Rust-мост (assets\silero_vad.onnx)

[ВЫБОР VAD — ПОЧЕМУ FIREREDVAD ДЛЯ QWEN3]
  FireRedVAD (DFSMN, ~0.59M параметров) против Silero v6.2.3:
    FLEURS-VAD-102: F1 97.57 / FA 2.7%  против  95.95 / 9.4%.
  В asr-qwen3-audiocpp-upstream интегрирован как VAD по умолчанию
  (vad\firered-vad-f32.gguf, AC_VAD_PATH); переопределяется ENV AC_VAD_PATH.
  В GigaAM и Cohere Arabic используется GigaAM VAD ONNX; в whisper-пакетах — Silero v6.3.
  Проверено (ранее): vad_filter=true -> chunk_mode=vad, транскрибация работает.

  Ограничение: FireRedVAD работает только с 16 кГц — телефонные 8 кГц
  апсемплятся ffmpeg (это уже делается во всех адаптерах).
  Для нативного 8 кГц без апсемпла альтернатива — только Silero
  (vosk-tajik/sherpa-onnx поэтому остаётся на silero_vad_v6.onnx).

  TEN-VAD рассматривался и ОТКЛОНЁН: лицензия содержит запрет на
  использование против Agora (юридический риск для телефонии).
