# Shield Unified Language Detection API

## Endpoints (unified)

| Метод | Путь | Описание |
|------|------|----------|
| GET | `/` | Редирект на `/docs` |
| GET | `/health` | Статус (AsrHealthResponse) |
| POST | `/v1/audio/language-detection` | Определение языка (AsrLanguageDetectionResponse) |
| GET | `/v1/languages` | Поддерживаемые коды |

POST `/v1/audio/language-detection` принимает `file` + `encode` (default=true), возвращает:

```json
{
  "language": { "code": "ru", "confidence": 0.97, "source": "detected" },
  "meta": { "engine": "FireRedLID", "model": "FireRedTeam/FireRedLID", "inference_seconds": 0.12, "extra": {} }
}
```

См. полный контракт: D:\_Install\_Api-shield-asr\SHIELD-ASR-API.md
Коды языков code преобразуются к стандарту ISO 639-1, как в  Whisper
