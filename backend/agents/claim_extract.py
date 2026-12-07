"""
Summarize scraped page text into at most 5 fact-checkable claims for Veritas.
Uses Groq when available; falls back to lightweight heuristics offline.
"""

from __future__ import annotations

import os
import re
import textwrap
from typing import List

from scan_policy import is_low_value_claim

_SG_SIGNALS = re.compile(
    r"singapore|cpf|iras|govt|government|payout|grant|scam|bank|mrt|lta|"
    r"circle line|minister|parliament|hdb|medisave|bonus|refund|earthquake|"
    r"closed down|free money|eligible|announced|official|pofma|spf",
    re.I,
)

_NOISE = re.compile(
    r"cookie|subscribe|sign up|click here|privacy policy|terms of use|"
    r"all rights reserved|javascript|enable cookies|accept all|"
    r"follow us on|share this|read more:|skip to content|log in|sign in",
    re.I,
)

_BULLET = re.compile(r"^[\-\*•●▪]\s*|^\d{1,3}[\.\)]\s*")

_MIN_LEN = 18
_MAX_LEN = 480
_MAX_CLAIMS = 5
_ARTICLE_CHAR_LIMIT = 14_000

ARTICLE_EXTRACTOR_SYSTEM = textwrap.dedent("""
    You are a claim extraction engine for a Singapore fact-checking platform.

    Read the full article (headline + body) and produce a concise summary of
    the most important independently verifiable factual claims in the text.

    1. INPUT_TYPE   : Brief label (e.g. "news article", "blog post").

    2. CLAIM_COUNT  : Number of distinct factual claims (integer, 0–5).
                      Never return more than 5 claims.

    3. CLAIM_1 … CLAIM_N : Each claim as one self-contained declarative sentence.
                      Synthesize across the whole article — do not list every
                      minor detail. Merge overlapping facts. Prioritize claims
                      that are surprising, viral, or harmful if false.

    4. PRIMARY_CLAIM : The single most important claim (must match a CLAIM_N).

    Rules:
    - Maximum 5 claims, even for long articles.
    - Ignore opinion, ads, navigation, and questions — only factual assertions.
    - Keep each claim concise (one sentence).
    - If there are no verifiable claims, set CLAIM_COUNT: 0 and PRIMARY_CLAIM: NONE.

    Respond EXACTLY in this format (no markdown, no extra lines):

    INPUT_TYPE: <label>
    CLAIM_COUNT: <integer>
    CLAIM_1: <claim sentence>
    CLAIM_2: <claim sentence>
    CLAIM_3: <claim sentence>
    CLAIM_4: <claim sentence>
    CLAIM_5: <claim sentence>
    PRIMARY_CLAIM: <the most important claim, verbatim from above>
""").strip()


def _normalize(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "").strip())


def _cap(n: int, *, upper: int = _MAX_CLAIMS) -> int:
    return max(1, min(int(n), upper))


def _build_article_blob(text: str = "", title: str = "") -> str:
    parts: List[str] = []
    if title:
        parts.append(f"HEADLINE: {_normalize(title)}")
    body = (text or "").strip()
    if body:
        parts.append(f"ARTICLE:\n{body[:_ARTICLE_CHAR_LIMIT]}")
    return "\n\n".join(parts)


def _parse_llm_claims(raw: str, *, max_claims: int) -> dict:
    def _get(pattern: str) -> str:
        m = re.search(pattern, raw, re.IGNORECASE)
        return m.group(1).strip() if m else ""

    input_type = _get(r"INPUT_TYPE:\s*(.+)")
    claim_count = int(_get(r"CLAIM_COUNT:\s*(\d+)") or "0")
    primary = _get(r"PRIMARY_CLAIM:\s*(.+)")

    claims: List[str] = []
    for i in range(1, max_claims + 1):
        c = _get(rf"CLAIM_{i}:\s*(.+)")
        if c:
            claims.append(_normalize(c))

    if claim_count == 0 or primary.upper() == "NONE" or not claims:
        return {
            "claims": [],
            "to_check": [],
            "total_extracted": 0,
            "input_type": input_type or "unknown",
            "method": "llm",
        }

    # Deduplicate while preserving order
    unique: List[str] = []
    for c in claims:
        if c not in unique:
            unique.append(c)

    claims = [c for c in unique[:max_claims] if c.upper() != "NONE" and len(c) >= _MIN_LEN]
    return {
        "claims": claims,
        "to_check": claims,
        "total_extracted": len(claims),
        "input_type": input_type or "unknown",
        "primary_claim": primary,
        "method": "llm",
    }


def _llm_summarize_claims(
    text: str = "",
    title: str = "",
    *,
    max_claims: int = _MAX_CLAIMS,
) -> dict | None:
    api_key = os.environ.get("GROQ_API_KEY", "")
    if not api_key:
        return None

    blob = _build_article_blob(text, title)
    if len(blob) < _MIN_LEN:
        return None

    from agent_runtime import get_groq_client

    client = get_groq_client()
    response = client.chat.completions.create(
        model="llama-3.3-70b-versatile",
        messages=[
            {"role": "system", "content": ARTICLE_EXTRACTOR_SYSTEM},
            {"role": "user", "content": f"TEXT TO ANALYSE:\n\"\"\"\n{blob}\n\"\"\""},
        ],
        temperature=0.0,
        max_tokens=500,
    )
    raw = (response.choices[0].message.content or "").strip()
    return _parse_llm_claims(raw, max_claims=max_claims)


def _score(line: str) -> int:
    s = 0
    if _SG_SIGNALS.search(line):
        s += 4
    if re.search(r"\$|S\$|\d{3,}", line):
        s += 2
    if re.search(r"[.!?]$", line):
        s += 1
    if re.search(r"\b(will|must|all|every|never|always|only)\b", line, re.I):
        s += 1
    if re.search(r"official|announced|reports|warning|eligible|confirmed", line, re.I):
        s += 2
    if re.search(r"\b(is|are|was|were|has|have)\b", line, re.I):
        s += 1
    return s


def _is_duplicate(candidate: str, kept: List[str]) -> bool:
    c = candidate.lower()
    for k in kept:
        kl = k.lower()
        if c == kl:
            return True
        if len(c) > 40 and len(kl) > 40 and (c in kl or kl in c):
            return True
        cw = set(c.split())
        kw = set(kl.split())
        if len(cw) >= 6 and len(kw) >= 6:
            overlap = len(cw & kw) / min(len(cw), len(kw))
            if overlap > 0.82:
                return True
    return False


def _add_candidate(raw: str, bucket: List[str]) -> None:
    s = _normalize(_BULLET.sub("", raw))
    if len(s) < _MIN_LEN or len(s) > _MAX_LEN:
        return
    if _NOISE.search(s):
        return
    bucket.append(s)


def _split_sentences(block: str) -> List[str]:
    parts = re.split(r"(?<=[.!?])\s+|\n+", block)
    return [p.strip() for p in parts if p.strip()]


def _heuristic_extract(
    text: str = "",
    title: str = "",
    *,
    max_claims: int,
) -> dict:
    raw_candidates: List[str] = []

    if title:
        t = _normalize(title)
        if _MIN_LEN <= len(t) <= _MAX_LEN:
            raw_candidates.append(t)

    body = text or ""
    for line in body.split("\n"):
        line = line.strip()
        if not line:
            continue
        if _MIN_LEN <= len(line) <= _MAX_LEN:
            _add_candidate(line, raw_candidates)
        elif len(line) > _MAX_LEN:
            for sent in _split_sentences(line):
                _add_candidate(sent, raw_candidates)

    flat = _normalize(body)
    if flat:
        for sent in _split_sentences(flat):
            _add_candidate(sent, raw_candidates)

    unique: List[str] = []
    for c in raw_candidates:
        if not _is_duplicate(c, unique):
            unique.append(c)

    scored = sorted(((_score(c), c) for c in unique), key=lambda x: (-x[0], -len(x[1])))
    ranked = [c for _, c in scored]

    if not ranked and flat and len(flat) >= _MIN_LEN:
        ranked = [flat[:_MAX_LEN]]

    claims = [c for c in ranked[:max_claims] if c.upper() != "NONE" and len(c) >= _MIN_LEN]
    return {
        "claims": claims,
        "to_check": claims,
        "total_extracted": len(claims),
        "input_type": "heuristic",
        "method": "heuristic",
    }


def _filter_claims(claims: List[str], *, title: str = "") -> List[str]:
    kept: List[str] = []
    for claim in claims:
        if (claim or "").strip().upper() == "NONE":
            continue
        if len((claim or "").strip()) < _MIN_LEN:
            continue
        if is_low_value_claim(claim, title):
            continue
        if not _is_duplicate(claim, kept):
            kept.append(claim)
    return kept


def extract_claims(
    text: str = "",
    title: str = "",
    *,
    max_extract: int = _MAX_CLAIMS,
    max_check: int = _MAX_CLAIMS,
) -> dict:
    """
    Summarize page content into at most 5 claims, then return all for Veritas.

    Returns { claims, to_check, total_extracted, method, input_type? }.
    """
    max_extract = _cap(max_extract)
    max_check = _cap(max_check)
    max_check = min(max_check, max_extract)

    try:
        llm = _llm_summarize_claims(text, title, max_claims=max_extract)
        if llm and llm.get("claims"):
            claims = _filter_claims(llm["claims"], title=title)[:max_extract]
            if not claims:
                return {
                    "claims": [],
                    "to_check": [],
                    "total_extracted": 0,
                    "input_type": llm.get("input_type") or "unknown",
                    "method": llm.get("method", "llm"),
                }
            llm["claims"] = claims
            llm["to_check"] = claims[:max_check]
            llm["total_extracted"] = len(claims)
            return llm
    except Exception:
        pass

    heuristic = _heuristic_extract(text, title, max_claims=max_extract)
    claims = _filter_claims(heuristic.get("claims") or [], title=title)[:max_extract]
    heuristic["claims"] = claims
    heuristic["to_check"] = claims[:max_check]
    heuristic["total_extracted"] = len(claims)
    return heuristic
