#!/usr/bin/env python3
"""Download GlotLID v3 + convert NLLB-200 (600M / 1.3B / 3.3B) to CTranslate2."""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

NLLB_VARIANTS: dict[str, str] = {
    "600M": "facebook/nllb-200-distilled-600M",
    "1.3B": "facebook/nllb-200-1.3B",
    "3.3B": "facebook/nllb-200-3.3B",
}


def ensure_deps() -> None:
    need = []
    for mod in ("huggingface_hub", "ctranslate2", "transformers", "sentencepiece"):
        try:
            __import__(mod)
        except ImportError:
            need.append(mod)
    if need:
        pkgs = [
            "huggingface_hub>=0.24",
            "ctranslate2>=4.4",
            "transformers>=4.44",
            "sentencepiece",
            "protobuf",
            "torch",
        ]
        subprocess.check_call([sys.executable, "-m", "pip", "install", "--upgrade", *pkgs])


def _safe_copy(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_suffix(dst.suffix + ".partial")
    try:
        with open(src, "rb") as rf, open(tmp, "wb") as wf:
            shutil.copyfileobj(rf, wf, length=1024 * 1024)
        tmp.replace(dst)
    finally:
        if tmp.exists() and not dst.exists():
            try:
                tmp.unlink()
            except OSError:
                pass


def download_glotlid(dst_dir: Path) -> Path:
    from huggingface_hub import hf_hub_download

    dst_dir.mkdir(parents=True, exist_ok=True)
    out = dst_dir / "model_v3.bin"
    if out.is_file() and out.stat().st_size > 1_000_000:
        print(f"[GlotLID] exists: {out}")
        return out
    print("[GlotLID] downloading cis-lmu/glotlid model_v3.bin ...")
    cached = Path(
        hf_hub_download(
            repo_id="cis-lmu/glotlid",
            filename="model_v3.bin",
            local_dir=str(dst_dir),
            local_dir_use_symlinks=False,
        )
    )
    if cached.resolve() != out.resolve():
        _safe_copy(cached, out)
    if not out.is_file():
        cached2 = Path(hf_hub_download(repo_id="cis-lmu/glotlid", filename="model_v3.bin"))
        _safe_copy(cached2, out)
    print(f"[GlotLID] saved: {out} ({out.stat().st_size} bytes)")
    return out


def download_nllb(models_dir: Path, variant: str, quantization: str) -> Path:
    from huggingface_hub import snapshot_download

    repo_id = NLLB_VARIANTS[variant]
    # folder names: nllb-200-distilled-600M-ct2 | nllb-200-1.3B-ct2 | nllb-200-3.3B-ct2
    if variant == "600M":
        dst_dir = models_dir / "nllb-200-distilled-600M-ct2"
        tmp = models_dir / "_hf_nllb-200-distilled-600M"
    else:
        dst_dir = models_dir / f"nllb-200-{variant}-ct2"
        tmp = models_dir / f"_hf_nllb-200-{variant}"

    dst_dir.mkdir(parents=True, exist_ok=True)
    model_bin = dst_dir / "model.bin"
    tok = dst_dir / "tokenizer_config.json"
    if model_bin.is_file() and tok.is_file() and model_bin.stat().st_size > 100_000_000:
        print(f"[NLLB {variant}] exists: {dst_dir}")
        return dst_dir

    print(f"[NLLB {variant}] snapshot_download {repo_id} ...")
    snapshot_download(repo_id=repo_id, local_dir=str(tmp))

    # clear previous convert artifacts
    for p in list(dst_dir.iterdir()):
        if p.is_file():
            p.unlink()
        elif p.is_dir():
            shutil.rmtree(p)

    print(f"[NLLB {variant}] ct2 convert quantization={quantization} -> {dst_dir}")
    cmd = [
        sys.executable,
        "-m",
        "ctranslate2.converters.transformers",
        "--model",
        str(tmp),
        "--output_dir",
        str(dst_dir),
        "--quantization",
        quantization,
        "--force",
    ]
    try:
        subprocess.check_call(cmd)
    except (subprocess.CalledProcessError, FileNotFoundError):
        from ctranslate2.converters.transformers import TransformersConverter

        TransformersConverter(str(tmp)).convert(
            str(dst_dir), quantization=quantization, force=True
        )

    # Do NOT copy HF config.json (breaks CT2). Tokenizer only.
    for name in (
        "tokenizer_config.json",
        "tokenizer.json",
        "sentencepiece.bpe.model",
        "special_tokens_map.json",
        "generation_config.json",
    ):
        src = tmp / name
        if src.is_file():
            shutil.copy2(src, dst_dir / name)

    if not model_bin.is_file():
        raise RuntimeError(f"CT2 convert failed, missing {model_bin}")

    # marker for run scripts
    (dst_dir / "MODEL_ID.txt").write_text(repo_id + "\n", encoding="utf-8")
    print(f"[NLLB {variant}] ready: {dst_dir} ({model_bin.stat().st_size} bytes)")
    return dst_dir


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=str(Path(__file__).resolve().parents[1]))
    ap.add_argument("--quantization", default="float16", choices=("float16", "int8", "float32"))
    ap.add_argument(
        "--variants",
        default="600M,1.3B,3.3B",
        help="Comma list: 600M,1.3B,3.3B (default: all)",
    )
    ap.add_argument("--skip-glotlid", action="store_true")
    ap.add_argument("--skip-nllb", action="store_true")
    args = ap.parse_args()

    root = Path(args.root)
    models = root / "models"
    ensure_deps()

    if not args.skip_glotlid:
        download_glotlid(models / "GlotLID")

    if not args.skip_nllb:
        variants = [v.strip() for v in args.variants.split(",") if v.strip()]
        for v in variants:
            if v not in NLLB_VARIANTS:
                raise SystemExit(f"Unknown variant {v!r}. Use: {', '.join(NLLB_VARIANTS)}")
            # 3.3B float16 ~6.5GB — ок для 8GB с запасом; int8 если OOM
            q = args.quantization
            download_nllb(models, v, q)

    print("=== DONE ===")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
