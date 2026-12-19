# NLLB-200 + GlotLID — Shield Translate API

**Образ:** `nllb-translate:local` (CPU или GPU)  
**Базовый URL:** `http://localhost:8023`  
**MT:** facebook/nllb-200-3.3B float16 (CTranslate2)  
**Text LID:** cis-lmu/glotlid (GlotLID v3)  
**Swagger:** [http://localhost:8023/docs](http://localhost:8023/docs)

---

## Endpoints (unified)

| Метод | Путь | Описание |
|------|------|----------|
| GET | `/` | Редирект на `/docs` |
| GET | `/health` | Статус |
| GET | `/v1/languages` | `supported_nllb` (~200) + короткие ISO |
| POST | `/v1/text/translations` | **Перевод** → в ответе поле **`text`** |
| POST | `/v1/text/language-detection` | Только LID (**перевода нет**) |

> В Swagger перевод — группа **«1. Translate»**.  
> Если в ответе нет `text`, вы вызвали language-detection, а не translations.

---

## Логика языка

1. GlotLID определяет язык текста и confidence.
2. Если `confidence >= LID_ACCEPT_THRESHOLD` (default `0.55`) **и** текст достаточно длинный
   (`LID_MIN_CHARS=8` / `LID_MIN_CHARS_CJK=4`) → `source=detected`.
3. Иначе используется `source_language` из запроса (обычно от ASR) → `source=provided`.
4. Если внешнего языка нет — best-effort LID (`source=fallback`).
5. Иначе — `DEFAULT_SOURCE_LANGUAGE` из окружения (например `en`), иначе HTTP 422.
5. ISO/Whisper-like коды маппятся в NLLB (`ky`→`kir_Cyrl`, `uz`→`uzn_Latn`/`uzn_Cyrl`, `cmn_Hani`→`zho_Hans`, …).

---

## `POST /v1/text/translations`

JSON body:

| Поле | Тип | По умолчанию | Описание |
|------|-----|----------------|----------|
| `text` | string | — | Обязательно. Исходный текст. |
| `source_language` | string | null | ISO или NLLB от ASR; нужен при низком LID confidence. |
| `target_language` | string | `ru` | ISO или NLLB цель. |
| `force_source_language` | bool | false | Игнорировать text LID. |

Пример запроса:

```json
{
  "text": "Саламатсызбы! Бүгүн аба ырайы жакшы.",
  "source_language": "ky",
  "target_language": "ru"
}
```

Пример ответа:

```json
{
  "text": "Здравствуйте! Сегодня хорошая погода.",
  "language": { "code": "ky", "confidence": 0.91, "source": "detected" },
  "source_nllb": "kir_Cyrl",
  "target_nllb": "rus_Cyrl",
  "meta": {
    "engine": "NLLB-200",
    "model": "facebook/nllb-200-distilled-600M",
    "lid_engine": "GlotLID",
    "lid_model": "cis-lmu/glotlid",
    "inference_seconds": 0.18,
    "extra": { "lid_accept_threshold": 0.55, "device": "cuda" }
  }
}
```

---

## `POST /v1/text/language-detection`

Тот же JSON body (`text`, опционально `source_language`).  
Возвращает `language`, `nllb`, `meta` без перевода.

---

## `GET /health`

```json
{
  "status": "ok",
  "api_version": "1.0.0",
  "engine": "NLLB-200",
  "model": "facebook/nllb-200-distilled-600M",
  "lid_engine": "GlotLID",
  "device": "cuda"
}
```

---

## Переменные окружения (Docker `-e`)

| Переменная | Описание |
|------------|----------|
| `LID_ACCEPT_THRESHOLD` | Порог text LID (default `0.55`) |
| `DEFAULT_SOURCE_LANGUAGE` | ISO fallback, если LID = zxx/короткий текст и `source_language` не передан (напр. `en`) |
| `NLLB_DEVICE` | `cuda` / `cpu` |
| `NLLB_COMPUTE_TYPE` | `float16` / `int8` / `float32` |
| `MAX_PARALLEL` | Параллельных запросов |
| `GLOTLID_MODEL_LOCAL` | Путь к `model_v3.bin` |
| `NLLB_MODEL_LOCAL` | Каталог CT2 + tokenizer |

См. также: `D:\_Install\_Api-shield-asr\SHIELD-TRANSLATE-API.md`
