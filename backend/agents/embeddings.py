"""Shared all-MiniLM-L6-v2 embedder — single load, device-aware, batched encode."""

from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import TYPE_CHECKING, List, Optional

from agent_runtime import select_onnx_model_file

from dotenv import load_dotenv

load_dotenv()
from hf_env import apply_hf_token

apply_hf_token()

if TYPE_CHECKING:
    from sentence_transformers import SentenceTransformer

log = logging.getLogger("kampongwatch.embeddings")

EMBEDDING_MODEL = "all-MiniLM-L6-v2"
EMBEDDING_DIM = 384
_DEFAULT_LOCAL_MODEL_DIR = Path(__file__).resolve().parent / "all-MiniLM-L6-v2"
_WEIGHT_FILES = ("model.safetensors", "pytorch_model.bin")
_ENCODE_BATCH_SIZE = max(1, int(os.environ.get("EMBEDDING_BATCH_SIZE", "64")))

_embedder: Optional["SentenceTransformer"] = None
_model_source: Optional[str] = None
_cpu_threads_configured = False


def _has_weights(model_dir: Path) -> bool:
    return any((model_dir / name).is_file() for name in _WEIGHT_FILES)


def resolve_model_source() -> str:
    """Prefer a local clone; fall back to the HuggingFace hub id."""
    env_path = os.environ.get("EMBEDDING_MODEL_PATH", "").strip()
    candidates: list[Path] = []
    if env_path:
        candidates.append(Path(env_path).expanduser())
    candidates.append(_DEFAULT_LOCAL_MODEL_DIR)

    for candidate in candidates:
        if candidate.is_dir() and _has_weights(candidate):
            return str(candidate.resolve())

    return EMBEDDING_MODEL


def _pick_device() -> str:
    override = os.environ.get("EMBEDDING_DEVICE", "").strip().lower()
    if override:
        return override

    try:
        import torch
    except ImportError:
        return "cpu"

    if torch.cuda.is_available():
        return "cuda"
    if getattr(torch.backends, "mps", None) and torch.backends.mps.is_available():
        return "mps"
    return "cpu"


def _configure_cpu_threads() -> None:
    global _cpu_threads_configured
    if _cpu_threads_configured:
        return
    _cpu_threads_configured = True

    try:
        import torch

        threads = max(1, min(4, os.cpu_count() or 4))
        torch.set_num_threads(threads)
        if hasattr(torch, "set_num_interop_threads"):
            torch.set_num_interop_threads(max(1, threads // 2))
    except Exception:
        pass


def _load_sentence_transformer(model_source: str, device: str) -> "SentenceTransformer":
    from sentence_transformers import SentenceTransformer

    model_path = Path(model_source)
    backend = os.environ.get("EMBEDDING_BACKEND", "auto").strip().lower()

    if model_path.is_dir() and backend in ("auto", "onnx"):
        onnx_file = select_onnx_model_file(model_path)
        if onnx_file is not None:
            try:
                rel = onnx_file.relative_to(model_path).as_posix()
                log.info("[Embeddings] Using ONNX weights %s", rel)
                return SentenceTransformer(
                    str(model_path),
                    backend="onnx",
                    model_kwargs={"file_name": rel},
                )
            except Exception as exc:
                log.warning("[Embeddings] ONNX load failed (%s) — using PyTorch", exc)

    return SentenceTransformer(model_source, device=device)


def get_embedder() -> "SentenceTransformer":
    """Lazy singleton SentenceTransformer — reused across all agents."""
    global _embedder, _model_source
    if _embedder is not None:
        return _embedder

    device = _pick_device()
    if device == "cpu":
        _configure_cpu_threads()

    _model_source = resolve_model_source()
    if Path(_model_source).is_dir():
        log.info("[Embeddings] Loading local MiniLM from %s on %s", _model_source, device)
    else:
        log.info("[Embeddings] Loading %s from HuggingFace Hub on %s", _model_source, device)

    _embedder = _load_sentence_transformer(_model_source, device)

    # Pay load cost once so the first real request is not a cold start.
    embed_texts(["warmup"], normalize=True)
    return _embedder


def embed_texts(texts: List[str], *, normalize: bool = True) -> List[List[float]]:
    if not texts:
        return []

    import torch

    embedder = get_embedder()
    with torch.inference_mode():
        vectors = embedder.encode(
            texts,
            batch_size=_ENCODE_BATCH_SIZE,
            show_progress_bar=False,
            normalize_embeddings=normalize,
            convert_to_numpy=True,
        )
    return vectors.tolist()


def embed_one(text: str, *, normalize: bool = True) -> List[float]:
    return embed_texts([text], normalize=normalize)[0]
