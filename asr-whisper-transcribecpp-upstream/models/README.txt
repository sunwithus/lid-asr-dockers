Веса монтируются в /models (read-only) и не включаются в Docker-образ.

Актуальный Q8, проверен по SHA-256 с Hugging Face:
  whisper-large-v3-turbo-Q8_0-v0.6.0.gguf
  SHA-256 257aa7ec9121c22c167d5e2c49e3e76b4ba0e6e27ebc13074eba0a80f8190220

Скачать (из каталога пакета):
  curl -L --fail -o models\whisper-large-v3-turbo-Q8_0-v0.6.0.gguf ^
    https://huggingface.co/handy-computer/whisper-large-v3-turbo-gguf/resolve/main/whisper-large-v3-turbo-Q8_0.gguf

Используйте именно v0.6.0. 

Альтернатива для ограниченного диска/RAM (~536 МБ):
  curl -L --fail -o models\whisper-large-v3-turbo-Q4_K_M.gguf ^
    https://huggingface.co/handy-computer/whisper-large-v3-turbo-gguf/resolve/main/whisper-large-v3-turbo-Q4_K_M.gguf
  set MODEL_FILE=whisper-large-v3-turbo-Q4_K_M.gguf
