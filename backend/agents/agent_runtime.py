"""Shared runtime helpers — singleton clients, HTTP cache, device pick, prewarm."""

from __future__ import annotations

import logging
import os
import platform
import time
from pathlib import Path
from typing import Any, Callable, Dict, Optional

import requests

log = logging.getLogger("kampongwatch.runtime")

_AGENTS_DIR = Path(__file__).resolve().parent
_MODELS_DIR = _AGENTS_DIR / "models"

_groq_client: Any = None
_tavily_client: Any = None
_openai_client: Any = None
_tavily_quota_exhausted: bool = False
_tavily_quota_reason: str = ""

_http_cache: Dict[str, tuple[float, int, bytes]] = {}
_HTTP_CACHE_TTL = max(0, int(os.environ.get("HTTP_CACHE_TTL_SEC", "900")))


def agents_dir() -> Path:
    return _AGENTS_DIR


def models_dir() -> Path:
    return _MODELS_DIR


def resolve_local_model(
    env_keys: tuple[str, ...],
    hub_id: str,
    local_name: str,
) -> str:
    """Prefer explicit env path, then a local models/ clone, else hub id."""
    for key in env_keys:
        value = os.environ.get(key, "").strip()
        if value:
            return value

    local_dir = _MODELS_DIR / local_name
    if local_dir.is_dir() and (local_dir / "config.json").is_file():
        return str(local_dir.resolve())

    return hub_id


def pick_torch_device() -> str:
    override = os.environ.get("TORCH_DEVICE", "").strip().lower()
    if override:
        return override

    device_override = os.environ.get("EMBEDDING_DEVICE", "").strip().lower()
    if device_override:
        return device_override

    try:
        import torch
    except ImportError:
        return "cpu"

    if torch.cuda.is_available():
        return "cuda"
    if getattr(torch.backends, "mps", None) and torch.backends.mps.is_available():
        return "mps"
    return "cpu"


def get_groq_client() -> Any:
    global _groq_client
    if _groq_client is not None:
        return _groq_client

    from groq import Groq

    api_key = os.environ.get("GROQ_API_KEY", "")
    if not api_key:
        raise ValueError("GROQ_API_KEY is not set.")
    _groq_client = Groq(api_key=api_key)
    return _groq_client


def is_tavily_quota_error(exc: BaseException) -> bool:
    msg = str(exc).lower()
    return any(
        phrase in msg
        for phrase in (
            "usage limit",
            "exceeds your plan",
            "rate limit",
            "quota exceeded",
            "insufficient credits",
        )
    )


def tavily_quota_exhausted() -> bool:
    return _tavily_quota_exhausted


def mark_tavily_quota_exhausted(reason: str) -> None:
    global _tavily_quota_exhausted, _tavily_quota_reason
    if not _tavily_quota_exhausted:
        _tavily_quota_exhausted = True
        _tavily_quota_reason = reason
        log.warning("Tavily quota/limit hit — further Tavily calls skipped this session: %s", reason)


def tavily_enabled() -> bool:
    if os.environ.get("TAVILY_ENABLED", "1").strip().lower() in ("0", "false", "no"):
        return False
    if _tavily_quota_exhausted:
        return False
    return bool(os.environ.get("TAVILY_API_KEY", "").strip())


def get_tavily_client() -> Any:
    global _tavily_client
    if not tavily_enabled():
        raise RuntimeError(
            _tavily_quota_reason or "Tavily is disabled (set TAVILY_ENABLED=1 and a valid API key)."
        )
    if _tavily_client is not None:
        return _tavily_client

    from tavily import TavilyClient

    api_key = os.environ.get("TAVILY_API_KEY", "")
    if not api_key:
        raise ValueError("TAVILY_API_KEY is not set.")
    _tavily_client = TavilyClient(api_key=api_key)
    return _tavily_client


def tavily_search(client: Any, **kwargs: Any) -> Dict[str, Any]:
    """Run Tavily search; trip circuit breaker on plan/quota errors."""
    try:
        return client.search(**kwargs)
    except Exception as exc:
        if is_tavily_quota_error(exc):
            mark_tavily_quota_exhausted(str(exc))
        raise


def get_openai_client() -> Any:
    global _openai_client
    if _openai_client is not None:
        return _openai_client

    from openai import OpenAI

    api_key = os.environ.get("OPENAI_API_KEY", "")
    if not api_key:
        raise ValueError("OPENAI_API_KEY is not set.")
    _openai_client = OpenAI(api_key=api_key)
    return _openai_client


def cached_session_get(
    session: requests.Session,
    url: str,
    *,
    timeout: float = 10,
) -> requests.Response:
    """GET with optional in-memory TTL cache (RSS feeds, static endpoints)."""
    if _HTTP_CACHE_TTL <= 0:
        return session.get(url, timeout=timeout)

    now = time.time()
    cached = _http_cache.get(url)
    if cached and now - cached[0] < _HTTP_CACHE_TTL:
        _, status_code, content = cached
        response = requests.Response()
        response.status_code = status_code
        response._content = content
        response.url = url
        return response

    response = session.get(url, timeout=timeout)
    if response.status_code == 200:
        _http_cache[url] = (now, response.status_code, response.content)
    return response


def should_print_graph() -> bool:
    return os.environ.get("KW_DEBUG_GRAPH", "").strip().lower() in ("1", "true", "yes")


def _safe_prewarm(label: str, fn: Callable[[], None]) -> None:
    try:
        fn()
        log.info("[Prewarm] %s ready", label)
    except Exception as exc:
        log.warning("[Prewarm] %s skipped: %s", label, exc)


def prewarm_runtime() -> None:
    """Load heavy local assets once at process start (same logic, less cold latency)."""
    # DocLing is heavy (~GB of models); only prewarm when explicitly requested.
    if os.environ.get("AEGIS_OCR", "auto").strip().lower() == "docling":
        try:
            from aegis_agent import get_docling_converter

            _safe_prewarm("DocLing converter", get_docling_converter)
        except Exception as exc:
            log.warning("[Prewarm] DocLing skipped: %s", exc)

    from embeddings import get_embedder

    _safe_prewarm("MiniLM embedder", get_embedder)

    try:
        from aegis_agent import get_aegis_graph

        _safe_prewarm("Aegis graph", lambda: get_aegis_graph())
    except Exception as exc:
        log.warning("[Prewarm] Aegis graph skipped: %s", exc)

    try:
        from veritas_agent import get_veritas_graph

        _safe_prewarm("Veritas graph", lambda: get_veritas_graph())
    except Exception as exc:
        log.warning("[Prewarm] Veritas graph skipped: %s", exc)

    try:
        from optimus_agent import get_optimus_graph

        _safe_prewarm("Optimus graph", lambda: get_optimus_graph())
    except Exception as exc:
        log.warning("[Prewarm] Optimus graph skipped: %s", exc)

    if os.environ.get("PREWARM_PHANTOM", "1").strip().lower() not in ("0", "false", "no"):
        try:
            from phantom_agent import prewarm_phantom_models

            _safe_prewarm("Phantom models", prewarm_phantom_models)
        except Exception as exc:
            log.warning("[Prewarm] Phantom skipped: %s", exc)


def select_onnx_model_file(model_dir: Path) -> Optional[Path]:
    onnx_dir = model_dir / "onnx"
    if not onnx_dir.is_dir():
        return None

    machine = platform.machine().lower()
    candidates = []
    if machine in ("arm64", "aarch64"):
        candidates.extend([
            "model_qint8_arm64.onnx",
            "model.onnx",
        ])
    else:
        candidates.extend([
            "model_quint8_avx2.onnx",
            "model_qint8_avx512_vnni.onnx",
            "model_qint8_avx512.onnx",
            "model.onnx",
        ])

    for name in candidates:
        path = onnx_dir / name
        if path.is_file():
            return path
    return None
