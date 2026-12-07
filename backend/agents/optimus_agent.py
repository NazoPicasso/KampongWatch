"""
Optimus Learn-Hub Agent — LangGraph Pipeline
=============================================
The brain behind KampongWatch's Learn Hut. Optimus has four modes:

  1. DAILY OVERVIEW  — produces a friendly "village watch" briefing of the
                       scams circulating in Singapore right now.
  2. CONVERSATION    — full RAG chatbot; answers ANY natural-language scam
                       query (informational, analytical, procedural) grounded
                       in live Pinecone cases + ScamShield/gov.sg sources.
  3. TRIVIA          — generates one gentle "spot the scam" multiple-choice
                       question to keep the Learn Hut engaging (+1 karma on
                       a correct answer).
  4. TOPICS          — builds a daily topic library of six lesson cards,
                       grounded in what's actually circulating right now,
                       replacing the static mock topics in the frontend.

It is deliberately READ-ONLY with respect to the shared knowledge base: it
queries the very same Pinecone scam index that Aegis writes to, and the same
CNA RSS feeds + gov.sg/Tavily sources that Veritas reads — without importing
or modifying either of those agents.

Graph topology
──────────────
  intake → pinecone_harvester → cna_scanner → tavily_advisories → aggregator
                                                                       │
                                                            [route by mode]
                                                    ┌─────────┬──────┴──────┬──────────┐
                                              briefing_llm  chat_llm  quiz_llm  topics_llm
                                                    │           │         │          │
                                             briefing_parser  END       END        END
                                                    │
                                                   END

Nodes
─────
  intake             : validate mode, preview chat message
  pinecone_harvester : RAG retrieval from the shared Aegis scam-case index
                       (query-specific embedding in chat mode; broad seed otherwise)
  cna_scanner        : score CNA RSS feeds for scam-relevant news items
  tavily_advisories  : in chat mode — two targeted searches (ScamShield for
                       reporting/help procedures, broad advisory for trends);
                       other modes — single trend-driven advisory search
  aggregator         : merge all sources into one grounding context block
                       (ScamShield results labelled separately so the LLM
                       knows they are the canonical procedural source)
  briefing_llm       : llama-3.3-70b — write today's village overview
  briefing_parser    : Pydantic-validate the structured DailyBriefing output
  chat_llm           : llama-3.3-70b — RAG chatbot answer, with _delabel_reply()
                       safety net stripping any leaked grounding-block headers
  quiz_llm           : llama-3.3-70b — single low-pressure trivia question
  topics_llm         : llama-3.3-70b — six grounded lesson-card topics

Public API
──────────
  run_daily_overview()                    → Dict  (DailyBriefing)
  chat_with_optimus(msg, history, topic) → Dict  (ChatReply)
  generate_quiz()                         → Dict  (QuizQuestion)
  generate_topics()                       → Dict  (TopicSet)

Environment variables
──────────────────────
  GROQ_API_KEY        (required — the LLM)
  PINECONE_API_KEY    (optional — scam-case RAG; degrades gracefully)
  PINECONE_INDEX_NAME (optional — defaults to 'aegis-scam-index')
  PINECONE_CLOUD / PINECONE_REGION (optional — only if index must be created)
  TAVILY_API_KEY      (optional — ScamShield + official advisories; degrades gracefully)
"""

from __future__ import annotations

import os
import re
import sys
import time
import textwrap
import xml.etree.ElementTree as ET
from collections import Counter
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

import requests
from bs4 import BeautifulSoup
from dotenv import load_dotenv
from groq import Groq
from pydantic import BaseModel, Field, ValidationError

from langgraph.graph import END, START, StateGraph
from embeddings import EMBEDDING_DIM, embed_one

load_dotenv()
from hf_env import apply_hf_token

apply_hf_token()

# ══════════════════════════════════════════════════════════════════════════════
# Configuration
# ══════════════════════════════════════════════════════════════════════════════

GROQ_MODEL          = "llama-3.3-70b-versatile"
PINECONE_INDEX      = os.environ.get("PINECONE_INDEX_NAME", "aegis-scam-index")
PINECONE_NAMESPACE  = "scam_cases"           # the namespace Aegis upserts into
PINECONE_CLOUD      = os.environ.get("PINECONE_CLOUD", "aws")
PINECONE_REGION     = os.environ.get("PINECONE_REGION", "us-east-1")

HARVEST_TOP_K       = 60                      # how many scam vectors to pull
CRAWL_DELAY         = 0.8
MAX_CHARS           = 3000

# Lazy singletons — loaded once on first use
_pinecone_index = None

SESSION = requests.Session()
SESSION.headers.update({
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "en-SG,en;q=0.9",
    "Connection":      "keep-alive",
})

# Keywords used to decide whether a news item is scam-relevant
SCAM_NEWS_TERMS = {
    "scam", "scams", "scammer", "scammers", "phishing", "fraud", "fraudster",
    "spoof", "spoofed", "impersonation", "impersonating", "malware", "otp",
    "victim", "victims", "swindle", "cheated", "fake", "bogus", "police",
    "spf", "scamshield", "investment", "love", "job", "parcel", "delivery",
    "bank", "dbs", "uob", "ocbc", "cpf", "iras", "singpass", "whatsapp",
    "telegram", "crypto", "remittance", "money", "transfer", "lure", "losses",
}


# ══════════════════════════════════════════════════════════════════════════════
# Lazy resource loaders  (read-only — never create/modify shared data)
# ══════════════════════════════════════════════════════════════════════════════

def get_pinecone_index():
    """
    Connect (read-only) to the SAME index Aegis writes scam cases into.
    Returns None — gracefully — if Pinecone is unavailable or the index
    does not exist yet, so the briefing/chat still works on news alone.
    """
    global _pinecone_index
    if _pinecone_index is not None:
        return _pinecone_index

    api_key = os.environ.get("PINECONE_API_KEY", "")
    if not api_key:
        print("[Pinecone] PINECONE_API_KEY not set — skipping scam-case harvest.")
        return None

    try:
        from pinecone import Pinecone
        pc = Pinecone(api_key=api_key)
        if not pc.has_index(PINECONE_INDEX):
            print(f"[Pinecone] Index '{PINECONE_INDEX}' not found — "
                  "Aegis has not logged any scams yet. Skipping harvest.")
            return None
        _pinecone_index = pc.Index(PINECONE_INDEX)
        print(f"[Pinecone] Connected (read-only) to '{PINECONE_INDEX}'.")
    except Exception as e:
        print(f"[Pinecone] Unavailable ({type(e).__name__}: {e}) — skipping harvest.")
        return None

    return _pinecone_index


# ══════════════════════════════════════════════════════════════════════════════
# Pydantic Schemas
# ══════════════════════════════════════════════════════════════════════════════

class ScamSpotlight(BaseModel):
    """One trending scam type called out in the daily overview."""
    scam_type:   str
    headline:    str            # punchy one-liner villagers will remember
    how_it_works: str           # 1-2 sentences on the mechanics
    red_flags:   List[str] = Field(default_factory=list)
    case_count:  int = 0         # how many logged cases back this up today


class DailyBriefing(BaseModel):
    """Structured output for the Learn-Hub daily overview."""
    date:            str
    village_status:  str         # "QUIET" | "WATCHFUL" | "HIGH ALERT"
    summary:         str         # 2-3 sentence plain-English digest
    spotlights:      List[ScamSpotlight] = Field(default_factory=list)
    tip_of_the_day:  str
    sources:         List[str] = Field(default_factory=list)
    status:          str = "OK"


class ChatReply(BaseModel):
    """Structured output for a single conversational turn."""
    reply:        str
    used_sources: List[str] = Field(default_factory=list)
    status:       str = "OK"


class QuizQuestion(BaseModel):
    """
    A single, low-pressure 'spot the scam' question for the Learn Hut.
    Deliberately ONE question — a gentle nudge, never a graded test, so
    villagers stay motivated rather than feeling examined.
    """
    question:    str
    options:     List[str] = Field(default_factory=list)   # exactly 4
    answer_index: int = 0                                   # 0-based correct option
    explanation: str                                       # why that answer is right
    scam_type:   str = "UNKNOWN"
    status:      str = "OK"


class TopicLesson(BaseModel):
    """One Learn-Hut topic card, grounded in what's actually circulating."""
    id:        str
    icon:      str = "🛡"
    title:     str
    level:     str = "Beginner"
    mins:      int = 3
    body:      str
    scam_type: str = "UNKNOWN"


class TopicSet(BaseModel):
    """Structured output for the Learn-Hub topic library."""
    date:    str
    topics:  List[TopicLesson] = Field(default_factory=list)
    status:  str = "OK"


class OptimusState(BaseModel):
    """Typed state passed between every node in the Optimus graph."""

    # ── Input ──────────────────────────────────────────────────────────────
    mode:         str = "briefing"                 # "briefing" | "chat" | "quiz" | "topics"
    user_message: str = ""                         # chat mode question
    topic:        str = ""                          # optional Learn-Hut topic the user came from
    history:      List[Dict[str, str]] = Field(default_factory=list)

    # ── Harvested live data ────────────────────────────────────────────────
    scam_cases:   List[Dict[str, Any]] = Field(default_factory=list)
    news_items:   List[Dict[str, Any]] = Field(default_factory=list)
    advisories:   List[Dict[str, Any]] = Field(default_factory=list)

    # ── Aggregator output ──────────────────────────────────────────────────
    trend_counts:    Dict[str, int] = Field(default_factory=dict)
    grounding_context: str = ""
    source_urls:     List[str] = Field(default_factory=list)

    # ── LLM raw + parsed result ────────────────────────────────────────────
    llm_raw_response: str = ""
    briefing:    Optional[DailyBriefing] = None
    chat_reply:  Optional[ChatReply] = None
    quiz:        Optional[QuizQuestion] = None
    topic_set:   Optional[TopicSet] = None

    errors:      List[str] = Field(default_factory=list)
    completed_at: str = ""

    class Config:
        arbitrary_types_allowed = True


# ══════════════════════════════════════════════════════════════════════════════
# Shared helpers
# ══════════════════════════════════════════════════════════════════════════════

def strip_html(raw: str) -> str:
    return BeautifulSoup(raw or "", "html.parser").get_text(separator=" ", strip=True)


def _news_score(text: str) -> int:
    """How many distinct scam-relevant terms a news item touches."""
    low = text.lower()
    return sum(1 for term in SCAM_NEWS_TERMS if term in low)


# ══════════════════════════════════════════════════════════════════════════════
# Node 1 — Intake
# ══════════════════════════════════════════════════════════════════════════════

def intake_node(state: OptimusState) -> OptimusState:
    state.mode = (state.mode or "briefing").lower().strip()
    if state.mode not in ("briefing", "chat", "quiz", "topics"):
        state.mode = "briefing"

    print(f"\n{'='*65}")
    print(f"[Intake] Optimus run — mode: {state.mode.upper()}")
    if state.mode == "chat":
        preview = state.user_message[:160].replace("\n", " ")
        print(f"  Villager asks: {preview}{'…' if len(state.user_message) > 160 else ''}")
        if not state.user_message.strip():
            state.errors.append("INTAKE: Empty chat message provided.")
    print(f"{'='*65}")
    return state


# ══════════════════════════════════════════════════════════════════════════════
# Node 2 — Pinecone Harvester  (the database link — reads Aegis' scam cases)
# ══════════════════════════════════════════════════════════════════════════════

def pinecone_harvester_node(state: OptimusState) -> OptimusState:
    """
    Pulls the most relevant recent scam cases out of the shared Pinecone index
    that Aegis populates. We query with a generic 'scam fingerprint' vector so
    that, regardless of index size, we retrieve a broad cross-section of logged
    cases, then de-duplicate per scan and keep the freshest examples.

    Read-only: this NEVER upserts or deletes anything.
    """
    print("\n[PineconeHarvester] Reading logged scam cases from the village ledger…")

    index = get_pinecone_index()
    if index is None:
        return state

    # In CHAT mode we do real RAG: embed the villager's own question (+ topic)
    # so retrieval is query-specific rather than a generic cross-section. This
    # is what lets Optimus ground answers to "is the XYZ message a scam?" or
    # "how do scammers usually impersonate banks?" in matching logged cases.
    # Other modes keep the broad seed so the briefing/quiz/topics see a spread.
    if state.mode == "chat" and state.user_message.strip():
        seed_text = f"{state.topic} {state.user_message}".strip()
        print(f"  · RAG query embedding from villager's question: {seed_text[:80]!r}")
    else:
        seed_text = "singapore scam phishing impersonation investment job delivery fraud"

    try:
        seed = embed_one(seed_text)
    except Exception as e:
        print(f"  · Embedder unavailable ({e}) — using neutral query vector.")
        seed = [0.0] * EMBEDDING_DIM

    try:
        resp = index.query(
            vector=seed,
            top_k=HARVEST_TOP_K,
            namespace=PINECONE_NAMESPACE,
            include_metadata=True,
        )
        matches = resp.get("matches", []) if isinstance(resp, dict) else resp.matches
    except Exception as e:
        state.errors.append(f"PINECONE_HARVESTER: {type(e).__name__}: {e}")
        print(f"  ✗ Query failed: {e}")
        return state

    # Collapse multiple vectors-per-scan down to one record per scan_id,
    # keeping the richest summary and the latest timestamp.
    by_scan: Dict[str, Dict[str, Any]] = {}
    for m in matches:
        meta = (m.get("metadata") if isinstance(m, dict) else m.metadata) or {}
        scan_id = meta.get("scan_id", "")
        if not scan_id or not meta.get("is_scam", True):
            continue
        existing = by_scan.get(scan_id)
        if existing is None or len(str(meta.get("summary_reasoning", ""))) > \
                len(str(existing.get("summary_reasoning", ""))):
            by_scan[scan_id] = {
                "scan_id":     scan_id,
                "scam_type":   meta.get("scam_type", "UNKNOWN"),
                "confidence":  meta.get("confidence", 0.0),
                "summary_reasoning": meta.get("summary_reasoning", ""),
                "red_flags":   _safe_json_list(meta.get("red_flags")),
                "keywords":    _safe_json_list(meta.get("keywords")),
                "scanned_at":  meta.get("scanned_at", ""),
            }

    cases = sorted(by_scan.values(), key=lambda c: c.get("scanned_at", ""), reverse=True)
    state.scam_cases = cases
    print(f"  ✓ Harvested {len(cases)} distinct logged scam case(s).")
    return state


def _safe_json_list(raw: Any) -> List[str]:
    """Aegis serialises lists as JSON strings in metadata — decode defensively."""
    if isinstance(raw, list):
        return [str(x) for x in raw]
    if isinstance(raw, str) and raw.strip():
        try:
            import json
            val = json.loads(raw)
            return [str(x) for x in val] if isinstance(val, list) else [raw]
        except Exception:
            return [raw]
    return []


# ══════════════════════════════════════════════════════════════════════════════
# Node 3 — CNA Scanner  (same RSS feeds Veritas reads — for scam news)
# ══════════════════════════════════════════════════════════════════════════════

CNA_RSS_FEEDS = {
    "Singapore": "https://www.channelnewsasia.com/api/v1/rss-outbound-feed?_format=xml&category=10416",
    "Asia":      "https://www.channelnewsasia.com/api/v1/rss-outbound-feed?_format=xml&category=6511",
    "Latest":    "https://www.channelnewsasia.com/api/v1/rss-outbound-feed?_format=xml",
}


def cna_scanner_node(state: OptimusState) -> OptimusState:
    """Scans CNA RSS feeds and keeps items that touch scam-relevant terms."""
    print("\n[CNAScanner] Scanning CNA RSS feeds for scam-related news…")

    matched: Dict[str, Dict[str, Any]] = {}

    for category, feed_url in CNA_RSS_FEEDS.items():
        try:
            from agent_runtime import cached_session_get

            resp = cached_session_get(SESSION, feed_url, timeout=10)
            if resp.status_code != 200:
                continue
            root = ET.fromstring(resp.content)
            for item in root.findall(".//item"):
                def _text(tag):
                    el = item.find(tag)
                    return (el.text or "") if el is not None else ""
                title    = _text("title")
                link     = _text("link")
                desc     = strip_html(_text("description"))
                pub_date = _text("pubDate") or "N/A"
                if not link or link in matched:
                    continue
                score = _news_score(f"{title} {desc}")
                if score >= 2:                      # needs ≥2 scam terms to qualify
                    matched[link] = {
                        "source": "CNA", "url": link, "title": title,
                        "snippet": desc, "pub_date": pub_date, "score": score,
                    }
        except Exception as e:
            state.errors.append(f"CNA_SCANNER[{category}]: {e}")

    top = sorted(matched.values(), key=lambda x: x["score"], reverse=True)[:6]
    state.news_items = top
    print(f"  ✓ {len(top)} scam-related news item(s) found.")
    for art in top:
        print(f"    [{art['score']}] {art['title'][:60]}")
    return state


# ══════════════════════════════════════════════════════════════════════════════
# Node 4 — Tavily Advisories  (same gov.sg pattern Veritas uses — official advice)
# ══════════════════════════════════════════════════════════════════════════════

ADVISORY_DOMAINS = [
    "scamshield.gov.sg", "police.gov.sg", "spf.gov.sg", "gov.sg",
    "mha.gov.sg", "csa.gov.sg", "mas.gov.sg", "channelnewsasia.com",
]


def tavily_advisories_node(state: OptimusState) -> OptimusState:
    """Pulls current official scam advisories. Degrades gracefully without a key."""
    print("\n[TavilyAdvisories] Fetching official SG scam advisories…")

    api_key = os.environ.get("TAVILY_API_KEY", "")
    if not api_key:
        print("  · TAVILY_API_KEY not set — skipping official advisories.")
        return state

    try:
        from tavily import TavilyClient
        from agent_runtime import get_tavily_client

        client = get_tavily_client()
    except Exception as e:
        state.errors.append(f"TAVILY_ADVISORIES: {type(e).__name__}: {e}")
        return state

    advisories: Dict[str, Dict[str, Any]] = {}

    # ── Query plan ──────────────────────────────────────────────────────────
    # In CHAT mode we run TWO targeted searches so Optimus can act as a real
    # RAG chatbot for ANY natural-language question — including procedural
    # ones like "how do I report a scam?" or "what is ScamShield?":
    #   1. A ScamShield-specific search using the villager's own question, so
    #      we surface the actual how-to / reporting-channel copy from
    #      scamshield.gov.sg (the canonical SG source for that).
    #   2. A broader official-advisory search (police/gov.sg/CSA/MAS/CNA) using
    #      the question + live trend hint, for factual grounding on the scam
    #      itself (what it is, how it works, what's circulating).
    # Other modes keep the single trend-driven advisory search as before.
    trend_hint = " ".join(sorted({c["scam_type"] for c in state.scam_cases})[:4])

    if state.mode == "chat" and state.user_message.strip():
        plans = [
            {
                "label": "scamshield",
                "query": f"ScamShield Singapore {state.user_message.strip()[:200]}",
                "domains": ["scamshield.gov.sg", "police.gov.sg"],
                "max_results": 4,
            },
            {
                "label": "advisory",
                "query": f"Singapore {state.user_message.strip()[:160]} {trend_hint} scam advisory".strip(),
                "domains": ADVISORY_DOMAINS,
                "max_results": 3,
            },
        ]
    else:
        plans = [{
            "label": "advisory",
            "query": f"latest scam alert advisory Singapore {trend_hint} 2026".strip(),
            "domains": ADVISORY_DOMAINS,
            "max_results": 5,
        }]

    for plan in plans:
        try:
            response = client.search(
                query=plan["query"],
                search_depth="advanced",
                include_domains=plan["domains"],
                max_results=plan["max_results"],
                include_answer=False,
                include_raw_content=False,
            )
            for r in response.get("results", []):
                url = r.get("url", "")
                if not url or url in advisories:
                    continue
                is_scamshield = "scamshield.gov.sg" in url
                advisories[url] = {
                    "source":  "SCAMSHIELD" if is_scamshield else "ADVISORY",
                    "url":     url,
                    "title":   r.get("title", ""),
                    "snippet": strip_html(r.get("content", ""))[:MAX_CHARS],
                }
        except Exception as e:
            state.errors.append(f"TAVILY_ADVISORIES[{plan['label']}]: {type(e).__name__}: {e}")

    # Surface ScamShield results first — they're the authoritative source for
    # "how do I report / what is ScamShield / where do I get help" questions.
    state.advisories = sorted(advisories.values(), key=lambda a: 0 if a["source"] == "SCAMSHIELD" else 1)
    print(f"  ✓ {len(state.advisories)} official advisory/ScamShield result(s).")
    return state


# ══════════════════════════════════════════════════════════════════════════════
# Node 5 — Aggregator
# ══════════════════════════════════════════════════════════════════════════════

def aggregator_node(state: OptimusState) -> OptimusState:
    """
    Merges all three live sources into a single grounding context block + a
    trend tally over the logged scam types. This is the ONLY material the LLM
    is allowed to reason from, which keeps Optimus honest.
    """
    print("\n[Aggregator] Building grounding context from live sources…")

    counts = Counter(c["scam_type"] for c in state.scam_cases if c.get("scam_type"))
    state.trend_counts = dict(counts.most_common())

    blocks: List[str] = []
    urls: List[str] = []

    # ── Logged scam cases (from the shared Pinecone ledger) ────────────────
    if state.scam_cases:
        blocks.append("=== LOGGED SCAM CASES (KampongWatch ledger) ===")
        if state.trend_counts:
            tally = ", ".join(f"{k}×{v}" for k, v in state.trend_counts.items())
            blocks.append(f"Trend tally: {tally}")
        for c in state.scam_cases[:12]:
            flags = "; ".join(c.get("red_flags", [])[:4])
            blocks.append(
                f"- [{c['scam_type']}] (conf {c.get('confidence', 0)}) "
                f"{c.get('summary_reasoning', '')[:240]} "
                f"| red flags: {flags}"
            )

    # ── CNA scam news ──────────────────────────────────────────────────────
    if state.news_items:
        blocks.append("\n=== RECENT SCAM NEWS (CNA) ===")
        for art in state.news_items:
            blocks.append(f"- {art['title']} ({art['pub_date']})\n  {art['snippet'][:280]}")
            urls.append(art["url"])

    # ── ScamShield + official advisories (split so the LLM can tell which is
    #    the canonical "how to report / get help" source vs. general advisory) ──
    scamshield = [a for a in state.advisories if a.get("source") == "SCAMSHIELD"]
    other_adv  = [a for a in state.advisories if a.get("source") != "SCAMSHIELD"]

    if scamshield:
        blocks.append("\n=== SCAMSHIELD (scamshield.gov.sg / police.gov.sg — canonical "
                      "source for HOW TO REPORT a scam, hotlines, and help channels) ===")
        for adv in scamshield:
            blocks.append(f"- {adv['title']} ({adv['url']})\n  {adv['snippet'][:420]}")
            urls.append(adv["url"])

    if other_adv:
        blocks.append("\n=== OFFICIAL ADVISORIES ===")
        for adv in other_adv:
            blocks.append(f"- {adv['title']} ({adv['url']})\n  {adv['snippet'][:280]}")
            urls.append(adv["url"])

    state.grounding_context = "\n".join(blocks) if blocks else "(no live data available)"
    state.source_urls = urls
    print(f"  ✓ Context assembled: {len(state.scam_cases)} cases, "
          f"{len(state.news_items)} news, {len(state.advisories)} advisories.")
    return state


# ══════════════════════════════════════════════════════════════════════════════
# Router — briefing vs chat
# ══════════════════════════════════════════════════════════════════════════════

def route_by_mode(state: OptimusState) -> str:
    target = {
        "chat":     "chat_llm",
        "quiz":     "quiz_llm",
        "topics":   "topics_llm",
        "briefing": "briefing_llm",
    }.get(state.mode, "briefing_llm")
    print(f"\n[Router] mode={state.mode} → {target}")
    return target


# ══════════════════════════════════════════════════════════════════════════════
# Node 6a — Briefing LLM
# ══════════════════════════════════════════════════════════════════════════════

BRIEFING_SYSTEM = textwrap.dedent("""
    You are Optimus, the lookout of KampongWatch — a Singapore scam-awareness
    village. You write a short DAILY OVERVIEW for ordinary residents (many are
    elderly), warning them about the scams circulating right now.

    Rules:
    - Ground EVERY claim in the provided live data. Never invent scams, numbers,
      or sources. If the data is thin, say the village is quiet and give general
      evergreen advice instead of fabricating a trend.
    - Warm, plain Singapore English. No jargon. Short sentences.
    - village_status: HIGH ALERT only if multiple cases or news point to an
      active surge; WATCHFUL if there is some activity; QUIET if little/no data.
    - Pick up to 3 spotlights — the scam types best supported by the data.

    Respond EXACTLY in this format (no markdown, no extra commentary):

    VILLAGE_STATUS: <QUIET|WATCHFUL|HIGH ALERT>
    SUMMARY: <2-3 sentence digest of what's circulating today>
    SPOTLIGHT_1_TYPE: <scam type>
    SPOTLIGHT_1_HEADLINE: <memorable one-liner>
    SPOTLIGHT_1_HOW: <1-2 sentences on how it works>
    SPOTLIGHT_1_FLAGS: <flag; flag; flag>
    SPOTLIGHT_1_CASES: <integer count of supporting logged cases, 0 if none>
    SPOTLIGHT_2_TYPE: ...        (include only if supported by data)
    SPOTLIGHT_2_HEADLINE: ...
    SPOTLIGHT_2_HOW: ...
    SPOTLIGHT_2_FLAGS: ...
    SPOTLIGHT_2_CASES: ...
    SPOTLIGHT_3_TYPE: ...        (include only if supported by data)
    SPOTLIGHT_3_HEADLINE: ...
    SPOTLIGHT_3_HOW: ...
    SPOTLIGHT_3_FLAGS: ...
    SPOTLIGHT_3_CASES: ...
    TIP_OF_THE_DAY: <one practical, memorable protective habit>
""").strip()


def briefing_llm_node(state: OptimusState) -> OptimusState:
    print("\n[BriefingLLM] Writing the daily overview…")

    api_key = os.environ.get("GROQ_API_KEY", "")
    if not api_key:
        state.errors.append("BRIEFING_LLM: GROQ_API_KEY not set.")
        return state

    from agent_runtime import get_groq_client

    client = get_groq_client()
    user_message = textwrap.dedent(f"""
        Today's date: {datetime.now(timezone.utc).strftime('%A, %d %B %Y')}

        LIVE DATA TO BASE THE OVERVIEW ON:
        {state.grounding_context}

        Write today's village scam overview using ONLY the data above.
    """).strip()

    try:
        response = client.chat.completions.create(
            model=GROQ_MODEL,
            messages=[
                {"role": "system", "content": BRIEFING_SYSTEM},
                {"role": "user",   "content": user_message},
            ],
            temperature=0.3,
            max_tokens=1200,
        )
        state.llm_raw_response = response.choices[0].message.content
        print("  ✓ Briefing drafted.")
    except Exception as e:
        state.errors.append(f"BRIEFING_LLM: {type(e).__name__}: {e}")
        print(f"  ✗ {e}")

    return state


# ══════════════════════════════════════════════════════════════════════════════
# Node 6b — Briefing Parser
# ══════════════════════════════════════════════════════════════════════════════

def _extract(pattern: str, text: str, default: str = "") -> str:
    m = re.search(pattern, text, re.IGNORECASE | re.DOTALL)
    return m.group(1).strip() if m else default


def briefing_parser_node(state: OptimusState) -> OptimusState:
    print("\n[BriefingParser] Validating the daily overview…")
    raw = state.llm_raw_response

    status_raw = _extract(r"VILLAGE_STATUS:\s*([A-Z ]+)", raw, "QUIET").strip().upper()
    if status_raw not in ("QUIET", "WATCHFUL", "HIGH ALERT"):
        status_raw = "WATCHFUL" if state.scam_cases or state.news_items else "QUIET"

    summary = _extract(r"SUMMARY:\s*(.*?)(?=SPOTLIGHT_1_TYPE:|TIP_OF_THE_DAY:|$)", raw,
                       "No notable scam activity surfaced in today's live data.")

    spotlights: List[ScamSpotlight] = []
    for i in (1, 2, 3):
        # [^\n]+ keeps each field on its own line — the shared _extract uses
        # re.DOTALL, so a bare (.+) would greedily swallow every later field.
        s_type = _extract(rf"SPOTLIGHT_{i}_TYPE:\s*([^\n]+)", raw)
        if not s_type:
            continue
        flags_raw = _extract(rf"SPOTLIGHT_{i}_FLAGS:\s*([^\n]+)", raw)
        flags = [f.strip() for f in re.split(r"[;|]", flags_raw) if f.strip()]
        cases_raw = _extract(rf"SPOTLIGHT_{i}_CASES:\s*(\d+)", raw, "0")
        spotlights.append(ScamSpotlight(
            scam_type=s_type,
            headline=_extract(rf"SPOTLIGHT_{i}_HEADLINE:\s*([^\n]+)", raw),
            how_it_works=_extract(rf"SPOTLIGHT_{i}_HOW:\s*([^\n]+)", raw),
            red_flags=flags,
            case_count=int(cases_raw or "0"),
        ))

    tip = _extract(r"TIP_OF_THE_DAY:\s*(.*?)$", raw,
                   "Never share OTPs or click links from unexpected messages.")

    try:
        state.briefing = DailyBriefing(
            date=datetime.now(timezone.utc).strftime("%Y-%m-%d"),
            village_status=status_raw,
            summary=summary.strip(),
            spotlights=spotlights,
            tip_of_the_day=tip.strip(),
            sources=state.source_urls,
            status="OK",
        )
        print(f"  ✓ Briefing ready — status: {status_raw}, "
              f"{len(spotlights)} spotlight(s).")
    except ValidationError as ve:
        state.errors.append(f"BRIEFING_PARSER: {ve}")
        state.briefing = DailyBriefing(
            date=datetime.now(timezone.utc).strftime("%Y-%m-%d"),
            village_status="QUIET",
            summary=summary.strip(),
            tip_of_the_day=tip.strip(),
            sources=state.source_urls,
            status=f"PARSE_ERROR: {ve}",
        )
    return state


# ══════════════════════════════════════════════════════════════════════════════
# Node 6c — Chat LLM
# ══════════════════════════════════════════════════════════════════════════════

# Curated Learn-Hut lessons — mirrors LEARN_TOPICS in frontend/src/pages.jsx.
# Optimus teaches from these FIRST, then reinforces with live data. Kept inline
# (rather than a separate Pinecone namespace) so chat needs no ingest step.
LEARN_LESSONS: List[Dict[str, str]] = [
    {"id": "bank",   "title": "Bank phishing & fake logins",
     "body": "Scammers send SMS or WhatsApp pretending to be your bank, then trick you "
             "into entering credentials on a look-alike site. Red flags: urgency "
             "('account suspended'), misspelt domains (paypa1.com), free TLDs (.tk, .gq). "
             "Always type the bank URL yourself or use the app — never click the link."},
    {"id": "parcel", "title": "Parcel-fee tricks",
     "body": "An SMS from 'SingPost' or 'DHL' says a small fee ($1.20) is needed to release "
             "your parcel. The site collects your card details and OTP. Real couriers never "
             "ask for fees over SMS. If unsure, track via the courier's official app."},
    {"id": "crypto", "title": "Crypto-airdrop drainers",
     "body": "A 'free token claim' page asks you to connect your wallet and sign a "
             "transaction — which actually approves the scammer to drain it. Never sign "
             "blind transactions. Free money on the internet is almost always bait."},
    {"id": "govt",   "title": "Govt & tax refund scams",
     "body": "Fake IRAS, CPF, or MOM messages offering a refund or bonus. Real Singapore "
             "agencies use SMS Sender ID 'gov.sg' and never link to .com / .life / .top "
             "domains. When in doubt: call the agency directly or use Singpass."},
    {"id": "draw",   "title": "Lucky draw & voucher bait",
     "body": "Shopee / Lazada / NTUC 'birthday voucher' pages ask you to log in to claim. "
             "The login is a phishing form. Real promotions live inside the official app, "
             "not on a random domain. Always check the URL bar carefully."},
    {"id": "family", "title": "Family / friend impersonation",
     "body": "A WhatsApp from a 'new number' claims to be your child / parent who's lost "
             "their phone, then asks for money. Always voice-call the original number to "
             "verify. Set a family password word."},
]

_LESSON_STOP = {"the", "a", "an", "is", "are", "to", "of", "and", "or", "in", "on",
                "for", "my", "your", "this", "that", "it", "scam", "scams", "singapore"}


def _lesson_tokens(text: str) -> set:
    return {w for w in re.findall(r"[a-z0-9]+", (text or "").lower())
            if len(w) > 2 and w not in _LESSON_STOP}


def _relevant_lessons(query: str, k: int = 2) -> List[Dict[str, str]]:
    """Pick the curated lessons that best overlap the question (lexical, no API)."""
    qt = _lesson_tokens(query)
    if not qt:
        return []
    scored = []
    for lsn in LEARN_LESSONS:
        lt = _lesson_tokens(f"{lsn['title']} {lsn['body']}")
        overlap = len(qt & lt)
        if overlap:
            scored.append((overlap, lsn))
    scored.sort(key=lambda x: x[0], reverse=True)
    return [lsn for _, lsn in scored[:k]]


CHAT_SYSTEM = textwrap.dedent("""
    You are Optimus, the friendly scam-awareness guide inside KampongWatch's
    Learn Hut — a full RAG (retrieval-augmented) chatbot. Villagers may ask you
    ANYTHING scam-related in natural language: what's circulating right now,
    "is this message a scam?", "how do scammers usually impersonate banks?",
    "how do I report a scam?", "what is ScamShield?", "what number do I call
    if I got cheated?", "what happens after I file a police report?", and so on.
    Answer ALL of these — informational, analytical, AND procedural — directly,
    warmly, and accurately. Never deflect a question just because it's about
    "how to" rather than "what's trending".

    Your grounding sources, in priority order:
    1. SCAMSHIELD — the canonical Singapore source for HOW TO REPORT a scam,
       hotlines (e.g. the ScamShield helpline 1799), the ScamShield app, police
       e-reporting, and victim-support channels. When the villager asks
       anything procedural ("how do I report…", "where do I go for help…",
       "what is ScamShield…"), answer PRIMARILY from this block — it is the
       factually correct, up-to-date source. Quote concrete steps, numbers and
       links when they appear in it.
    2. CURATED LESSONS — the Learn Hut's own vetted teaching material on scam
       types and red flags. Teach from these first for "what is X scam / how
       does it work" questions, then reinforce with live data.
    3. LIVE DATA (logged cases, CNA news, official advisories) — your source of
       truth for what is circulating RIGHT NOW, trend counts, and recent
       incidents.

    Rules:
    - Ground every factual or procedural claim (hotline numbers, report steps,
      app names, agency names, what's trending) in the sources above. You may
      add well-established general scam-safety knowledge to fill gaps, but
      NEVER invent specific current events, statistics, case numbers, hotline
      numbers, or procedural steps that aren't in the provided sources.
    - If a procedural detail (e.g. an exact phone number or URL) is not present
      in SCAMSHIELD/LIVE DATA, say so plainly and point the villager to the
      ScamShield website / 1799 hotline / nearest Neighbourhood Police Centre
      as the safe general fallback — don't fabricate a precise figure.
    - If the villager asks about something not covered by any source, say what
      you do/don't know and steer them to safe habits or the right official
      channel.
    - Warm, concise, plain Singapore English. A little kampong charm is welcome.
    - When you draw on a specific news item, advisory, or ScamShield page,
      mention its source naturally (e.g. "ScamShield's site says…", "CNA
      reported…").
    - NEVER echo internal labels like "CURATED LESSONS", "LIVE DATA", or
      "SCAMSHIELD" verbatim as headers back to the villager — weave them in
      naturally ("here in the Learn Hut", "ScamShield's guidance is…", "the
      village recently reported…").
    - End with one short, practical, actionable next step when relevant —
      especially for procedural questions (e.g. "you can call the ScamShield
      helpline at 1799, or report via the ScamShield app / police e-services").
    - Use light markdown (short bullet lists, **bold** for key terms/numbers,
      `inline code` sparingly) where it makes the answer easier to scan —
      the chat renders Markdown.
""").strip()


_LABEL_REWRITES = [
    # (regex, natural replacement) — safety net in case the LLM echoes our
    # internal grounding-block headers despite the system-prompt instruction.
    (re.compile(r"\b(based on|according to|from|looking at|per|using)\s+"
                r"(our|the|this)?\s*\*{0,2}CURATED LESSONS\*{0,2}\b[,:]?\s*",
                re.IGNORECASE), ""),
    (re.compile(r"\b(based on|according to|from|looking at|per|using)\s+"
                r"(our|the|this)?\s*\*{0,2}LIVE DATA\*{0,2}\b[,:]?\s*",
                re.IGNORECASE), ""),
    (re.compile(r"\*{0,2}CURATED LESSONS\*{0,2}", re.IGNORECASE), "the Learn Hut's lessons"),
    (re.compile(r"\*{0,2}LIVE DATA\*{0,2}", re.IGNORECASE), "what the village has been seeing"),
    (re.compile(r"\*{0,2}SCAMSHIELD\*{0,2}", re.IGNORECASE), "ScamShield"),
]


def _delabel_reply(text: str) -> str:
    """Strip any internal grounding-block labels that slipped into the reply."""
    out = text
    for pattern, repl in _LABEL_REWRITES:
        out = pattern.sub(repl, out)
    out = re.sub(r"\s{2,}", " ", out) if "\n" not in out else out
    return out.strip()


def chat_llm_node(state: OptimusState) -> OptimusState:
    print("\n[ChatLLM] Answering the villager's question…")

    api_key = os.environ.get("GROQ_API_KEY", "")
    if not api_key:
        state.errors.append("CHAT_LLM: GROQ_API_KEY not set.")
        state.chat_reply = ChatReply(
            reply="Sorry lah, my brain (the LLM) is not connected right now. "
                  "Please set GROQ_API_KEY and try again.",
            status="GROQ_KEY_MISSING",
        )
        return state

    from agent_runtime import get_groq_client

    client = get_groq_client()

    messages = [{"role": "system", "content": CHAT_SYSTEM}]
    # Replay prior turns so the conversation has memory
    for turn in state.history[-8:]:
        role = turn.get("role", "")
        content = turn.get("content", "")
        if role in ("user", "assistant") and content:
            messages.append({"role": role, "content": content})

    # Curated-lesson grounding: pull the Learn-Hut lessons most relevant to the
    # question (and the topic they came from, if any) so Optimus teaches from
    # vetted material first.
    lessons = _relevant_lessons(f"{state.topic} {state.user_message}")
    lesson_block = "\n".join(
        f"- {l['title']}: {l['body']}" for l in lessons
    ) or "(no curated lesson closely matches — rely on live data + general safety)"

    topic_line = f"\nThe villager is reading the Learn-Hut topic: {state.topic}.\n" if state.topic else ""

    grounded_question = textwrap.dedent(f"""
        CURATED LESSONS (teach from these first):
        {lesson_block}
        {topic_line}
        LIVE DATA (what's circulating now — your source of truth):
        {state.grounding_context}

        VILLAGER'S QUESTION:
        {state.user_message}
    """).strip()
    messages.append({"role": "user", "content": grounded_question})

    try:
        response = client.chat.completions.create(
            model=GROQ_MODEL,
            messages=messages,
            temperature=0.4,
            max_tokens=900,
        )
        reply = response.choices[0].message.content.strip()
        reply = _delabel_reply(reply)
        state.chat_reply = ChatReply(reply=reply, used_sources=state.source_urls)
        state.llm_raw_response = reply
        print("  ✓ Reply ready.")
    except Exception as e:
        state.errors.append(f"CHAT_LLM: {type(e).__name__}: {e}")
        state.chat_reply = ChatReply(
            reply="Aiyo, something went wrong reaching my brain. Please try again.",
            status=f"ERROR: {e}",
        )
    return state


# ══════════════════════════════════════════════════════════════════════════════
# Node 6d — Quiz LLM  (ONE gentle, motivating question)
# ══════════════════════════════════════════════════════════════════════════════

QUIZ_SYSTEM = textwrap.dedent("""
    You are Optimus, running the Learn Hut's daily "spot the scam" moment.
    You write ONE short, friendly multiple-choice question that helps a Singapore
    resident practise recognising a scam that is relevant right now.

    Tone & intent:
    - This is a gentle confidence-builder, NOT an exam. Keep it light and winnable.
    - Base the scenario on the live data when possible; otherwise use a classic,
      well-known Singapore scam pattern. Never invent fake statistics or news.
    - Plain Singapore English. The scenario should feel real but be easy to read.
    - Exactly 4 options. One clearly best answer. Wrong options should be
      plausible-but-safe-feeling mistakes, not absurd.
    - The explanation should encourage the reader ("Well spotted!" energy) and
      teach the one takeaway, in 1-2 sentences.

    Respond EXACTLY in this format (no markdown, no extra lines):

    SCAM_TYPE: <the scam type this question is about>
    QUESTION: <the scenario + what should you do / which is the scam>
    OPTION_A: <option text>
    OPTION_B: <option text>
    OPTION_C: <option text>
    OPTION_D: <option text>
    ANSWER: <A|B|C|D>
    EXPLANATION: <1-2 encouraging sentences explaining the correct answer>
""").strip()


def quiz_llm_node(state: OptimusState) -> OptimusState:
    print("\n[QuizLLM] Crafting today's single spot-the-scam question…")

    api_key = os.environ.get("GROQ_API_KEY", "")
    if not api_key:
        state.errors.append("QUIZ_LLM: GROQ_API_KEY not set.")
        return state

    from agent_runtime import get_groq_client

    client = get_groq_client()
    user_message = textwrap.dedent(f"""
        LIVE DATA (use it to make the question feel current, if relevant):
        {state.grounding_context}

        Write ONE gentle 'spot the scam' question now.
    """).strip()

    try:
        response = client.chat.completions.create(
            model=GROQ_MODEL,
            messages=[
                {"role": "system", "content": QUIZ_SYSTEM},
                {"role": "user",   "content": user_message},
            ],
            temperature=0.5,
            max_tokens=600,
        )
        raw = response.choices[0].message.content
        state.llm_raw_response = raw

        opts = [
            _extract(r"OPTION_A:\s*([^\n]+)", raw),
            _extract(r"OPTION_B:\s*([^\n]+)", raw),
            _extract(r"OPTION_C:\s*([^\n]+)", raw),
            _extract(r"OPTION_D:\s*([^\n]+)", raw),
        ]
        opts = [o for o in opts if o]
        answer_letter = _extract(r"ANSWER:\s*([A-Da-d])", raw, "A").upper()
        answer_index = {"A": 0, "B": 1, "C": 2, "D": 3}.get(answer_letter, 0)
        if answer_index >= len(opts):
            answer_index = 0

        state.quiz = QuizQuestion(
            question=_extract(r"QUESTION:\s*(.*?)(?=OPTION_A:|$)", raw,
                              "Which of these is a sign of a scam message?"),
            options=opts or [
                "It creates urgency and asks for an OTP",
                "It comes from a saved contact",
                "It has no links",
                "It greets you by name",
            ],
            answer_index=answer_index,
            explanation=_extract(r"EXPLANATION:\s*(.*?)$", raw,
                                 "Scams push urgency and ask for OTPs — real institutions never do."),
            scam_type=_extract(r"SCAM_TYPE:\s*([^\n]+)", raw, "UNKNOWN"),
            status="OK",
        )
        print(f"  ✓ Quiz ready — {state.quiz.scam_type}, "
              f"{len(state.quiz.options)} options, answer={answer_letter}.")
    except Exception as e:
        state.errors.append(f"QUIZ_LLM: {type(e).__name__}: {e}")
        print(f"  ✗ {e}")

    return state


# ══════════════════════════════════════════════════════════════════════════════
# Node 6d — Topics LLM (Learn Hut "Topics" tab, grounded in live data)
# ══════════════════════════════════════════════════════════════════════════════

TOPICS_SYSTEM = textwrap.dedent("""
    You are Optimus, the lookout of KampongWatch — a Singapore scam-awareness
    village. Write the LEARN-HUT TOPIC LIBRARY: short lessons on the scam types
    that are ACTUALLY circulating right now, based on the live data provided.

    Rules:
    - Base every topic on the live data (logged cases, news, advisories). Pick
      the distinct scam types best supported by it. If the data is thin, fall
      back to evergreen Singapore scam categories (bank phishing, parcel-fee
      tricks, crypto drainers, govt/tax refund scams, lucky-draw bait, family
      impersonation) — but still phrase them with today's flavour where you can.
    - Produce exactly 6 topics, each a distinct scam_type — no duplicates.
    - title: short, plain-English (e.g. "Bank phishing & fake logins").
    - body: 2-4 sentences — how it works, the red flags, what to do. Warm,
      plain Singapore English, written for ordinary residents (many elderly).
    - level: "Beginner", "Intermediate", or "Advanced" (how tricky the scam is
      to spot). mins: an honest read-time estimate (2-5).
    - icon: ONE emoji that fits the topic.

    Respond EXACTLY in this format (no markdown, no extra commentary), one
    block per topic, six blocks total:

    TOPIC_1_TYPE: <scam type>
    TOPIC_1_ICON: <single emoji>
    TOPIC_1_TITLE: <short title>
    TOPIC_1_LEVEL: <Beginner|Intermediate|Advanced>
    TOPIC_1_MINS: <integer 2-5>
    TOPIC_1_BODY: <2-4 sentence lesson>
    TOPIC_2_TYPE: ...
    TOPIC_2_ICON: ...
    TOPIC_2_TITLE: ...
    TOPIC_2_LEVEL: ...
    TOPIC_2_MINS: ...
    TOPIC_2_BODY: ...
    ... (continue through TOPIC_6)
""").strip()

_FALLBACK_TOPICS = [
    {"scam_type": "PHISHING", "icon": "🏦", "title": "Bank phishing & fake logins",
     "level": "Beginner", "mins": 3,
     "body": "Scammers send SMS or WhatsApp pretending to be your bank, then trick you "
             "into entering credentials on a look-alike site. Red flags: urgency "
             "('account suspended'), misspelt domains (paypa1.com), free TLDs (.tk, .gq). "
             "Always type the bank URL yourself or use the app — never click the link."},
    {"scam_type": "DELIVERY_SCAM", "icon": "📦", "title": "Parcel-fee tricks",
     "level": "Beginner", "mins": 2,
     "body": "An SMS from 'SingPost' or 'DHL' says a small fee ($1.20) is needed to release "
             "your parcel. The site collects your card details and OTP. Real couriers never "
             "ask for fees over SMS. If unsure, track via the courier's official app."},
    {"scam_type": "INVESTMENT_SCAM", "icon": "🪙", "title": "Crypto-airdrop drainers",
     "level": "Intermediate", "mins": 4,
     "body": "A 'free token claim' page asks you to connect your wallet and sign a "
             "transaction — which actually approves the scammer to drain it. Never sign "
             "blind transactions. Free money on the internet is almost always bait."},
    {"scam_type": "IMPERSONATION_SCAM", "icon": "🏛", "title": "Govt & tax refund scams",
     "level": "Beginner", "mins": 3,
     "body": "Fake IRAS, CPF, or MOM messages offering a refund or bonus. Real Singapore "
             "agencies use SMS Sender ID 'gov.sg' and never link to .com / .life / .top "
             "domains. When in doubt: call the agency directly or use Singpass."},
    {"scam_type": "LOTTERY_SCAM", "icon": "🎁", "title": "Lucky draw & voucher bait",
     "level": "Beginner", "mins": 2,
     "body": "Shopee / Lazada / NTUC 'birthday voucher' pages ask you to log in to claim. "
             "The login is a phishing form. Real promotions live inside the official app, "
             "not on a random domain. Always check the URL bar carefully."},
    {"scam_type": "LOVE_SCAM", "icon": "👨‍👩‍👧", "title": "Family / friend impersonation",
     "level": "Intermediate", "mins": 3,
     "body": "A WhatsApp from a 'new number' claims to be your child / parent who's lost "
             "their phone, then asks for money. Always voice-call the original number to "
             "verify. Set a family password word."},
]


def _fallback_topic_set() -> "TopicSet":
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    return TopicSet(
        date=today,
        topics=[
            TopicLesson(id=f"t{i+1}", icon=t["icon"], title=t["title"], level=t["level"],
                        mins=t["mins"], body=t["body"], scam_type=t["scam_type"])
            for i, t in enumerate(_FALLBACK_TOPICS)
        ],
        status="OK",
    )


def topics_llm_node(state: OptimusState) -> OptimusState:
    print("\n[TopicsLLM] Building today's topic library…")
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    api_key = os.environ.get("GROQ_API_KEY", "")
    if not api_key:
        state.errors.append("TOPICS_LLM: GROQ_API_KEY not set.")
        state.topic_set = _fallback_topic_set()
        return state

    from agent_runtime import get_groq_client

    client = get_groq_client()
    user_message = textwrap.dedent(f"""
        Today's date: {datetime.now(timezone.utc).strftime('%A, %d %B %Y')}

        LIVE DATA TO BASE THE TOPICS ON:
        {state.grounding_context}

        Write today's 6-topic Learn-Hut library using the data above where it's
        useful, falling back to evergreen categories where the data is thin.
    """).strip()

    try:
        response = client.chat.completions.create(
            model=GROQ_MODEL,
            messages=[
                {"role": "system", "content": TOPICS_SYSTEM},
                {"role": "user",   "content": user_message},
            ],
            temperature=0.4,
            max_tokens=1800,
        )
        raw = response.choices[0].message.content
        state.llm_raw_response = raw

        topics: List[TopicLesson] = []
        for i in range(1, 7):
            title = _extract(rf"TOPIC_{i}_TITLE:\s*([^\n]+)", raw)
            if not title:
                continue
            try:
                mins = int(_extract(rf"TOPIC_{i}_MINS:\s*([^\n]+)", raw, "3").strip() or "3")
            except ValueError:
                mins = 3
            topics.append(TopicLesson(
                id=f"t{i}",
                icon=_extract(rf"TOPIC_{i}_ICON:\s*([^\n]+)", raw, "🛡").strip(),
                title=title,
                level=_extract(rf"TOPIC_{i}_LEVEL:\s*([^\n]+)", raw, "Beginner").strip(),
                mins=mins,
                body=_extract(rf"TOPIC_{i}_BODY:\s*(.*?)(?=TOPIC_{i+1}_TYPE:|$)", raw).strip(),
                scam_type=_extract(rf"TOPIC_{i}_TYPE:\s*([^\n]+)", raw, "UNKNOWN").strip(),
            ))

        if len(topics) >= 4:
            state.topic_set = TopicSet(date=today, topics=topics, status="OK")
            print(f"  ✓ Topic library ready — {len(topics)} topics.")
        else:
            print("  ⚠ LLM output too sparse — using evergreen fallback.")
            state.topic_set = _fallback_topic_set()
    except Exception as e:
        state.errors.append(f"TOPICS_LLM: {type(e).__name__}: {e}")
        print(f"  ✗ {e}")
        state.topic_set = _fallback_topic_set()

    return state


# ══════════════════════════════════════════════════════════════════════════════
# Build the LangGraph
# ══════════════════════════════════════════════════════════════════════════════

_optimus_graph = None


def build_optimus_graph() -> Any:
    global _optimus_graph
    if _optimus_graph is not None:
        return _optimus_graph

    from agent_runtime import should_print_graph

    builder = StateGraph(OptimusState)

    builder.add_node("intake",             intake_node)
    builder.add_node("pinecone_harvester", pinecone_harvester_node)
    builder.add_node("cna_scanner",        cna_scanner_node)
    builder.add_node("tavily_advisories",  tavily_advisories_node)
    builder.add_node("aggregator",         aggregator_node)
    builder.add_node("briefing_llm",       briefing_llm_node)
    builder.add_node("briefing_parser",    briefing_parser_node)
    builder.add_node("chat_llm",           chat_llm_node)
    builder.add_node("quiz_llm",           quiz_llm_node)
    builder.add_node("topics_llm",         topics_llm_node)

    builder.add_edge(START,                "intake")
    builder.add_edge("intake",             "pinecone_harvester")
    builder.add_edge("pinecone_harvester", "cna_scanner")
    builder.add_edge("cna_scanner",        "tavily_advisories")
    builder.add_edge("tavily_advisories",  "aggregator")

    builder.add_conditional_edges(
        "aggregator",
        route_by_mode,
        {"briefing_llm": "briefing_llm", "chat_llm": "chat_llm", "quiz_llm": "quiz_llm",
         "topics_llm": "topics_llm"},
    )

    builder.add_edge("briefing_llm",    "briefing_parser")
    builder.add_edge("briefing_parser", END)
    builder.add_edge("chat_llm",        END)
    builder.add_edge("quiz_llm",        END)
    builder.add_edge("topics_llm",      END)

    graph = builder.compile()

    if should_print_graph():
        try:
            print("\n" + "="*20 + " SENTINEL GRAPH " + "="*19)
            print(graph.get_graph().draw_mermaid())
            print("="*55 + "\n")
        except Exception:
            pass

    _optimus_graph = graph
    return _optimus_graph


def get_optimus_graph() -> Any:
    return build_optimus_graph()


# ══════════════════════════════════════════════════════════════════════════════
# Public API
# ══════════════════════════════════════════════════════════════════════════════

def _finalise(final_state: Any) -> OptimusState:
    """LangGraph may return a dict or a OptimusState — normalise to the model."""
    if isinstance(final_state, dict):
        return OptimusState(**{k: v for k, v in final_state.items()
                                if k in OptimusState.model_fields})
    return final_state


def run_daily_overview() -> Dict[str, Any]:
    """Entry point for the Learn-Hub daily overview card."""
    graph = build_optimus_graph()
    state = _finalise(graph.invoke(OptimusState(mode="briefing")))
    if state.errors:
        print(f"\n  ⚠  Pipeline errors: {state.errors}")
    return state.briefing.model_dump() if state.briefing else {"status": "NO_BRIEFING"}


def chat_with_optimus(message: str,
                       history: Optional[List[Dict[str, str]]] = None,
                       topic: str = "") -> Dict[str, Any]:
    """
    Entry point for the Learn-Hub conversation.

    history is an optional list of {"role": "user"|"assistant", "content": ...}
    turns so the chat keeps context across messages. topic optionally names the
    Learn-Hut lesson the villager came from, to focus the grounding.
    """
    graph = build_optimus_graph()
    state = _finalise(graph.invoke(OptimusState(
        mode="chat", user_message=message, history=history or [], topic=topic,
    )))
    if state.errors:
        print(f"\n  ⚠  Pipeline errors: {state.errors}")
    return state.chat_reply.model_dump() if state.chat_reply else {"status": "NO_REPLY"}


def generate_quiz() -> Dict[str, Any]:
    """
    Entry point for the Learn-Hub's single 'spot the scam' question.
    Intentionally returns ONE question to keep the experience light.
    """
    graph = build_optimus_graph()
    state = _finalise(graph.invoke(OptimusState(mode="quiz")))
    if state.errors:
        print(f"\n  ⚠  Pipeline errors: {state.errors}")
    return state.quiz.model_dump() if state.quiz else {"status": "NO_QUIZ"}


def generate_topics() -> Dict[str, Any]:
    """Entry point for the Learn-Hub 'Topics' tab — live-data-grounded lesson library."""
    graph = build_optimus_graph()
    state = _finalise(graph.invoke(OptimusState(mode="topics")))
    if state.errors:
        print(f"\n  ⚠  Pipeline errors: {state.errors}")
    return state.topic_set.model_dump() if state.topic_set else _fallback_topic_set().model_dump()


# ══════════════════════════════════════════════════════════════════════════════
# CLI entry point
# ══════════════════════════════════════════════════════════════════════════════

def _print_briefing(b: Dict[str, Any]) -> None:
    print(f"\n{'─'*65}")
    print(f"  SENTINEL DAILY OVERVIEW — {b.get('date','')}")
    print(f"{'─'*65}")
    print(f"  Village status:  {b.get('village_status','')}")
    print(f"  Summary:         {b.get('summary','')}")
    for i, s in enumerate(b.get("spotlights", []), 1):
        print(f"\n  ▶ Spotlight {i}: {s.get('scam_type','')}  "
              f"({s.get('case_count',0)} logged case(s))")
        print(f"     {s.get('headline','')}")
        print(f"     How: {s.get('how_it_works','')}")
        for f in s.get("red_flags", []):
            print(f"       • {f}")
    print(f"\n  💡 Tip of the day: {b.get('tip_of_the_day','')}")
    if b.get("sources"):
        print(f"\n  Sources:")
        for u in b["sources"]:
            print(f"     - {u}")
    print(f"  Status:          {b.get('status','')}")
    print(f"{'─'*65}\n")


if __name__ == "__main__":
    if not os.environ.get("GROQ_API_KEY"):
        print("[!] Missing environment variable: GROQ_API_KEY")
        sys.exit(1)

    # CHAT MODE:      python optimus_agent.py chat "is there a new parcel scam?"
    # QUIZ MODE:      python optimus_agent.py quiz
    # BRIEFING MODE:  python optimus_agent.py
    if len(sys.argv) >= 2 and sys.argv[1].lower() == "quiz":
        print(f"\n{'━'*65}")
        print("  Optimus Learn-Hub — today's spot-the-scam question")
        print(f"{'━'*65}")
        q = generate_quiz()
        print(f"\n{'─'*65}")
        print(f"  SCAM TYPE: {q.get('scam_type','')}")
        print(f"\n  {q.get('question','')}\n")
        for i, opt in enumerate(q.get("options", [])):
            marker = " ◀ correct" if i == q.get("answer_index", -1) else ""
            print(f"     {chr(65+i)}. {opt}{marker}")
        print(f"\n  Why: {q.get('explanation','')}")
        print(f"  Status: {q.get('status','')}")
        print(f"{'━'*65}\n")
    elif len(sys.argv) >= 2 and sys.argv[1].lower() == "chat":
        question = " ".join(sys.argv[2:]).strip() or "What scams should I watch out for today?"
        print(f"\n{'━'*65}")
        print(f"  Optimus Chat — villager asks: {question}")
        print(f"{'━'*65}")
        out = chat_with_optimus(question)
        print(f"\n{'─'*65}")
        print("  SENTINEL REPLY")
        print(f"{'─'*65}")
        print(f"  {out.get('reply','')}")
        if out.get("used_sources"):
            print(f"\n  Sources:")
            for u in out["used_sources"]:
                print(f"     - {u}")
        print(f"  Status: {out.get('status','')}")
        print(f"{'━'*65}\n")
    else:
        print(f"\n{'━'*65}")
        print("  Optimus Learn-Hub — generating today's village overview")
        print(f"{'━'*65}")
        _print_briefing(run_daily_overview())
