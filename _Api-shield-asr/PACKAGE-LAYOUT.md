# Единая структура ASR-пакетов (D:\_Install)

**HTTP-контракт:** `D:\_Install\_Api-shield-asr\` (`SHIELD-ASR-API.md`, `shield_asr_schema.py`, `shield-asr.openapi.yaml`).

```
translate-nllb-install/       # NLLB-200 (600M/1.3B/3.3B) + GlotLID (POST /v1/text/translations)
                              # Docker Hub: emelyan/nllb-shield-translate (DOCKERHUB.md)
langid-<engine>-install/      # spoken LID (POST /v1/audio/language-detection)

asr-<engine>/
├── app/                      # HTTP-сервер, shield_asr_schema.py
├── models/                   # веса (нормальные имена, без hub/blobs)
├── docker/                   # *.tar для оффлайн
├── scripts/                  # все .cmd / .ps1 / .sh
│   ├── build_image.cmd
│   ├── export_image.cmd
│   ├── import_offline.cmd
│   ├── run_container_cpu.cmd
│   ├── run_container.cmd     # gpu
│   ├── download_model.ps1    # где нужна загрузка весов
│   ├── docker-entrypoint.sh  # если обязательно
│   └── smoke_http.ps1        # опционально
├── Dockerfile                #
├── requirements.txt
├── README.txt
├── ASR-API.md                # опционально
└── pyproject.toml            # gigaam, whisper
```

## Запуск (из каталога пакета)

```
scripts\import_offline.cmd
scripts\run_container.cmd
```

**Примечание:** предпочтительно один образ для GPU/CPU (AC_BACKEND=cuda|cpu|auto, модель монтируется в /models); отдельные *_gpu скрипты/образы — только если реально нужны.
**Примечание:** при `run_container*.cmd` публиковать API на `BIND=0.0.0.0` (по умолчанию) — API должен быть доступен с других хостов; `127.0.0.1` / loopback-only не публиковать.

