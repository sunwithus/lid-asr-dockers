# -*- coding: utf-8 -*-
"""Коды языков tinyasr ↔ ISO 639-1 и английские названия."""

from __future__ import annotations

ENGINE = "tinyasr"

# Модели tinyasr: en, ru, uk, uz-Latn, uz-Cyrl, uz-Latin-Russian, ...
LANGUAGE_NAMES: dict[str, str] = {
    "af": "Afrikaans",
    "am": "Amharic",
    "ar": "Arabic",
    "as": "Assamese",
    "az": "Azerbaijani",
    "ba": "Bashkir",
    "be": "Belarusian",
    "bg": "Bulgarian",
    "bn": "Bengali",
    "bs": "Bosnian",
    "ca": "Catalan",
    "ckb": "Central Kurdish",
    "cs": "Czech",
    "da": "Danish",
    "de": "German",
    "el": "Greek",
    "en": "English",
    "es": "Spanish",
    "et": "Estonian",
    "fa": "Persian",
    "fi": "Finnish",
    "fr": "French",
    "gu": "Gujarati",
    "he": "Hebrew",
    "hi": "Hindi",
    "hr": "Croatian",
    "hu": "Hungarian",
    "hy": "Armenian",
    "id": "Indonesian",
    "is": "Icelandic",
    "it": "Italian",
    "ja": "Japanese",
    "ka": "Georgian",
    "kk": "Kazakh",
    "km": "Khmer",
    "kmr": "Kurmanji Kurdish",
    "kn": "Kannada",
    "ko": "Korean",
    "ky": "Kyrgyz",
    "lo": "Lao",
    "lt": "Lithuanian",
    "lv": "Latvian",
    "mk": "Macedonian",
    "ml": "Malayalam",
    "mn": "Mongolian",
    "mr": "Marathi",
    "ms": "Malay",
    "my": "Burmese",
    "ne": "Nepali",
    "nl": "Dutch",
    "no": "Norwegian",
    "or": "Odia",
    "pa": "Punjabi",
    "pl": "Polish",
    "pt": "Portuguese",
    "ro": "Romanian",
    "ru": "Russian",
    "si": "Sinhala",
    "sk": "Slovak",
    "sl": "Slovenian",
    "sq": "Albanian",
    "sr": "Serbian",
    "sv": "Swedish",
    "sw": "Swahili",
    "ta": "Tamil",
    "te": "Telugu",
    "tg": "Tajik",
    "th": "Thai",
    "tk": "Turkmen",
    "tl": "Tagalog",
    "tr": "Turkish",
    "tt": "Tatar",
    "uk": "Ukrainian",
    "ur": "Urdu",
    "uz": "Uzbek",
    "vi": "Vietnamese",
    "yue": "Cantonese",
    "zh": "Chinese",
}


def base_code(code: str) -> str:
    """'uz-Latn' → 'uz'; 'EN' → 'en'."""
    return code.replace("_", "-").split("-")[0].strip().lower()


def display_name(code: str) -> str:
    b = base_code(code)
    return LANGUAGE_NAMES.get(b, code)


def resolve_request(hint: str, model_langs: list[str]) -> tuple[list[str], bool]:
    """Подсказка запроса → коды языков конкретной модели.

    Возвращает (список кодов модели, была ли подсказка распознана).
    Пусто/auto → все языки модели.
    """
    h = (hint or "").strip().lower().replace("_", "-")
    if h in ("", "auto", "none", "und", "unknown"):
        return list(model_langs), False
    exact = [c for c in model_langs if c.lower().replace("_", "-") == h]
    if exact:
        return exact, True
    hb = base_code(h)
    same = [c for c in model_langs if base_code(c) == hb]
    if same:
        return same, True
    raise ValueError(
        "язык '%s' не поддерживается моделью (доступны: %s)" % (hint, ", ".join(model_langs))
    )
