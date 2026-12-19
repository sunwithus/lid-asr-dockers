# -*- coding: utf-8 -*-
"""NLLB-200 via CTranslate2 + HuggingFace tokenizer."""

from __future__ import annotations

import logging
import os
import re
from pathlib import Path

log = logging.getLogger("nllb_engine")

# U+02BB — узбекская латиница (oʻ, gʻ); ASCII U+0027 в BPE NLLB — отдельный токен и ломает beam.
_UZ_APOSTROPHE_IN_WORD = re.compile(r"(?<=\w)'(?=\w)")
_UZ_APOSTROPHE_TRAIL = re.compile(r"(?<=\w)'(?=\s|$|[^\w])")
_SENT_SPLIT = re.compile(r"(?<=[.!?…])\s+|\n+")
_MULTI_SPACE = re.compile(r"\s+")
_LATIN_LETTER = re.compile(r"[A-Za-z\u00c0-\u00ff]")
_CYR_LETTER = re.compile(
    r"[\u0410-\u044f\u0401\u0451\u0406\u0456\u0407\u0457"
    r"\u040e\u045e\u049a\u049b\u0492\u0493\u04b2\u04b3]"
)
_UZ_CYR_MARKERS = re.compile(r"[\u045e\u049b\u0493\u04b3\u040e\u049a\u0492\u04b2]")
# Псевдоперевод: латиницу набрали кириллицей / оставили разговорные узб. куски.
_UZ_CYR_LEFTOVER = re.compile(
    r"(?i)\b(?:ассалом(?:у)?|алайкум|алейкум|ака|иша|ана|диш|"
    r"я?хшимисиз|самасизми|айтдик(?:ку|ки)?|қайтариб|олиб|келтириб|"
    r"ташлаган|билмайман|қўяман|олдимда|бўлган|терьеайми|кеча)\b"
)

_UZ_FIXED_PHRASES: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"(?i)\bal+\s+assalomu\s+alaykum\b"), "Алло, здравствуйте."),
    (re.compile(r"(?i)\bassalomu\s+alaykum\b"), "Здравствуйте."),
    (re.compile(r"(?i)\bassalom\b"), "Здравствуйте."),
    (re.compile(r"(?i)(?:^|\s)alo\b"), " Алло."),
]


class NllbEngine:
    engine_name = "NLLB-200"

    def __init__(self) -> None:
        self._translator = None
        self._tokenizer = None
        self.device = os.environ.get("NLLB_DEVICE", "cuda").strip().lower()
        self.model_dir = os.environ.get("NLLB_MODEL_LOCAL", "/mnt/nllb")
        self.model_name = os.environ.get(
            "NLLB_MODEL_NAME", "facebook/nllb-200-distilled-600M"
        )
        self.max_input_tokens = int(os.environ.get("NLLB_MAX_INPUT_TOKENS", "512"))
        self.beam_size = int(os.environ.get("NLLB_BEAM_SIZE", "4"))
        self.max_decoding_length = int(os.environ.get("NLLB_MAX_DECODING_LENGTH", "256"))
        self.repetition_penalty = float(os.environ.get("NLLB_REPETITION_PENALTY", "1.05"))
        self.no_repeat_ngram_size = int(os.environ.get("NLLB_NO_REPEAT_NGRAM_SIZE", "0"))
        self.normalize_uz_apostrophe = os.environ.get(
            "NLLB_NORMALIZE_UZ_APOSTROPHE", "1"
        ).strip().lower() not in ("0", "false", "no")
        self.max_segment_words = max(3, int(os.environ.get("NLLB_MAX_SEGMENT_WORDS", "6")))
        self.max_segment_chars = max(24, int(os.environ.get("NLLB_MAX_SEGMENT_CHARS", "55")))
        self.retry_on_copy = os.environ.get(
            "NLLB_RETRY_ON_COPY", "1"
        ).strip().lower() not in ("0", "false", "no")
        self.fix_uz_phrases = os.environ.get(
            "NLLB_FIX_UZ_PHRASES", "1"
        ).strip().lower() not in ("0", "false", "no")

    def load_models(self) -> None:
        import ctranslate2
        from transformers import AutoTokenizer

        root = Path(self.model_dir)
        if not root.is_dir():
            raise FileNotFoundError(f"NLLB model dir not found: {self.model_dir}")

        tok_dir = root
        if not (root / "tokenizer_config.json").is_file() and not (
            root / "sentencepiece.bpe.model"
        ).is_file():
            if (root / "tokenizer").is_dir():
                tok_dir = root / "tokenizer"

        compute_type = os.environ.get("NLLB_COMPUTE_TYPE", "").strip()
        if not compute_type:
            compute_type = "float16" if self.device.startswith("cuda") else "int8"

        device = "cuda" if self.device.startswith("cuda") else "cpu"
        if device == "cuda":
            try:
                n_gpu = int(ctranslate2.get_cuda_device_count())
            except Exception:
                n_gpu = 0
            if n_gpu <= 0:
                log.warning("CUDA недоступна — NLLB на CPU (int8)")
                device = "cpu"
                self.device = "cpu"
                compute_type = "int8"

        if device == "cpu" and compute_type == "float16":
            log.warning("float16 на CPU не поддерживается — NLLB compute_type=int8")
            compute_type = "int8"

        log.info(
            "Loading NLLB CT2 from %s (device=%s compute_type=%s)",
            root,
            device,
            compute_type,
        )
        self._translator = ctranslate2.Translator(
            str(root),
            device=device,
            compute_type=compute_type,
        )
        log.info("Loading tokenizer from %s", tok_dir)
        self._tokenizer = AutoTokenizer.from_pretrained(
            str(tok_dir), local_files_only=True
        )
        log.info(
            "NLLB ready (%s) segment_words=%s segment_chars=%s",
            self.model_name,
            self.max_segment_words,
            self.max_segment_chars,
        )

    def _prepare_source_text(self, text: str, src_nllb: str, tgt_nllb: str) -> str:
        text = _MULTI_SPACE.sub(" ", (text or "").strip())
        if not text:
            return ""
        if not src_nllb.startswith("uzn_"):
            return text

        if self.normalize_uz_apostrophe:
            text = _UZ_APOSTROPHE_IN_WORD.sub("\u02bb", text)
            text = _UZ_APOSTROPHE_TRAIL.sub("\u02bb", text)

        if self.fix_uz_phrases and tgt_nllb.startswith("rus_"):
            for pat, repl in _UZ_FIXED_PHRASES:
                text = pat.sub(repl, text)
            text = _MULTI_SPACE.sub(" ", text).strip()
        return text

    def translate(self, text: str, src_nllb: str, tgt_nllb: str) -> str:
        if self._translator is None or self._tokenizer is None:
            raise RuntimeError("NLLB not loaded")

        text = self._prepare_source_text(text, src_nllb, tgt_nllb)
        if not text:
            return ""
        if src_nllb == tgt_nllb:
            return text

        max_words = self.max_segment_words
        max_chars = self.max_segment_chars
        # Мелкие куски нужны только для «грязного» ASR без пунктуации.
        # На нормальных предложениях они отрезают хвост (etgan. → «Он сделал это.»).
        if src_nllb.startswith("uzn_") and tgt_nllb.startswith("rus_"):
            if self._looks_clean_text(text):
                max_words = max(max_words, 64)
                max_chars = max(max_chars, 480)
            else:
                max_words = min(max_words, 6)
                max_chars = min(max_chars, 55)

        chunks = self._merge_orphan_chunks(
            self._split_chunks(text, max_chars=max_chars, max_words=max_words)
        )
        outs = self._translate_many(chunks, src_nllb, tgt_nllb)

        if self.retry_on_copy and tgt_nllb.startswith("rus_") and not self._looks_clean_text(text):
            need_retry = [
                i for i, (s, o) in enumerate(zip(chunks, outs)) if self._looks_untranslated(s, o)
            ]
            if need_retry:
                refined = list(outs)
                for i in need_retry:
                    src_chunk = chunks[i]
                    sub = self._merge_orphan_chunks(
                        self._split_chunks(src_chunk, max_chars=40, max_words=3)
                    )
                    if len(sub) <= 1:
                        continue
                    pieces = self._translate_many(sub, src_nllb, tgt_nllb)
                    final_pieces: list[str] = []
                    for s, p in zip(sub, pieces):
                        if self._looks_untranslated(s, p) and len(s.split()) > 1:
                            tiny = self._merge_orphan_chunks(
                                self._split_chunks(s, max_chars=24, max_words=2),
                                min_words=2,
                            )
                            if len(tiny) > 1:
                                final_pieces.append(
                                    " ".join(self._translate_many(tiny, src_nllb, tgt_nllb))
                                )
                                continue
                        final_pieces.append(p)
                    refined[i] = " ".join(x for x in final_pieces if x).strip()
                outs = refined

        joined = " ".join(x for x in outs if x).strip()
        if src_nllb.startswith("uzn_") and tgt_nllb.startswith("rus_"):
            joined = self._postprocess_uz_ru(joined)
        return joined

    @staticmethod
    def _looks_clean_text(text: str) -> bool:
        """Новостной/литературный текст с пунктуацией — не резать по 6 слов."""
        t = (text or "").strip()
        if not t or not re.search(r"[.!?]", t):
            return False
        words = t.split()
        if len(words) < 6:
            return False
        # Много «слов»-мусора без гласных / односимвольных — скорее ASR.
        junk = sum(1 for w in words if len(re.sub(r"[^\w]", "", w, flags=re.UNICODE)) <= 2)
        if junk / max(1, len(words)) > 0.25:
            return False
        return True

    @staticmethod
    def _merge_orphan_chunks(chunks: list[str], min_words: int = 3) -> list[str]:
        """Хвост из 1–2 слов (etgan.) приклеить к предыдущему сегменту."""
        if not chunks:
            return []
        out: list[str] = [chunks[0]]
        for c in chunks[1:]:
            c = c.strip()
            if not c:
                continue
            if len(c.split()) < min_words:
                out[-1] = f"{out[-1]} {c}".strip()
            else:
                out.append(c)
        if len(out) >= 2 and len(out[0].split()) < min_words:
            out[1] = f"{out[0]} {out[1]}".strip()
            out = out[1:]
        return out

    @staticmethod
    def _postprocess_uz_ru(text: str) -> str:
        # Устойчивые разговорные обращения, которые NLLB часто оставляет как есть.
        text = re.sub(r"(?i)\bака\b", "брат", text)
        text = re.sub(r"(?i)\bука\b", "брат", text)
        text = re.sub(r"\.{2,}", ".", text)
        text = re.sub(r"\s{2,}", " ", text)
        text = re.sub(r"\s+([,.!?])", r"\1", text)
        text = re.sub(r"([.!?])\1+", r"\1", text)
        return text.strip()

    def _translate_many(self, chunks: list[str], src_nllb: str, tgt_nllb: str) -> list[str]:
        if not chunks:
            return []
        tok = self._tokenizer
        tok.src_lang = src_nllb

        batch_src: list[list[str]] = []
        batch_idx: list[int] = []
        outs: list[str | None] = [None] * len(chunks)

        for i, chunk in enumerate(chunks):
            chunk = (chunk or "").strip()
            if not chunk:
                outs[i] = ""
                continue
            if tgt_nllb.startswith("rus_") and self._is_mostly_russian(chunk):
                outs[i] = chunk
                continue
            inputs = tok(
                chunk,
                return_tensors=None,
                truncation=True,
                max_length=self.max_input_tokens,
            )
            batch_src.append(tok.convert_ids_to_tokens(inputs["input_ids"]))
            batch_idx.append(i)

        if batch_src:
            max_src = max(len(x) for x in batch_src)
            results = self._translator.translate_batch(
                batch_src,
                target_prefix=[[tgt_nllb]] * len(batch_src),
                beam_size=self.beam_size,
                max_decoding_length=min(
                    self.max_decoding_length, max(32, max_src * 2)
                ),
                replace_unknowns=True,
                repetition_penalty=self.repetition_penalty,
                no_repeat_ngram_size=self.no_repeat_ngram_size,
            )
            for j, res in enumerate(results):
                hyp = res.hypotheses[0]
                if hyp and hyp[0] == tgt_nllb:
                    hyp = hyp[1:]
                hyp = [t for t in hyp if t not in ("</s>", "<s>", "<pad>")]
                outs[batch_idx[j]] = tok.convert_tokens_to_string(hyp).strip()

        return [x or "" for x in outs]

    @staticmethod
    def _is_mostly_russian(text: str) -> bool:
        latin = len(_LATIN_LETTER.findall(text))
        cyr = len(_CYR_LETTER.findall(text))
        if cyr == 0:
            return False
        return cyr / max(1, latin + cyr) >= 0.85 and not _UZ_CYR_MARKERS.search(text)

    @staticmethod
    def _looks_untranslated(src: str, out: str) -> bool:
        if not out:
            return False
        if _UZ_CYR_MARKERS.search(out) or _UZ_CYR_LEFTOVER.search(out):
            return True
        latin = len(_LATIN_LETTER.findall(out))
        cyr = len(_CYR_LETTER.findall(out))
        letters = latin + cyr
        if letters and latin / letters >= 0.18:
            return True
        src_toks = {
            t.lower() for t in re.findall(r"[A-Za-z\u00c0-\u00ff\u02bb']{3,}", src)
        }
        out_latin = {
            t.lower() for t in re.findall(r"[A-Za-z\u00c0-\u00ff]{3,}", out)
        }
        if (
            src_toks
            and out_latin
            and len(src_toks & out_latin) / max(1, len(out_latin)) >= 0.3
        ):
            return True
        return False

    @classmethod
    def _split_chunks(
        cls, text: str, max_chars: int = 55, max_words: int = 6
    ) -> list[str]:
        text = (text or "").strip()
        if not text:
            return []
        if len(text) <= max_chars and len(text.split()) <= max_words:
            return [text]

        raw_parts = [p.strip() for p in _SENT_SPLIT.split(text) if p and p.strip()]
        if not raw_parts:
            raw_parts = [text]

        packed: list[str] = []
        for part in raw_parts:
            if len(part) <= max_chars and len(part.split()) <= max_words:
                packed.append(part)
            else:
                packed.extend(cls._split_by_words(part, max_chars, max_words))
        return packed or [text[:max_chars]]

    @staticmethod
    def _split_by_words(text: str, max_chars: int, max_words: int) -> list[str]:
        words = text.split()
        if not words:
            return []
        out: list[str] = []
        buf: list[str] = []
        size = 0
        for w in words:
            add = len(w) + (1 if buf else 0)
            if buf and (len(buf) >= max_words or size + add > max_chars):
                out.append(" ".join(buf))
                buf = [w]
                size = len(w)
            else:
                buf.append(w)
                size += add
        if buf:
            out.append(" ".join(buf))
        return out
