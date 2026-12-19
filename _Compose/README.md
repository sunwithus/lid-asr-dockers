# Compose: ASR / LID / Translate

Файл: `D:\_Install\_Compose\docker-compose.yml` (предыдущая версия — `docker-compose.yml.bak`).
Порты совпадают с `Shield.Estimator/appsettings.json`, адрес в конфигах — `http://192.168.2.254:<порт>`.

| Сервис compose | Порт | Эндпоинт в appsettings | Образ |
|---|---|---|---|
| lid-mms | 8012 | `LanguageIdentification.BaseUrl` | `mms-lid-shield-onnx:local` (MMS-LID 126 ONNX fp16) |
| lid-tinylid | 8012 | `LanguageIdentification.BaseUrl` (альтернатива) | `tiny-telegram-shield:local` (`SERVICE=lid`, tinylid, модель Telegram, 78 языков, CPU) |
| translate-nllb | 8023 | `ShieldTranslate.BaseUrl` | `nllb-translate:local` (NLLB-200 3.3B float16 + GlotLID) |
| whisper-ru | 9002 | `Asr.Endpoints[whisper-ru]` (default) | `whisper-asr:local` + `whisper-podlodka-turbo-ct2-float16` |
| whisper-uz | 9003 | `Asr.Endpoints[whisper-uz]` | `whisper-asr:local` + `rubaistt-v2-medium-ct2` |
| tinyasr-uz | 9004 | `Asr.Endpoints[tinyasr-uz]` (новый) | `tiny-telegram-shield:local` (`SERVICE=asr`) + `uz.tzf` (модель Telegram, CPU) |
| tinyasr-ru | 9005 | `Asr.Endpoints[tinyasr-ru]` (новый) | `tiny-telegram-shield:local` (`SERVICE=asr`) + `en-ru-uk.tzf` (модель Telegram, CPU) |
| qwen3-asr | 8000 | `Asr.Endpoints[qwen3asr]` | `qwen3-asr-torch-gpu:local` |
| gigaam | 8014 | `Asr.Endpoints[gigaam]` | `gigaam-v3-e2e-rnnt:local` (`PORT=8014`) |
| gigaam-multi | 8015 | `Asr.Endpoints[gigaam-multi]` | `gigaam-multilingual:local` (`PORT=8015`) |
| vosk-tajik | 2712 | `Asr.Endpoints[vosk-tajik]` | `vosk-zipformer2-asr-cpu:local`, профиль `vosk` |

Не входят (запускаются отдельно): `magistral-api` 8030 (SpeakerEmbedding), `magistral-zvec` 1111, LLM 5001.

## Запуск

```
up.bat                      # docker compose up -d (все, кроме vosk-tajik)
docker compose up -d gigaam # один сервис
logs.bat qwen3-asr
status.bat / down.bat
```

## Известные ограничения на этом ПК (RTX 3070 Laptop 8GB, Docker VM 8GB RAM)

- **translate-nllb (3.3B float16)** не поднимается: процесс тихо убивается при загрузке весов,
  с лимитом памяти видна ошибка `mkl_malloc: failed to allocate memory`. Нужно ~7GB RAM в Docker VM
  + ~7GB VRAM. Варианты: увеличить RAM Docker Desktop и освобождать память хоста, либо брать
  int8 (`models/nllb-200-3.3B-ct2`, `NLLB_COMPUTE_TYPE=int8`, в appsettings тогда порт 8022) или 1.3B/600M.
- **vosk-tajik** — `alphacep/vosk-model-tajik` 0.63, пакет `asr-vosk-zipformer2-install`.
  `docker compose --profile vosk up -d vosk-tajik`.
- Все GPU-сервисы одновременно в 8GB VRAM не помещаются — поднимайте нужное под конкретный язык.

## Модели (актуальные каталоги пакетов)

- `D:\_Install\asr-whisper-ct2-install\models\faster-whisper-large-v3-turbo-ct2`
  (прежние варианты `whisper-podlodka-turbo-ct2-float16` / `rubaistt-v2-medium-ct2` в compose указывают на старый путь `asr-whisper-install`)
- `D:\_Install\asr-qwen3-audiocpp-upstream\models\qwen3-asr-1.7b-f16.gguf`
- `D:\_Install\asr-gigaam-audiocpp-upstream\models\{gigaam-v4-rnnt-f16.gguf, gigaam-multilingual-v2-rnnt-f16.gguf}`
- `D:\_Install\asr-tiny-telegram-install\models\{uz.tzf, en-ru-uk.tzf, tinylid.bin}`
- `D:\_Install\langid-mms-onnx-install\models\mms-lid-126-onnx-fp16`
- `D:\_Install\translate-nllb-install\models\{nllb-200-3.3B-ct2-float16, GlotLID}`
- `D:\_Install\asr-vosk-zipformer2-install\models\{vosk-model-tajik-0.63,vad}`
- `D:\_Install\VAD` (silero) и `D:\_Install\VAD\pyannote-segmentation-3.0`

Автозапуск после перезагрузки: `restart: unless-stopped` + автостарт Docker Desktop.
