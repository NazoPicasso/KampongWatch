"""Supabase pgvector cache helpers for Veritas claim lookups."""

from __future__ import annotations

import json
import logging
import math
import os
import re
from typing import Any, Dict, List, Optional

from embeddings import EMBEDDING_DIM, embed_one

log = logging.getLogger("kampongwatch.claims_cache")

SHOWABLE_VERDICTS = frozenset({"SUPPORTED", "CONTRADICTED", "PARTIALLY TRUE"})

# Rows in DB were embedded on claim_text; MiniLM cosine scores for near-duplicates
# land around 0.78–0.85, so 0.82 was missing valid hits.
_DEFAULT_THRESHOLD = 0.78
_SCAN_LIMIT = max(50, int(os.environ.get("CLAIMS_CACHE_SCAN_LIMIT", "500")))

_CORE_COLUMNS = (
    "claim_id,claim_text,verdict,truth_score,confidence,sources,"
    "vector_embedding,status,created_at"
)
_EXTENDED_COLUMNS = "interpreted_claim,reasoning,recommendation,flagged,page_url,input_type"


def is_showable_verdict(verdict: Optional[str]) -> bool:
    return (verdict or "").strip().upper() in SHOWABLE_VERDICTS


def _normalize_claim(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip().lower())


def sources_to_db(urls: Optional[List[str]]) -> Optional[str]:
    """Serialize source URL list for public.claims.sources (text column)."""
    if not urls:
        return None
    cleaned = [str(u) for u in urls if u]
    return json.dumps(cleaned) if cleaned else None


def _normalize_sources(raw: Any) -> List[str]:
    if not raw:
        return []
    if isinstance(raw, list):
        return [str(x) for x in raw if x]
    if isinstance(raw, str):
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, list):
                return [str(x) for x in parsed if x]
        except json.JSONDecodeError:
            pass
        return [raw]
    return [str(raw)]


def _parse_embedding(raw: Any) -> Optional[List[float]]:
    if raw is None:
        return None
    if isinstance(raw, list):
        try:
            vec = [float(x) for x in raw]
            return vec if len(vec) == EMBEDDING_DIM else None
        except (TypeError, ValueError):
            return None
    if isinstance(raw, str):
        text = raw.strip()
        if not text:
            return None
        try:
            if text.startswith("["):
                vec = [float(x) for x in json.loads(text)]
            else:
                vec = [float(x) for x in text.strip("[]").split(",") if x.strip()]
            return vec if len(vec) == EMBEDDING_DIM else None
        except (json.JSONDecodeError, TypeError, ValueError):
            return None
    return None


def _cosine_similarity(a: List[float], b: List[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(x * x for x in b))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return dot / (na * nb)


def _row_to_hit(row: Dict[str, Any], *, similarity: float, probe: str) -> Dict[str, Any]:
    verdict = (row.get("verdict") or "").strip().upper()
    claim_text = row.get("claim_text") or probe
    interpreted = row.get("interpreted_claim") or claim_text
    reasoning = (row.get("reasoning") or "").strip()
    if not reasoning:
        reasoning = (
            f"Matched a previously verified claim in the village cache "
            f"(similarity {similarity:.2f}, verdict {verdict})."
        )
    recommendation = (row.get("recommendation") or "").strip()
    if not recommendation:
        recommendation = (
            "Do not share — likely false."
            if verdict == "CONTRADICTED"
            else "Verify on gov.sg before forwarding."
        )

    return {
        "claim_id": row.get("claim_id"),
        "claim_text": claim_text,
        "interpreted_claim": interpreted,
        "verdict": verdict,
        "truth_score": int(row.get("truth_score") or 0),
        "confidence_index": float(row.get("confidence") or 0.0),
        "reasoning": reasoning,
        "recommendation": recommendation,
        "relevant_sources": _normalize_sources(row.get("sources")),
        "flagged": bool(row.get("flagged")),
        "page_url": row.get("page_url") or "",
        "similarity": float(similarity),
        "from_cache": True,
    }


def _select_claim_rows(db: Any, **filters: Any) -> List[Dict[str, Any]]:
    """Fetch claim rows, tolerating DBs that have not run claims_cache.sql yet."""
    for columns in (f"{_CORE_COLUMNS},{_EXTENDED_COLUMNS}", _CORE_COLUMNS):
        try:
            q = db.table("claims").select(columns)
            for name, value in filters.items():
                if name == "claim_text_eq":
                    q = q.eq("claim_text", value)
                elif name == "has_verdict":
                    q = q.not_.is_("verdict", "null")
                elif name == "has_embedding":
                    q = q.not_.is_("vector_embedding", "null")
                elif name == "order_created_desc":
                    q = q.order("created_at", desc=True)
                elif name == "limit":
                    q = q.limit(value)
            resp = q.execute()
            return resp.data or []
        except Exception as exc:
            if columns == _CORE_COLUMNS:
                log.warning("claims select failed: %s", exc)
                return []
            log.debug("extended claims columns missing — using core schema")
    return []


def _lookup_exact_text(probe: str, *, db: Any) -> Optional[Dict[str, Any]]:
    """Fast path — identical claim_text already in the table."""
    rows = _select_claim_rows(
        db,
        claim_text_eq=probe,
        has_verdict=True,
        limit=1,
    )
    if rows and is_showable_verdict(rows[0].get("verdict")):
        return _row_to_hit(rows[0], similarity=1.0, probe=probe)

    norm_probe = _normalize_claim(probe)
    if not norm_probe:
        return None

    for row in _select_claim_rows(
        db,
        has_verdict=True,
        has_embedding=True,
        order_created_desc=True,
        limit=_SCAN_LIMIT,
    ):
        if _normalize_claim(row.get("claim_text") or "") != norm_probe:
            continue
        if not is_showable_verdict(row.get("verdict")):
            continue
        return _row_to_hit(row, similarity=1.0, probe=probe)

    return None


def _lookup_via_rpc(
    vector: List[float],
    *,
    db: Any,
    threshold: float,
) -> Optional[Dict[str, Any]]:
    try:
        resp = db.rpc(
            "match_claims",
            {
                "query_embedding": vector,
                "match_threshold": threshold,
                "match_count": 1,
            },
        ).execute()
    except Exception as exc:
        log.info("match_claims RPC unavailable (%s) — using Python vector scan.", exc)
        return None

    rows = resp.data or []
    if not rows:
        return None

    row = rows[0]
    verdict = (row.get("verdict") or "").strip().upper()
    if not is_showable_verdict(verdict):
        return None

    similarity = float(row.get("similarity") or 0.0)
    return _row_to_hit(row, similarity=similarity, probe=row.get("claim_text") or "")


def _lookup_via_scan(
    vector: List[float],
    *,
    db: Any,
    threshold: float,
    probe: str,
) -> Optional[Dict[str, Any]]:
    """Fallback when match_claims() has not been deployed to Supabase yet."""
    rows = _select_claim_rows(
        db,
        has_embedding=True,
        has_verdict=True,
        order_created_desc=True,
        limit=_SCAN_LIMIT,
    )
    if not rows:
        return None

    best_row: Optional[Dict[str, Any]] = None
    best_sim = -1.0

    for row in rows:
        verdict = (row.get("verdict") or "").strip().upper()
        if not is_showable_verdict(verdict):
            continue
        stored = _parse_embedding(row.get("vector_embedding"))
        if not stored:
            continue
        sim = _cosine_similarity(vector, stored)
        if sim > best_sim:
            best_sim = sim
            best_row = row

    if best_row is None or best_sim < threshold:
        return None

    log.info(
        "claims cache hit via Python scan (sim=%.3f, threshold=%.2f)",
        best_sim,
        threshold,
    )
    return _row_to_hit(best_row, similarity=best_sim, probe=probe)


def lookup_cached_claim(claim_text: str, *, db: Any) -> Optional[Dict[str, Any]]:
    """
    Return the best matching cached claim row, or None if no hit above threshold.
    Only returns rows with a showable (non-UNVERIFIABLE) verdict.

    Lookup order:
      1. Exact claim_text match in claims table
      2. Supabase match_claims() RPC (when deployed)
      3. Python cosine scan over recent embedded claims (fallback)
    """
    text = (claim_text or "").strip()
    if not text:
        return None

    threshold = float(os.environ.get("CLAIMS_CACHE_THRESHOLD", str(_DEFAULT_THRESHOLD)))

    exact = _lookup_exact_text(text, db=db)
    if exact:
        log.info("claims cache hit via exact claim_text match")
        return exact

    vector = embed_one(text)

    hit = _lookup_via_rpc(vector, db=db, threshold=threshold)
    if hit:
        log.info("claims cache hit via match_claims RPC (sim=%.3f)", hit.get("similarity", 0))
        return hit

    return _lookup_via_scan(vector, db=db, threshold=threshold, probe=text)
