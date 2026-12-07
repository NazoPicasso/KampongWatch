"""Apply HuggingFace Hub credentials and local cache paths."""

from __future__ import annotations

import os
from pathlib import Path

_AGENTS_DIR = Path(__file__).resolve().parent


def apply_hf_token() -> None:
    cache_dir = os.environ.get("HF_HOME", "").strip()
    if not cache_dir:
        cache_dir = str(_AGENTS_DIR / ".hf_cache")
        os.environ["HF_HOME"] = cache_dir
        os.environ.setdefault("HUGGINGFACE_HUB_CACHE", cache_dir)

    token = (
        os.environ.get("HF_TOKEN")
        or os.environ.get("HUGGING_FACE_HUB_TOKEN")
        or ""
    ).strip()
    if not token:
        return
    os.environ["HF_TOKEN"] = token
    os.environ["HUGGING_FACE_HUB_TOKEN"] = token
