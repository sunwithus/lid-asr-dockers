# -*- coding: utf-8 -*-
"""FLEURS Tajik 20 clips: vosk-tajik vs gigaam-multi-v2-audiocpp."""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(r"D:\LanguagesTest\Таджикский.язык")
OUT = Path(__file__).resolve().parents[1] / "tajik_fleurs_compare.json"


def norm(t: str) -> str:
    return re.sub(r"\s+", " ", (t or "").lower().strip())


def _edit_rate(ref: str, hyp: str, *, char_level: bool) -> float:
    if char_level:
        r, h = norm(ref), norm(hyp)
        r_tok, h_tok = list(r), list(h)
    else:
        r_tok, h_tok = norm(ref).split(), norm(hyp).split()
    n = len(r_tok)
    if n == 0:
        return 0.0 if not h_tok else 1.0
    dp = list(range(len(h_tok) + 1))
    for i in range(1, n + 1):
        prev = dp[0]
        dp[0] = i
        for j in range(1, len(h_tok) + 1):
            cur = dp[j]
            cost = 0 if r_tok[i - 1] == h_tok[j - 1] else 1
            dp[j] = min(dp[j] + 1, dp[j - 1] + 1, prev + cost)
            prev = cur
    return dp[len(h_tok)] / n


def wer(ref: str, hyp: str) -> float:
    return _edit_rate(ref, hyp, char_level=False)


def cer(ref: str, hyp: str) -> float:
    return _edit_rate(ref, hyp, char_level=True)


def transcribe(port: int, wav: Path, lang: str, vad: bool) -> str:
    cmd = [
        "curl.exe",
        "-s",
        "-F",
        f"file=@{wav}",
        "-F",
        f"language={lang}",
        "-F",
        f"vad_filter={'true' if vad else 'false'}",
        f"http://127.0.0.1:{port}/v1/audio/transcriptions",
    ]
    out = subprocess.check_output(cmd)
    data = json.loads(out.decode("utf-8"))
    if "text" in data:
        return str(data["text"])
    if "error" in data:
        raise RuntimeError(data["error"])
    raise RuntimeError(out[:500])


def main() -> int:
    manifest = json.loads((ROOT / "manifest.json").read_text(encoding="utf-8"))
    # Silero VAD v6 (silero_vad_v6.onnx) загружается в sherpa-onnx; vosk проверяем с vad_filter=true.
    engines = [
        ("vosk-tajik-0.63", 2712, "tg", True),
        ("gigaam-multi-v2", 8015, "auto", False),
    ]

    rows = []
    for item in manifest:
        wav = ROOT / item["file"]
        ref = item["transcription"]
        row: dict = {"id": item["id"], "reference": ref}
        for name, port, lang, vad in engines:
            key = name
            try:
                hyp = transcribe(port, wav, lang, vad)
            except Exception as exc:
                hyp = f"__ERROR__: {exc}"
            row[key] = hyp
            if not hyp.startswith("__ERROR__"):
                row[f"{key}_wer"] = round(wer(ref, hyp) * 100, 2)
                row[f"{key}_cer"] = round(cer(ref, hyp) * 100, 2)
                row[f"{key}_exact"] = norm(ref) == norm(hyp)
        rows.append(row)

    summary = {}
    for name, _port, lang, _vad in engines:
        wers = [r[f"{name}_wer"] for r in rows if f"{name}_wer" in r]
        cers = [r[f"{name}_cer"] for r in rows if f"{name}_cer" in r]
        ex = sum(1 for r in rows if r.get(f"{name}_exact"))
        summary[name] = {
            "language_hint": lang,
            "mean_wer_pct": round(sum(wers) / len(wers), 2) if wers else None,
            "mean_cer_pct": round(sum(cers) / len(cers), 2) if cers else None,
            "exact_matches": f"{ex}/{len(manifest)}",
        }

    payload = {"summary": summary, "items": rows}
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    print(f"Wrote {OUT}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())