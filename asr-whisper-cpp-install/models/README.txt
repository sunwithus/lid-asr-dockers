Модели whisper.cpp (GGML, не входят в образ — монтируются в /models:ro)
=====================================================================
Основной файл: ggml-large-v3-turbo-q8_0.bin (874 МБ)
  SHA-256 317eb69c11673c9de1e1f0d459b253999804ec71ac4c23c17ecf5fbe24e259a1

Скачать (из каталога пакета):
  curl -L --fail -o models\ggml-large-v3-turbo-q8_0.bin ^
    https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-large-v3-turbo-q8_0.bin

Другие кванты (то же семейство, для максимального качества можно F16):
  ggml-large-v3-turbo-q5_0.bin   (574 МБ, быстрее, чуть хуже)
  ggml-large-v3-turbo-f16.bin    (~1,6 ГБ, максимум качества, медленнее)
Задайте MODEL_FILE в scripts\run_container*.cmd.
