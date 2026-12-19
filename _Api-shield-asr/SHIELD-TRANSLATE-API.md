# Shield Unified Translate API

## Endpoints (unified)

| Метод | Путь | Описание |
|------|------|----------|
| GET | `/` | Редирект на `/docs` |
| GET | `/health` | Статус |
| GET | `/v1/languages` | Поддерживаемые ISO / NLLB коды |
| POST | `/v1/text/language-detection` | Text LID (опционально) |
| POST | `/v1/text/translations` | Перевод текста |

POST `/v1/text/translations` принимает JSON:

```json
{
  "text": "Саламатсызбы!",
  "source_language": "ky",
  "target_language": "ru"
}
```

Возвращает:

```json
{
  "text": "Здравствуйте!",
  "language": { "code": "ky", "confidence": 0.91, "source": "detected" },
  "source_nllb": "kir_Cyrl",
  "target_nllb": "rus_Cyrl",
  "meta": {
    "engine": "NLLB-200",
    "model": "facebook/nllb-200-distilled-600M",
    "lid_engine": "GlotLID",
    "lid_model": "cis-lmu/glotlid",
    "inference_seconds": 0.18,
    "extra": {}
  }
}
```

`language.source`:
- `detected` — text LID выше порога
- `provided` — взят `source_language` извне (ASR), т.к. LID ниже порога
- `fallback` — внешний язык не передан, использован best-effort LID

Коды `language.code` — ISO 639-1 (как в Whisper / Shield LID), где возможно.  
Внутренние коды NLLB — в полях `source_nllb` / `target_nllb`.

Реализация: `D:\_Install\translate-nllb-install\` (TRANSLATE-API.md)
