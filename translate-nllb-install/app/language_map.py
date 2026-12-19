# -*- coding: utf-8 -*-
"""ISO 639 / Whisper-like codes → NLLB-200 FLORES codes + GlotLID helpers."""

from __future__ import annotations

import re

DEFAULT_TARGET_NLLB = "rus_Cyrl"
DEFAULT_TARGET_ISO = "ru"

# Полный набор направлений NLLB-200 (FLORES). Модель умеет все эти коды.
NLLB_200_CODES: tuple[str, ...] = (
    "ace_Arab", "ace_Latn", "acm_Arab", "acq_Arab", "aeb_Arab", "afr_Latn", "ajp_Arab",
    "aka_Latn", "amh_Ethi", "apc_Arab", "arb_Arab", "ars_Arab", "ary_Arab", "arz_Arab",
    "asm_Beng", "ast_Latn", "awa_Deva", "ayr_Latn", "azb_Arab", "azj_Latn", "bak_Cyrl",
    "bam_Latn", "ban_Latn", "bel_Cyrl", "bem_Latn", "ben_Beng", "bho_Deva", "bjn_Arab",
    "bjn_Latn", "bod_Tibt", "bos_Latn", "bug_Latn", "bul_Cyrl", "cat_Latn", "ceb_Latn",
    "ces_Latn", "cjk_Latn", "ckb_Arab", "crh_Latn", "cym_Latn", "dan_Latn", "deu_Latn",
    "dik_Latn", "dyu_Latn", "dzo_Tibt", "ell_Grek", "eng_Latn", "epo_Latn", "est_Latn",
    "eus_Latn", "ewe_Latn", "fao_Latn", "pes_Arab", "fij_Latn", "fin_Latn", "fon_Latn",
    "fra_Latn", "fur_Latn", "fuv_Latn", "gla_Latn", "gle_Latn", "glg_Latn", "grn_Latn",
    "guj_Gujr", "hat_Latn", "hau_Latn", "heb_Hebr", "hin_Deva", "hne_Deva", "hrv_Latn",
    "hun_Latn", "hye_Armn", "ibo_Latn", "ilo_Latn", "ind_Latn", "isl_Latn", "ita_Latn",
    "jav_Latn", "jpn_Jpan", "kab_Latn", "kac_Latn", "kam_Latn", "kan_Knda", "kas_Arab",
    "kas_Deva", "kat_Geor", "knc_Arab", "knc_Latn", "kaz_Cyrl", "kbp_Latn", "kea_Latn",
    "khm_Khmr", "kik_Latn", "kin_Latn", "kir_Cyrl", "kmb_Latn", "kon_Latn", "kor_Hang",
    "kmr_Latn", "lao_Laoo", "lvs_Latn", "lij_Latn", "lim_Latn", "lin_Latn", "lit_Latn",
    "lmo_Latn", "ltg_Latn", "ltz_Latn", "lua_Latn", "lug_Latn", "luo_Latn", "lus_Latn",
    "mag_Deva", "mai_Deva", "mal_Mlym", "mar_Deva", "min_Latn", "mkd_Cyrl", "plt_Latn",
    "mlt_Latn", "mni_Beng", "khk_Cyrl", "mos_Latn", "mri_Latn", "zsm_Latn", "mya_Mymr",
    "nld_Latn", "nno_Latn", "nob_Latn", "npi_Deva", "nso_Latn", "nus_Latn", "nya_Latn",
    "oci_Latn", "gaz_Latn", "ory_Orya", "pag_Latn", "pan_Guru", "pap_Latn", "pol_Latn",
    "por_Latn", "prs_Arab", "pbt_Arab", "quy_Latn", "ron_Latn", "run_Latn", "rus_Cyrl",
    "sag_Latn", "san_Deva", "sat_Beng", "scn_Latn", "shn_Mymr", "sin_Sinh", "slk_Latn",
    "slv_Latn", "smo_Latn", "sna_Latn", "snd_Arab", "som_Latn", "sot_Latn", "spa_Latn",
    "als_Latn", "srd_Latn", "srp_Cyrl", "ssw_Latn", "sun_Latn", "swe_Latn", "swh_Latn",
    "szl_Latn", "tam_Taml", "tat_Cyrl", "tel_Telu", "tgk_Cyrl", "tgl_Latn", "tha_Thai",
    "tir_Ethi", "taq_Latn", "taq_Tfng", "tpi_Latn", "tsn_Latn", "tso_Latn", "tuk_Latn",
    "tum_Latn", "tur_Latn", "twi_Latn", "tzm_Tfng", "uig_Arab", "ukr_Cyrl", "umb_Latn",
    "urd_Arab", "uzn_Latn", "uzn_Cyrl", "vec_Latn", "vie_Latn", "war_Latn", "wol_Latn",
    "xho_Latn", "ydd_Hebr", "yor_Latn", "yue_Hant", "zho_Hans", "zho_Hant", "zul_Latn",
)

SUPPORTED_NLLB: tuple[str, ...] = NLLB_200_CODES
_NLLB_SET = frozenset(NLLB_200_CODES)

# ISO 639-1 / Whisper-like / ISO-3 алиасы → NLLB (скрипт по умолчанию).
ISO_TO_NLLB: dict[str, str] = {
    # СНГ / тюркские
    "ru": "rus_Cyrl", "rus": "rus_Cyrl",
    "ky": "kir_Cyrl", "kir": "kir_Cyrl",
    "uz": "uzn_Latn", "uzb": "uzn_Latn", "uzn": "uzn_Latn",
    "kk": "kaz_Cyrl", "kaz": "kaz_Cyrl",
    "tg": "tgk_Cyrl", "tgk": "tgk_Cyrl",
    "tk": "tuk_Latn", "tuk": "tuk_Latn",
    "az": "azj_Latn", "aze": "azj_Latn", "azj": "azj_Latn",
    "hy": "hye_Armn", "hye": "hye_Armn", "arm": "hye_Armn",
    "ka": "kat_Geor", "kat": "kat_Geor", "geo": "kat_Geor",
    "be": "bel_Cyrl", "bel": "bel_Cyrl",
    "uk": "ukr_Cyrl", "ukr": "ukr_Cyrl",
    "mo": "ron_Latn", "ro": "ron_Latn", "ron": "ron_Latn",
    "tt": "tat_Cyrl", "tat": "tat_Cyrl",
    "ba": "bak_Cyrl", "bak": "bak_Cyrl",
    "crh": "crh_Latn",
    # CJK
    "zh": "zho_Hans", "zho": "zho_Hans", "cmn": "zho_Hans",
    "yue": "yue_Hant",
    "ko": "kor_Hang", "kor": "kor_Hang",
    "ja": "jpn_Jpan", "jpn": "jpn_Jpan",
    # частые
    "en": "eng_Latn", "eng": "eng_Latn",
    "tr": "tur_Latn", "tur": "tur_Latn",
    "ar": "arb_Arab", "arb": "arb_Arab",
    "fa": "pes_Arab", "pes": "pes_Arab", "fas": "pes_Arab",
    "hi": "hin_Deva", "hin": "hin_Deva",
    "de": "deu_Latn", "deu": "deu_Latn", "ger": "deu_Latn",
    "fr": "fra_Latn", "fra": "fra_Latn", "fre": "fra_Latn",
    "es": "spa_Latn", "spa": "spa_Latn",
    "it": "ita_Latn", "ita": "ita_Latn",
    "pt": "por_Latn", "por": "por_Latn",
    "pl": "pol_Latn", "pol": "pol_Latn",
    "cs": "ces_Latn", "ces": "ces_Latn",
    "sk": "slk_Latn", "slk": "slk_Latn",
    "bg": "bul_Cyrl", "bul": "bul_Cyrl",
    "sr": "srp_Cyrl", "srp": "srp_Cyrl",
    "hr": "hrv_Latn", "hrv": "hrv_Latn",
    "bs": "bos_Latn", "bos": "bos_Latn",
    "sl": "slv_Latn", "slv": "slv_Latn",
    "lt": "lit_Latn", "lit": "lit_Latn",
    "lv": "lvs_Latn", "lvs": "lvs_Latn",
    "et": "est_Latn", "est": "est_Latn",
    "fi": "fin_Latn", "fin": "fin_Latn",
    "sv": "swe_Latn", "swe": "swe_Latn",
    "nl": "nld_Latn", "nld": "nld_Latn",
    "el": "ell_Grek", "ell": "ell_Grek", "gre": "ell_Grek",
    "he": "heb_Hebr", "heb": "heb_Hebr",
    "th": "tha_Thai", "tha": "tha_Thai",
    "vi": "vie_Latn", "vie": "vie_Latn",
    "id": "ind_Latn", "ind": "ind_Latn",
    "ms": "zsm_Latn", "zsm": "zsm_Latn",
    "mn": "khk_Cyrl", "khk": "khk_Cyrl",
    "bn": "ben_Beng", "ben": "ben_Beng",
    "ta": "tam_Taml", "tam": "tam_Taml",
    "te": "tel_Telu", "tel": "tel_Telu",
    "ml": "mal_Mlym", "mal": "mal_Mlym",
    "kn": "kan_Knda", "kan": "kan_Knda",
    "gu": "guj_Gujr", "guj": "guj_Gujr",
    "pa": "pan_Guru", "pan": "pan_Guru",
    "ur": "urd_Arab", "urd": "urd_Arab",
    "ne": "npi_Deva", "npi": "npi_Deva", "nep": "npi_Deva",
    "si": "sin_Sinh", "sin": "sin_Sinh",
    "my": "mya_Mymr", "mya": "mya_Mymr",
    "km": "khm_Khmr", "khm": "khm_Khmr",
    "lo": "lao_Laoo", "lao": "lao_Laoo",
    "ka": "kat_Geor",
    "am": "amh_Ethi", "amh": "amh_Ethi",
    "sw": "swh_Latn", "swh": "swh_Latn",
    "af": "afr_Latn", "afr": "afr_Latn",
    "sq": "als_Latn", "als": "als_Latn",
    "eu": "eus_Latn", "eus": "eus_Latn",
    "ca": "cat_Latn", "cat": "cat_Latn",
    "cy": "cym_Latn", "cym": "cym_Latn",
    "da": "dan_Latn", "dan": "dan_Latn",
    "no": "nob_Latn", "nb": "nob_Latn", "nob": "nob_Latn", "nn": "nno_Latn",
    "is": "isl_Latn", "isl": "isl_Latn",
    "ga": "gle_Latn", "gle": "gle_Latn",
    "gd": "gla_Latn", "gla": "gla_Latn",
    "gl": "glg_Latn", "glg": "glg_Latn",
    "hu": "hun_Latn", "hun": "hun_Latn",
    "mk": "mkd_Cyrl", "mkd": "mkd_Cyrl",
    "mt": "mlt_Latn", "mlt": "mlt_Latn",
    "tl": "tgl_Latn", "tgl": "tgl_Latn", "fil": "tgl_Latn",
    "ug": "uig_Arab", "uig": "uig_Arab",
    "yi": "ydd_Hebr", "ydd": "ydd_Hebr",
    "yo": "yor_Latn", "yor": "yor_Latn",
    "zu": "zul_Latn", "zul": "zul_Latn",
    "xh": "xho_Latn", "xho": "xho_Latn",
    "so": "som_Latn", "som": "som_Latn",
    "ha": "hau_Latn", "hau": "hau_Latn",
    "ig": "ibo_Latn", "ibo": "ibo_Latn",
    "rw": "kin_Latn", "kin": "kin_Latn",
    "ny": "nya_Latn", "nya": "nya_Latn",
    "sn": "sna_Latn", "sna": "sna_Latn",
    "st": "sot_Latn", "sot": "sot_Latn",
    "tn": "tsn_Latn", "tsn": "tsn_Latn",
    "wo": "wol_Latn", "wol": "wol_Latn",
    "jv": "jav_Latn", "jav": "jav_Latn",
    "su": "sun_Latn", "sun": "sun_Latn",
    "ceb": "ceb_Latn",
    "eo": "epo_Latn", "epo": "epo_Latn",
    "ht": "hat_Latn", "hat": "hat_Latn",
    "lb": "ltz_Latn", "ltz": "ltz_Latn",
    "oc": "oci_Latn", "oci": "oci_Latn",
    "sa": "san_Deva", "san": "san_Deva",
    "sd": "snd_Arab", "snd": "snd_Arab",
    "sm": "smo_Latn", "smo": "smo_Latn",
    "ti": "tir_Ethi", "tir": "tir_Ethi",
    "bo": "bod_Tibt", "bod": "bod_Tibt",
    "dz": "dzo_Tibt", "dzo": "dzo_Tibt",
    "ps": "pbt_Arab", "pbt": "pbt_Arab", "pus": "pbt_Arab",
    "ku": "kmr_Latn", "kmr": "kmr_Latn",
    "ckb": "ckb_Arab",
    "as": "asm_Beng", "asm": "asm_Beng",
    "or": "ory_Orya", "ory": "ory_Orya",
    "mr": "mar_Deva", "mar": "mar_Deva",
    "mai": "mai_Deva",
    "bho": "bho_Deva",
    "lus": "lus_Latn",
    "mni": "mni_Beng",
}

# NLLB → предпочтительный ISO-1 (Whisper-like), иначе ISO-3.
NLLB_TO_ISO: dict[str, str] = {}
for _iso, _nllb in ISO_TO_NLLB.items():
    if len(_iso) == 2 and _nllb not in NLLB_TO_ISO:
        NLLB_TO_ISO[_nllb] = _iso
# явные уточнения
NLLB_TO_ISO.update(
    {
        "uzn_Cyrl": "uz",
        "zho_Hant": "zh",
        "yue_Hant": "yue",
        "nob_Latn": "no",
        "nno_Latn": "nn",
        "swh_Latn": "sw",
        "als_Latn": "sq",
        "kmr_Latn": "ku",
        "ckb_Arab": "ckb",
        "npi_Deva": "ne",
        "khk_Cyrl": "mn",
        "zsm_Latn": "ms",
        "ceb_Latn": "ceb",
        "ydd_Hebr": "yi",
    }
)

_CYRILLIC_RE = re.compile(r"[\u0400-\u04FF]")
_LATIN_RE = re.compile(r"[A-Za-z]")


def normalize_iso(code: str | None) -> str | None:
    if not code:
        return None
    c = code.strip().lower().replace("_", "-")
    if "-" in c:
        c = c.split("-", 1)[0]
    if c in ("none", "und", "unknown", "undefined", "auto", "zxx"):
        return None
    return c


def strip_glotlid_label(label: str) -> str:
    s = label.strip()
    if s.startswith("__label__"):
        s = s[len("__label__") :]
    return s


def _has_cyrillic(text: str) -> bool:
    return bool(_CYRILLIC_RE.search(text or ""))


def _has_latin(text: str) -> bool:
    return bool(_LATIN_RE.search(text or ""))


def _looks_traditional_chinese(text: str) -> bool:
    trad_markers = "國語體東車門開關學龍馬風"
    return any(ch in (text or "") for ch in trad_markers)


def refine_script(nllb_code: str, text: str) -> str:
    if nllb_code.startswith("uzn_"):
        if _has_cyrillic(text) and not _has_latin(text):
            return "uzn_Cyrl"
        if _has_latin(text):
            return "uzn_Latn"
        return nllb_code
    if nllb_code.startswith("zho_"):
        return "zho_Hant" if _looks_traditional_chinese(text) else "zho_Hans"
    return nllb_code


def _normalize_nllb_token(code: str) -> str:
    parts = code.strip().split("_", 1)
    if len(parts) != 2:
        return code
    lang, script = parts[0].lower(), parts[1]
    script_norm = {
        "cyrl": "Cyrl", "latn": "Latn", "arab": "Arab", "hans": "Hans", "hant": "Hant",
        "hang": "Hang", "jpan": "Jpan", "armn": "Armn", "geor": "Geor", "deva": "Deva",
        "thai": "Thai", "grek": "Grek", "hebr": "Hebr", "beng": "Beng", "tibt": "Tibt",
        "ethi": "Ethi", "gujr": "Gujr", "guru": "Guru", "knda": "Knda", "mlym": "Mlym",
        "mymr": "Mymr", "orya": "Orya", "sinh": "Sinh", "taml": "Taml", "telu": "Telu",
        "tfng": "Tfng", "laoo": "Laoo", "khmr": "Khmr", "hani": "Hani",
    }.get(script.lower(), script[:1].upper() + script[1:] if script else script)
    return f"{lang}_{script_norm}"


def glotlid_to_nllb(glot_label: str, text: str = "") -> str | None:
    raw = strip_glotlid_label(glot_label)
    if not raw or raw.startswith(("und", "zxx")):
        return None

    if "_" in raw:
        aliases = {
            "uzb_Latn": "uzn_Latn",
            "uzb_Cyrl": "uzn_Cyrl",
            "cmn_Hans": "zho_Hans",
            "cmn_Hant": "zho_Hant",
            "cmn_Hani": "zho_Hans",
            "fas_Arab": "pes_Arab",
            "aze_Latn": "azj_Latn",
        }
        mapped = aliases.get(raw, _normalize_nllb_token(raw))
        if mapped.endswith("_Hani"):
            lang = mapped.split("_", 1)[0].lower()
            if lang in ("cmn", "zho", "zh"):
                return refine_script("zho_Hans", text)
        if mapped in _NLLB_SET or mapped in NLLB_TO_ISO:
            return refine_script(mapped, text)
        # неизвестный script-код: пробуем ISO-3 префикс
        lang = mapped.split("_", 1)[0].lower()
        via = ISO_TO_NLLB.get(lang)
        if via:
            return refine_script(via, text)
        return mapped if "_" in mapped else None

    lang = raw.lower()
    via_iso = ISO_TO_NLLB.get(lang)
    if via_iso:
        return refine_script(via_iso, text)
    if lang == "cmn":
        return refine_script("zho_Hans", text)
    # ISO-3 → первый подходящий NLLB код
    for code in NLLB_200_CODES:
        if code.startswith(lang + "_"):
            return refine_script(code, text)
    return None


def iso_to_nllb(iso_code: str | None, text: str = "") -> str | None:
    if iso_code and "_" in iso_code and len(iso_code) >= 7:
        cand = _normalize_nllb_token(iso_code)
        aliases = {"uzb_Latn": "uzn_Latn", "uzb_Cyrl": "uzn_Cyrl", "cmn_Hans": "zho_Hans", "cmn_Hant": "zho_Hant"}
        cand = aliases.get(cand, cand)
        if cand in _NLLB_SET or "_" in cand:
            return refine_script(cand, text)

    iso = normalize_iso(iso_code)
    if not iso:
        return None
    base = ISO_TO_NLLB.get(iso)
    if base:
        return refine_script(base, text)
    # ISO-3 без явного алиаса → поиск в NLLB-200
    for code in NLLB_200_CODES:
        if code.startswith(iso + "_"):
            return refine_script(code, text)
    return None


def nllb_to_iso(nllb_code: str | None) -> str | None:
    if not nllb_code:
        return None
    if nllb_code in NLLB_TO_ISO:
        return NLLB_TO_ISO[nllb_code]
    lang = nllb_code.split("_", 1)[0].lower()
    for iso1, nllb in ISO_TO_NLLB.items():
        if nllb.split("_", 1)[0] == lang and len(iso1) == 2:
            return iso1
    return lang


def resolve_target_nllb(target: str | None) -> str:
    if not target or not str(target).strip():
        return DEFAULT_TARGET_NLLB
    mapped = iso_to_nllb(target, "")
    return mapped or DEFAULT_TARGET_NLLB


def list_supported_iso() -> list[str]:
    """Короткие коды для клиентов: предпочтительно ISO-639-1 (2 буквы)."""
    codes = {v for v in NLLB_TO_ISO.values() if len(v) == 2}
    codes.update(k for k in ISO_TO_NLLB if len(k) == 2)
    # плюс частые без ISO-1 (ceb, ckb, yue…)
    codes.update(v for v in NLLB_TO_ISO.values() if len(v) == 3)
    return sorted(c for c in codes if c.isalpha())


def list_supported_nllb() -> list[str]:
    return list(NLLB_200_CODES)


def nllb_language_count() -> int:
    return len(NLLB_200_CODES)
