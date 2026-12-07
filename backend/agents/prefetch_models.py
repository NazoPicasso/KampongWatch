#!/usr/bin/env python3
"""
Download / warm all heavy local models once (run from backend/agents with venv active):

    python prefetch_models.py
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

from hf_env import apply_hf_token

apply_hf_token()

AGENTS_DIR = Path(__file__).resolve().parent
MODELS_DIR = AGENTS_DIR / "models"
MINILM_DIR = AGENTS_DIR / "all-MiniLM-L6-v2"

PHANTOM_MODELS = {
    "phantom-deepfake": "prithivMLmods/deepfake-detector-model-v1",
    "phantom-ai-detector": "umm-maybe/AI-image-detector",
}


_SAFETENSORS_REVISIONS = {
    "umm-maybe/AI-image-detector": "2d342e5ebb6296e1a1d5ef574e5fb252c933c042",
}


def _ensure_safetensors(dest: Path, hub_id: str) -> None:
    """Pull model.safetensors — required on torch<2.6 (pytorch_model.bin blocked)."""
    st = dest / "model.safetensors"
    if st.is_file() and st.stat().st_size > 1_000_000:
        return
    from huggingface_hub import hf_hub_download

    revisions = ["main"]
    pinned = _SAFETENSORS_REVISIONS.get(hub_id)
    if pinned:
        revisions.append(pinned)

    for revision in revisions:
        try:
            print(f"  · Fetching model.safetensors for {hub_id}@{revision}")
            hf_hub_download(
                repo_id=hub_id,
                filename="model.safetensors",
                revision=revision,
                local_dir=str(dest),
            )
            if st.is_file() and st.stat().st_size > 1_000_000:
                return
        except Exception as exc:
            print(f"  · safetensors@{revision} failed: {exc}")


def _has_git_lfs() -> bool:
    try:
        subprocess.run(["git", "lfs", "version"], check=True, capture_output=True)
        return True
    except Exception:
        return False


def _clone_hf_repo(hub_id: str, dest: Path) -> None:
    if dest.is_dir() and (dest / "config.json").is_file():
        print(f"  · {dest.name} already present — pulling LFS weights")
        subprocess.run(["git", "lfs", "pull"], cwd=dest, check=False)
        return

    dest.parent.mkdir(parents=True, exist_ok=True)
    url = f"https://huggingface.co/{hub_id}"
    print(f"  · Cloning {hub_id} → {dest}")
    subprocess.run(["git", "clone", url, str(dest)], check=True)
    subprocess.run(["git", "lfs", "pull"], cwd=dest, check=False)


def _snapshot_download(hub_id: str, dest: Path) -> None:
    from huggingface_hub import snapshot_download

    print(f"  · snapshot_download {hub_id} → {dest}")
    snapshot_download(
        repo_id=hub_id,
        local_dir=str(dest),
        local_dir_use_symlinks=False,
    )


def download_model(hub_id: str, dest: Path) -> None:
    if _has_git_lfs():
        try:
            _clone_hf_repo(hub_id, dest)
            return
        except subprocess.CalledProcessError:
            print("  · git clone failed — falling back to huggingface_hub")

    _snapshot_download(hub_id, dest)


def main() -> int:
    os.environ.setdefault("HF_HOME", str(AGENTS_DIR / ".hf_cache"))

    print("=" * 60)
    print("KampongWatch model prefetch")
    print("=" * 60)

    if not MINILM_DIR.is_dir():
        print("\n[MiniLM] cloning sentence-transformers/all-MiniLM-L6-v2")
        download_model("sentence-transformers/all-MiniLM-L6-v2", MINILM_DIR)
    else:
        print("\n[MiniLM] local clone found at all-MiniLM-L6-v2")

    print("\n[Phantom] downloading vision classifiers")
    for folder, hub_id in PHANTOM_MODELS.items():
        dest = MODELS_DIR / folder
        download_model(hub_id, dest)
        _ensure_safetensors(dest, hub_id)

    if os.environ.get("AEGIS_OCR", "auto").strip().lower() == "docling":
        print("\n[DocLing] downloading + warming OCR pipeline (AEGIS_OCR=docling)")
        os.environ.pop("HF_HUB_OFFLINE", None)
        os.environ.pop("TRANSFORMERS_OFFLINE", None)
        os.environ["AEGIS_PREFETCH_DOCLING"] = "1"
        from aegis_agent import _prefetch_docling_assets, get_docling_converter

        _prefetch_docling_assets()
        get_docling_converter()
        print("  · DocLing converter ready")
    else:
        print("\n[OCR] using macOS Vision by default (set AEGIS_OCR=docling for DocLing)")

    print("\n[Runtime] prewarming graphs + embedder")
    from agent_runtime import prewarm_runtime

    prewarm_runtime()

    print("\n✓ Prefetch complete.")
    print(f"  HF_HOME={os.environ.get('HF_HOME')}")
    print(f"  models/={MODELS_DIR}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
