# -*- coding: utf-8 -*-
"""
ISO 639-3 (метки MMS mms-lid-126) → (код в стиле Whisper, англ. имя).

Для MMS-нет / редких: код Whisper-расширения = сам ISO 639-3 (нижний регистр).

Whisper см. https://github.com/openai/whisper
"""

from __future__ import annotations

import json
import os
from typing import Tuple

# Все ключи MMS facebook/mms-lid-126 (ISO 639-3, lower)
_ISO3_PAIR: dict[str, tuple[str, str]] = {
    "abk": ("ab", "Abkhazian"),
    "afr": ("af", "Afrikaans"),
    "amh": ("am", "Amharic"),
    "ara": ("ar", "Arabic"),
    "asm": ("as", "Assamese"),
    "ast": ("ast", "Asturian"),
    "aze": ("az", "Azerbaijani"),
    "bak": ("ba", "Bashkir"),
    "bel": ("be", "Belarusian"),
    "ben": ("bn", "Bengali"),
    "bod": ("bo", "Tibetan"),
    "bos": ("bs", "Bosnian"),
    "bre": ("br", "Breton"),
    "bul": ("bg", "Bulgarian"),
    "cat": ("ca", "Catalan"),
    "ceb": ("ceb", "Cebuano"),
    "ckb": ("ckb", "Central Kurdish"),
    "cmn": ("zh", "Chinese"),
    "cym": ("cy", "Welsh"),
    "dan": ("da", "Danish"),
    "deu": ("de", "German"),
    "ell": ("el", "Greek"),
    "eng": ("en", "English"),
    "epo": ("eo", "Esperanto"),
    "est": ("et", "Estonian"),
    "eus": ("eu", "Basque"),
    "fas": ("fa", "Persian"),
    "fao": ("fo", "Faroese"),
    "fin": ("fi", "Finnish"),
    "fra": ("fr", "French"),
    "gle": ("ga", "Irish"),
    "glg": ("gl", "Galician"),
    "glv": ("gv", "Manx"),
    "hat": ("ht", "Haitian Creole"),
    "hau": ("ha", "Hausa"),
    "haw": ("haw", "Hawaiian"),
    "heb": ("he", "Hebrew"),
    "hin": ("hi", "Hindi"),
    "hrv": ("hr", "Croatian"),
    "hun": ("hu", "Hungarian"),
    "ibo": ("ig", "Igbo"),
    "ina": ("ia", "Interlingua"),
    "ind": ("id", "Indonesian"),
    "isl": ("is", "Icelandic"),
    "ita": ("it", "Italian"),
    "jav": ("jw", "Javanese"),
    "jpn": ("ja", "Japanese"),
    "kan": ("kn", "Kannada"),
    "kat": ("ka", "Georgian"),
    "kaz": ("kk", "Kazakh"),
    "kea": ("kea", "Kabuverdianu"),
    "khm": ("km", "Khmer"),
    "kir": ("ky", "Kyrgyz"),
    "kor": ("ko", "Korean"),
    "lao": ("lo", "Lao"),
    "lat": ("la", "Latin"),
    "lav": ("lv", "Latvian"),
    "lin": ("ln", "Lingala"),
    "lit": ("lt", "Lithuanian"),
    "ltz": ("lb", "Luxembourgish"),
    "lug": ("lg", "Ganda"),
    "luo": ("luo", "Luo"),
    "mal": ("ml", "Malayalam"),
    "mar": ("mr", "Marathi"),
    "mlg": ("mg", "Malagasy"),
    "mlt": ("mt", "Maltese"),
    "mkd": ("mk", "Macedonian"),
    "mon": ("mn", "Mongolian"),
    "mri": ("mi", "Maori"),
    "mya": ("my", "Burmese"),
    "nld": ("nl", "Dutch"),
    "nno": ("nn", "Norwegian Nynorsk"),
    "nob": ("no", "Norwegian"),
    "npi": ("ne", "Nepali"),
    "nya": ("ny", "Chichewa"),
    "oci": ("oc", "Occitan"),
    "orm": ("om", "Oromo"),
    "ory": ("or", "Oriya"),
    "pol": ("pl", "Polish"),
    "por": ("pt", "Portuguese"),
    "pus": ("ps", "Pashto"),
    "pan": ("pa", "Panjabi"),
    "ron": ("ro", "Romanian"),
    "rus": ("ru", "Russian"),
    "san": ("sa", "Sanskrit"),
    "sco": ("sco", "Scots"),
    "sin": ("si", "Sinhala"),
    "slk": ("sk", "Slovak"),
    "slv": ("sl", "Slovenian"),
    "sna": ("sn", "Shona"),
    "som": ("so", "Somali"),
    "sqi": ("sq", "Albanian"),
    "srp": ("sr", "Serbian"),
    "sun": ("su", "Sundanese"),
    "swe": ("sv", "Swedish"),
    "swh": ("sw", "Swahili"),
    "spa": ("es", "Spanish"),
    "snd": ("sd", "Sindhi"),
    "tam": ("ta", "Tamil"),
    "tat": ("tt", "Tatar"),
    "tel": ("te", "Telugu"),
    "tgk": ("tg", "Tajik"),
    "tgl": ("tl", "Tagalog"),
    "tha": ("th", "Thai"),
    "tuk": ("tk", "Turkmen"),
    "tur": ("tr", "Turkish"),
    "ukr": ("uk", "Ukrainian"),
    "urd": ("ur", "Urdu"),
    "uzb": ("uz", "Uzbek"),
    "vie": ("vi", "Vietnamese"),
    "war": ("war", "Waray"),
    "wol": ("wo", "Wolof"),
    "xho": ("xh", "Xhosa"),
    "yid": ("yi", "Yiddish"),
    "yor": ("yo", "Yoruba"),
    "yue": ("yue", "Cantonese"),
    "ces": ("cs", "Czech"),
    "zlm": ("ms", "Malay"),
    "zul": ("zu", "Zulu"),
    "ful": ("ff", "Fulah"),
    "kam": ("kam", "Kamba"),
    "grn": ("gn", "Guarani"),
    "guj": ("gu", "Gujarati"),
    "hye": ("hy", "Armenian"),
    "nso": ("nso", "Northern Sotho"),
    "umb": ("umb", "Umbundu"),
    # Kabyle популярен в антон-fast, MMS 126 может не включать kab в ответы
    "kab": ("kab", "Kabyle"),
}


def whisper_from_iso639_3(iso639_3: str | None) -> Tuple[str, str, bool]:
    if not iso639_3:
        return "und", "Unknown", False
    k = iso639_3.strip().lower()
    hit = _merged_iso3().get(k)
    if hit:
        return hit[0], hit[1], False
    if len(k) == 3 and k.isalpha():
        return k, k.upper() + " (ISO 639-3)", True
    return "und", k or "Unknown", True


_FAST_NAME_TO_ISO3: dict[str, str] = {
    "english": "eng",
    "german": "deu",
    "french": "fra",
    "dutch": "nld",
    "arabic": "ara",
    "chinese": "cmn",
    "mandarin": "cmn",
    "hindi": "hin",
    "italian": "ita",
    "japanese": "jpn",
    "korean": "kor",
    "polish": "pol",
    "portuguese": "por",
    "russian": "rus",
    "spanish": "spa",
    "swedish": "swe",
    "turkish": "tur",
    "vietnamese": "vie",
    "kyrgyz": "kir",
    "uzbek": "uzb",
    "kazakh": "kaz",
    "ukrainian": "ukr",
    "kabyle": "kab",
    "hebrew": "heb",
    "greek": "ell",
    "czech": "ces",
    "finnish": "fin",
    "danish": "dan",
    "norwegian": "nob",
    "romanian": "ron",
    "hungarian": "hun",
    "indonesian": "ind",
    "malay": "zlm",
    "thai": "tha",
    "tamil": "tam",
    "telugu": "tel",
    "bengali": "ben",
    "persian": "fas",
    "urdu": "urd",
    "cantonese": "yue",
    "javanese": "jav",
    "sundanese": "sun",
    "punjabi": "pan",
}


def iso639_3_from_fast_label(label: str) -> str | None:
    if not label:
        return None
    t = label.strip().lower()
    for sep in (" - ", ": ", "—"):
        if sep in t:
            t = t.split(sep, 1)[0].strip()
    if " " in t:
        t = t.split()[0].strip()
    return _FAST_NAME_TO_ISO3.get(t)


# Дополнение из файла без дублей ключей (опционально)
def _deep_merge_overlay(base: dict, overlay: dict) -> None:
    for k, v in overlay.items():
        if isinstance(v, (list, tuple)) and len(v) >= 2:
            base[k.lower()] = (str(v[0]), str(v[1]))
        elif isinstance(v, dict):
            whisper = v.get("whisper_code") or v.get("code")
            name = v.get("name") or v.get("english")
            if whisper and name:
                base[k.lower()] = (str(whisper), str(name))


def whisper_like_codes_known() -> list[dict]:
    return [
        {"iso639_3": k, "language_code": v[0], "language_name": v[1]}
        for k, v in sorted(_merged_iso3().items())
    ]


def load_overlay_if_any() -> dict[str, tuple[str, str]]:
    merged = dict(_ISO3_PAIR)
    p = os.path.join(os.path.dirname(__file__), "language_overlay.json")
    if os.path.isfile(p):
        with open(p, encoding="utf-8") as f:
            o = json.load(f)
            _deep_merge_overlay(merged, o)
    return merged


_EXTENDED_CACHE: dict[str, tuple[str, str]] | None = None


def _merged_iso3() -> dict[str, tuple[str, str]]:
    global _EXTENDED_CACHE
    if _EXTENDED_CACHE is None:
        _EXTENDED_CACHE = load_overlay_if_any()
    return _EXTENDED_CACHE


EXTRA_WHISPER_STYLE_CODES: tuple[str, ...] = tuple(
    sorted({v[0] for v in _ISO3_PAIR.values()})
)

