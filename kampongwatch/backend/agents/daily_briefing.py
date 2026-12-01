"""
Daily Briefing — "What's going around the kampong today".

Generates a short, 3-item daily summary of the scams currently circulating in
Singapore, for villagers who want a passive read instead of a conversation. It
reuses the same grounding as the Sage tutor:

  - recent community-reported scams from the Aegis Pinecone index
  - latest official advisories via Tavily (gov.sg / ScamShield / SPF)

then asks OpenAI to distil them into 3 plain-English bullet cards.

Generation is EXPENSIVE (retrieval + LLM), so the result is cached once per day
in briefing_cache.json. The first request of the day generates it; the rest of
the day is served from cache. A cron job can call get_briefing(force=True) each
morning to pre-warm it (see /daily-briefing?refresh=1).

Env: OPENAI_API_KEY, plus the existing PINECONE_* / TAVILY_API_KEY.
"""

from __future__ import annotations

import json
import logging
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

from dotenv import load_dotenv

# Reuse Sage's retrieval helpers — single source of truth for grounding.
from sage_agent import (
    OPENAI_MODEL,
    _retrieve_advisories,
    _retrieve_community_scams,
)

load_dotenv()
log = logging.getLogger("briefing")

CACHE_PATH = Path(os.environ.get("BRIEFING_CACHE", "./briefing_cache.json"))

# Broad seed queries so we sweep a VARIETY of scam types, not just one cluster.
SEED_QUERIES = [
    "latest scam alert Singapore bank phishing SMS",
    "investment job loan delivery scam Singapore advisory",
    "government impersonation refund WhatsApp scam Singapore",
]

# Fallback shown if generation fails — never leave the Learn Hut empty.
FALLBACK = {
    "headline": "Stay alert in the kampong",
    "items": [
        {
            "icon": "🛡️",
            "title": "When in doubt, slow down",
            "tag": "TIP",
            "blurb": "Scammers rely on urgency. Real banks and agencies never rush "
                     "you to click a link or share an OTP. Pause and verify.",
        }
    ],
    "source_note": "Showing a general tip — live briefing unavailable right now.",
    "fallback": True,
}

BRIEFING_SYSTEM = """\
You are Sage, the village elder of KampongWatch. Write today's short scam briefing
for ordinary Singaporeans ("what's going around the kampong today").

From the CONTEXT (real community-reported scams + official advisories), pick the
3 MOST relevant / current / distinct scams. For each, write a punchy card.

Return STRICT JSON, no prose outside it, in exactly this shape:
{
  "headline": "<= 8 words, warm, e.g. '3 scams doing the rounds today'",
  "items": [
    {
      "icon": "<single emoji matching the scam>",
      "title": "<= 7 words, the scam in plain words",
      "tag": "<ONE of: PHISHING, JOB_SCAM, INVESTMENT_SCAM, LOVE_SCAM, IMPERSONATION_SCAM, LOTTERY_SCAM, LOAN_SCAM, DELIVERY_SCAM, MALWARE>",
      "blurb": "<1-2 sentences: how it works + the one thing to do. Plain English, no jargon.>"
    }
  ]
}

RULES
- Exactly 3 items unless the context truly only supports fewer.
- Ground every item in the context. NEVER invent a specific scam, brand, URL, or statistic.
- If context is thin, still give the 3 most useful current Singapore scam warnings, kept general.
"""


def _gather_context() -> Dict[str, List[Dict[str, Any]]]:
    """Sweep several seed queries and merge unique cases + advisories."""
    scams: Dict[str, Dict[str, Any]] = {}
    advisories: Dict[str, Dict[str, Any]] = {}

    for q in SEED_QUERIES:
        for c in _retrieve_community_scams(q, k=4):
            key = (c.get("summary") or "")[:60] or c.get("scam_type", "")
            scams.setdefault(key, c)
        for a in _retrieve_advisories(q, k=2):
            if a.get("url"):
                advisories.setdefault(a["url"], a)

    return {"scams": list(scams.values()), "advisories": list(advisories.values())}


def _format_context(ctx: Dict[str, List[Dict[str, Any]]]) -> str:
    parts: List[str] = []
    if ctx["scams"]:
        parts.append("COMMUNITY-REPORTED SCAMS (Aegis):")
        for i, c in enumerate(ctx["scams"], 1):
            parts.append(f"  [{i}] {c.get('scam_type')}: {c.get('summary','')} "
                         f"(red flags: {c.get('red_flags','')})")
    if ctx["advisories"]:
        parts.append("\nOFFICIAL ADVISORIES:")
        for i, a in enumerate(ctx["advisories"], 1):
            parts.append(f"  [{i}] {a.get('title','')} — {a.get('snippet','')[:200]}")
    return "\n".join(parts) or "(No specific cases retrieved.)"


def generate_briefing() -> Dict[str, Any]:
    """Generate today's briefing fresh (no cache). Falls back on any failure."""
    api_key = os.environ.get("OPENAI_API_KEY", "")
    if not api_key:
        log.warning("[Briefing] OPENAI_API_KEY not set — using fallback.")
        return {**FALLBACK, "date": _today()}

    try:
        ctx = _gather_context()
        from openai import OpenAI

        client = OpenAI(api_key=api_key)
        resp = client.chat.completions.create(
            model=OPENAI_MODEL,
            messages=[
                {"role": "system", "content": BRIEFING_SYSTEM},
                {"role": "user", "content": f"CONTEXT:\n{_format_context(ctx)}"},
            ],
            temperature=0.4,
            max_tokens=600,
            response_format={"type": "json_object"},
        )
        data = json.loads(resp.choices[0].message.content)
        items = data.get("items", [])[:3]
        if not items:
            return {**FALLBACK, "date": _today()}

        n_scams = len(ctx["scams"])
        n_adv = len(ctx["advisories"])
        return {
            "date": _today(),
            "headline": data.get("headline", "Today's scam briefing"),
            "items": items,
            "source_note": f"Based on {n_scams} community report(s) + {n_adv} official advisory(ies).",
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "fallback": False,
        }
    except Exception as e:  # pragma: no cover
        log.warning("[Briefing] generation failed: %s", e)
        return {**FALLBACK, "date": _today()}


def get_briefing(force: bool = False) -> Dict[str, Any]:
    """Return today's briefing, generating + caching it on the first call of the day."""
    if not force:
        cached = _read_cache()
        if cached and cached.get("date") == _today() and not cached.get("fallback"):
            return cached

    briefing = generate_briefing()
    _write_cache(briefing)
    return briefing


def _today() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def _read_cache() -> Dict[str, Any] | None:
    try:
        return json.loads(CACHE_PATH.read_text())
    except Exception:
        return None


def _write_cache(briefing: Dict[str, Any]) -> None:
    try:
        CACHE_PATH.write_text(json.dumps(briefing, indent=2))
    except Exception as e:  # pragma: no cover
        log.warning("[Briefing] could not write cache: %s", e)


if __name__ == "__main__":
    print(json.dumps(get_briefing(force=True), indent=2))
