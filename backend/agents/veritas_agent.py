"""
Veritas Fact Checking Agent
==============================================================
Graph topology
──────────────
  claims_cache_lookup → [hit: END | miss: claim_extractor]
  claim_extractor → main_agent → claim_interpreter → cna_worker → tavily_worker
        → internet_search_worker → collator → [weak?] broad_search_worker → llm_node
        → output_parser → vector_storage → END
Nodes
─────
  claim_extractor     : receives raw unstructured text (social media posts,
                        news snippets, WhatsApp forwards, etc.) and uses the
                        LLM to identify and frame discrete, checkable claims
  main_agent          : receives a claim, initialises state
  claim_interpreter   : LLM disambiguates colloquial/ambiguous claims into
                        precise fact statements + structured search queries
  cna_worker          : fetches & scores CNA RSS articles
  tavily_worker           : queries gov.sg domains via Tavily
  internet_search_worker  : generic keyword web search (DDG + Tavily), always runs
  collator                : merges all workers + relevance gate
  broad_search_worker     : extra pass when sources are weak or missing
  llm_node            : prompts llama-3.3-70b, returns structured text
  output_parser       : validates LLM response with Pydantic schema
  claims_cache_lookup : pgvector search in Supabase claims — skip CNA/Tavily/LLM on hit
  vector_storage      : embeds interpreted claim (all-MiniLM-L6-v2, 384-dim)
                        and writes to Supabase pgvector:
                          claims — every fact-check, always (flagged or not)
                          scams  — only when CONTRADICTED or truth_score < 40
"""

from __future__ import annotations

import os
import re
import time
import textwrap
import uuid
import xml.etree.ElementTree as ET
from typing import Any, Dict, List, Optional

import requests
from bs4 import BeautifulSoup
from dotenv import load_dotenv
from groq import Groq
from claims_cache import is_showable_verdict, lookup_cached_claim, sources_to_db
from embeddings import embed_one
from pydantic import BaseModel, Field, ValidationError
from supabase import Client, create_client
from tavily import TavilyClient

from langgraph.graph import END, START, StateGraph

load_dotenv()
from hf_env import apply_hf_token

apply_hf_token()

# ══════════════════════════════════════════════════════════════════════════════
# Shared State Schema
# ══════════════════════════════════════════════════════════════════════════════

class FactCheckState(BaseModel):
    """Typed state object passed between every node in the graph."""

    # ── Input ──────────────────────────────────────────────────────────────
    # Raw unstructured text submitted by the user (may contain multiple claims,
    # informal language, HTML, quoted messages, etc.)
    raw_input: str = ""
    # The single focused claim selected/framed by the claim extractor
    claim: str = ""
    # Page context for claims storage (optional — page scans / extension)
    page_url: str = ""
    webpage_id: str = ""
    # Whether the source page was flagged suspicious/scam when checked
    flagged: bool = False

    # ── Claim extractor output ─────────────────────────────────────────────
    # All discrete claims identified in raw_input (one per entry)
    extracted_claims: List[str] = Field(default_factory=list)
    # Short description of what kind of content was submitted
    input_type: str = ""

    # ── Claim interpreter output ───────────────────────────────────────────
    # The original claim as submitted (preserved verbatim for the final output)
    original_claim: str = ""
    # Precise restatement used for searching + LLM evaluation
    interpreted_claim: str = ""
    # Structured search queries produced by the interpreter (one per line)
    search_queries: List[str] = Field(default_factory=list)
    # Plain-English note about what the claim actually means
    interpretation_note: str = ""

    # ── Worker outputs ─────────────────────────────────────────────────────
    cna_articles:        List[Dict[str, Any]] = Field(default_factory=list)
    tavily_articles:     List[Dict[str, Any]] = Field(default_factory=list)
    internet_articles:   List[Dict[str, Any]] = Field(default_factory=list)

    # ── Collator output ────────────────────────────────────────────────────
    collated_sources: List[Dict[str, Any]] = Field(default_factory=list)

    # ── Fallback broad-search results ─────────────────────────────────────
    broad_search_articles: List[Dict[str, Any]] = Field(default_factory=list)

    # ── Routing flags ──────────────────────────────────────────────────────
    no_sources_found: bool = False
    weak_sources: bool = False

    # ── LLM raw response ───────────────────────────────────────────────────
    llm_raw_response: str = ""

    # ── Final validated output ─────────────────────────────────────────────
    result: Optional["FactCheckResult"] = None

    # ── Cache ──────────────────────────────────────────────────────────────
    cache_hit: bool = False

    # ── Error / status flags ───────────────────────────────────────────────
    errors: List[str] = Field(default_factory=list)

    class Config:
        arbitrary_types_allowed = True


# ══════════════════════════════════════════════════════════════════════════════
# Pydantic output schema
# ══════════════════════════════════════════════════════════════════════════════

class FactCheckResult(BaseModel):
    claim:               str
    extracted_claims:    List[str] = Field(default_factory=list)
    input_type:          str = ""
    interpreted_claim:   str  = ""
    interpretation_note: str = ""
    verdict:             str  = Field(..., pattern=r"^(SUPPORTED|CONTRADICTED|PARTIALLY TRUE|UNVERIFIABLE)$")
    truth_score:         int  = Field(..., ge=0, le=100)
    confidence_index:    float = Field(..., ge=0.0, le=1.0)
    reasoning:           str
    relevant_sources:    List[str] = Field(default_factory=list)
    recommendation:      str
    status:              str  = "OK"
    from_cache:          bool = False


# ══════════════════════════════════════════════════════════════════════════════
# Shared helpers
# ══════════════════════════════════════════════════════════════════════════════

CRAWL_DELAY = 0.8
MAX_CHARS   = 4000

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

STOP_WORDS = {
    "is", "are", "the", "a", "an", "to", "in", "of", "for",
    "with", "out", "on", "and", "from", "receiving", "going",
    "will", "has", "been", "have", "its",
}

def claim_tokens(claim: str) -> set:
    return {
        w.lower().strip("$,.?:;\"'!")
        for w in claim.split()
        if w.lower().strip("$,.?:;\"'!") not in STOP_WORDS and len(w) > 2
    }

def token_score(tokens: set, text: str) -> float:
    if not tokens:
        return 0.0
    matched = sum(1 for t in tokens if t in text.lower())
    return round(matched / len(tokens), 3)

def strip_html(raw: str) -> str:
    soup = BeautifulSoup(raw, "html.parser")
    return soup.get_text(separator=" ", strip=True)


# ══════════════════════════════════════════════════════════════════════════════
# Node 0 — Claims cache lookup (pgvector)
# ══════════════════════════════════════════════════════════════════════════════


def claims_cache_lookup_node(state: FactCheckState) -> FactCheckState:
    """
    Search Supabase claims for a near-duplicate already verified.
    On hit, populate result and skip the CNA/Tavily/LLM pipeline.
    """
    print("\n[ClaimsCache] Checking Supabase vector cache…")

    if not os.environ.get("SUPABASE_URL") or not os.environ.get("DB_API_KEY"):
        print("  · SUPABASE_URL / DB_API_KEY not set — skipping cache lookup.")
        return state

    probe = (state.raw_input or "").strip()
    if not probe:
        return state

    try:
        cached = lookup_cached_claim(probe, db=_get_supabase_client())
    except Exception as exc:
        state.errors.append(f"CLAIMS_CACHE: {exc}")
        print(f"  · Cache lookup failed ({exc}) — running full verification.")
        return state

    if not cached:
        print("  · No cache hit — proceeding with full Veritas pipeline.")
        return state

    print(
        f"  ✓ Cache hit (sim={cached.get('similarity', 0):.3f}) "
        f"verdict={cached.get('verdict')} — skipping live verification."
    )

    state.cache_hit = True
    state.claim = cached["claim_text"]
    state.original_claim = cached["claim_text"]
    state.interpreted_claim = cached.get("interpreted_claim") or cached["claim_text"]
    state.result = FactCheckResult(
        claim=cached["claim_text"],
        interpreted_claim=state.interpreted_claim,
        verdict=cached["verdict"],
        truth_score=cached["truth_score"],
        confidence_index=cached["confidence_index"],
        reasoning=cached.get("reasoning") or "Matched a previously verified claim in the village cache.",
        relevant_sources=cached.get("relevant_sources") or [],
        recommendation=cached.get("recommendation") or "",
        status="OK",
        from_cache=True,
    )
    return state


def route_after_cache_lookup(state: FactCheckState) -> str:
    if state.cache_hit and state.result is not None:
        return "end"
    return "claim_extractor"


# ══════════════════════════════════════════════════════════════════════════════
# Node 1 — Claim Extractor
# ══════════════════════════════════════════════════════════════════════════════

EXTRACTOR_SYSTEM = textwrap.dedent("""
    You are a claim extraction engine for a Singapore fact-checking platform.

    Your job is to read raw, unstructured text submitted by a user — this may
    be a WhatsApp forward, a social media post, a news snippet, a screenshot
    transcription, a voice-note summary, or any informal message — and produce:

    1. INPUT_TYPE   : A brief label describing the kind of content
                      (e.g. "WhatsApp forward", "Facebook post",
                      "news headline", "word-of-mouth report", "mixed text").

    2. CLAIM_COUNT  : The number of distinct, independently verifiable
                      factual claims you found (integer, 1–5).

    3. CLAIM_1 … CLAIM_N : Each extracted claim as a single, self-contained,
                      declarative sentence. Strip opinion, emotion, and
                      forwarding metadata. Keep only the core factual assertion.
                      If multiple sentences share the same factual assertion,
                      merge them into one claim.

    4. PRIMARY_CLAIM : The single most important / most viral / most harmful
                      claim to fact-check first. Must exactly match one of the
                      CLAIM_N entries above.

    Rules:
    - If the input is already a single clean factual claim, return it verbatim
      as CLAIM_1 and PRIMARY_CLAIM with CLAIM_COUNT: 1.
    - Ignore opinion, satire labels, and questions — only extract assertions.
    - Keep claims concise (one sentence each). Do not add caveats or hedging.
    - Use Singapore English conventions where relevant.
    - If the text contains NO verifiable factual claims (pure opinion, empty,
      etc.), set CLAIM_COUNT: 0 and PRIMARY_CLAIM: NONE.

    Respond EXACTLY in this format (no markdown, no extra lines):

    INPUT_TYPE: <label>
    CLAIM_COUNT: <integer>
    CLAIM_1: <claim sentence>
    CLAIM_2: <claim sentence>   ← include only if CLAIM_COUNT >= 2
    CLAIM_3: <claim sentence>   ← include only if CLAIM_COUNT >= 3
    CLAIM_4: <claim sentence>   ← include only if CLAIM_COUNT >= 4
    CLAIM_5: <claim sentence>   ← include only if CLAIM_COUNT >= 5
    PRIMARY_CLAIM: <the most important claim, verbatim from above>
""").strip()


def claim_extractor_node(state: FactCheckState) -> FactCheckState:
    """
    Receives raw unstructured text (state.raw_input) and uses the LLM to:
      - Identify the type of content submitted
      - Extract all distinct, independently checkable factual claims
      - Select the single most important claim as state.claim

    If the LLM call fails or raw_input looks like a plain claim already,
    the node falls back to treating raw_input directly as the claim so
    the rest of the pipeline is never blocked.
    """
    print(f"\n{'='*65}")
    print(f"[ClaimExtractor] Raw input received ({len(state.raw_input)} chars):")
    preview = state.raw_input[:200].replace("\n", " ")
    print(f"  {preview}{'…' if len(state.raw_input) > 200 else ''}")
    print(f"{'='*65}")

    # ── Fallback: treat raw_input as a direct claim ────────────────────────
    def _use_raw_as_claim():
        state.claim           = state.raw_input.strip()
        state.extracted_claims = [state.claim]
        state.input_type      = "direct claim"
        print("  · Using raw input directly as claim (fallback).")

    if not state.raw_input.strip():
        state.errors.append("CLAIM_EXTRACTOR: Empty input provided.")
        return state

    api_key = os.environ.get("GROQ_API_KEY", "")
    if not api_key:
        print("  · No GROQ_API_KEY — skipping extraction, using raw input as claim.")
        _use_raw_as_claim()
        return state

    from agent_runtime import get_groq_client

    client = get_groq_client()

    try:
        response = client.chat.completions.create(
            model="llama-3.3-70b-versatile",
            messages=[
                {"role": "system", "content": EXTRACTOR_SYSTEM},
                {"role": "user",   "content": f'TEXT TO ANALYSE:\n"""\n{state.raw_input}\n"""'},
            ],
            temperature=0.0,
            max_tokens=400,
        )
        raw = response.choices[0].message.content.strip()
        print(f"  LLM extractor raw output:\n    {raw.replace(chr(10), chr(10)+'    ')}")

        def _get(pattern: str) -> str:
            m = re.search(pattern, raw, re.IGNORECASE)
            return m.group(1).strip() if m else ""

        input_type   = _get(r"INPUT_TYPE:\s*(.+)")
        claim_count  = int(_get(r"CLAIM_COUNT:\s*(\d+)") or "0")
        primary      = _get(r"PRIMARY_CLAIM:\s*(.+)")

        # Collect all numbered claims
        extracted: List[str] = []
        for i in range(1, 6):
            c = _get(rf"CLAIM_{i}:\s*(.+)")
            if c:
                extracted.append(c)

        if claim_count == 0 or primary.upper() == "NONE" or not primary:
            state.errors.append("CLAIM_EXTRACTOR: No verifiable claims found in input.")
            print("  ✗ No verifiable claims detected.")
            _use_raw_as_claim()
            return state

        state.input_type       = input_type or "unknown"
        state.extracted_claims = extracted or [primary]
        state.claim            = primary

        print(f"  ✓ Input type:      {state.input_type}")
        print(f"  ✓ Claims found:    {len(state.extracted_claims)}")
        for i, c in enumerate(state.extracted_claims, 1):
            marker = " ◀ PRIMARY" if c == state.claim else ""
            print(f"    {i}. {c}{marker}")

        if len(state.extracted_claims) > 1:
            print(f"\n  ℹ  Pipeline will check the PRIMARY claim.")
            print(f"     Other extracted claims available in state.extracted_claims")
            print(f"     for downstream multi-claim processing.")

    except Exception as e:
        state.errors.append(f"CLAIM_EXTRACTOR: {e}")
        print(f"  · Extractor failed ({e}) — using raw input as claim.")
        _use_raw_as_claim()

    return state


# ══════════════════════════════════════════════════════════════════════════════
# Node 1 — Main Agent
# ══════════════════════════════════════════════════════════════════════════════

def main_agent_node(state: FactCheckState) -> FactCheckState:
    print(f"\n[MainAgent] Claim to check: {state.claim!r}")

    if not state.claim.strip():
        state.errors.append("MAIN_AGENT: Empty claim provided.")

    # Preserve the original verbatim
    state.original_claim    = state.claim
    state.interpreted_claim = state.claim   # default — interpreter may override

    return state


# ══════════════════════════════════════════════════════════════════════════════
# Node 2 — Claim Interpreter
# ══════════════════════════════════════════════════════════════════════════════

INTERPRETER_SYSTEM = textwrap.dedent("""
    You are a claim pre-processor for a Singapore fact-checking system.

    Your job is to read a raw user-submitted claim and produce:
    1. A precise, literal fact statement that captures the TRUE INTENDED MEANING.
    2. A short plain-English note explaining what the claim actually means.
    3. Two or three targeted search queries that will find the most relevant
       official sources to verify the precise claim.

    Key rules:
    - Colloquial language, slang, and informal phrasing must be interpreted
      in their Singapore context before being checked.
    - "Circle Line closed" in common usage in Singapore means completing the
      loop between HarbourFront and Marina Bay — NOT shutting down the service.
    - "Kena" = affected by / suffered. "Lah", "leh", "lor" are filler particles.
    - Never change the topic. If you are uncertain about the intended meaning,
      produce the most plausible interpretation and flag it.
    - MRT line names: North-South (Red), East-West (Green), Circle (Yellow/Orange),
      Downtown (Blue), Thomson-East Coast (Brown/Purple), Jurong Region, Cross Island.

    Respond EXACTLY in this format (no markdown):

    INTERPRETED_CLAIM: <single precise declarative sentence>
    NOTE: <one sentence explaining what the original claim means in plain English>
    SEARCH_QUERY_1: <specific search query>
    SEARCH_QUERY_2: <specific search query>
    SEARCH_QUERY_3: <specific search query>
""").strip()


def claim_interpreter_node(state: FactCheckState) -> FactCheckState:
    """
    Uses the LLM to disambiguate colloquial or ambiguous claims into a
    precise fact statement and structured search queries before any
    keyword-based searching happens.

    Falls back to the original claim if the API call fails, so the
    pipeline is never blocked by interpreter errors.
    """
    print("\n[ClaimInterpreter] Disambiguating claim intent…")

    api_key = os.environ.get("GROQ_API_KEY", "")
    if not api_key:
        print("  · No GROQ_API_KEY — skipping interpretation, using raw claim.")
        return state

    from agent_runtime import get_groq_client

    client = get_groq_client()

    try:
        response = client.chat.completions.create(
            model="llama-3.3-70b-versatile",
            messages=[
                {"role": "system", "content": INTERPRETER_SYSTEM},
                {"role": "user",   "content": f'CLAIM: "{state.claim}"'},
            ],
            temperature=0.0,
            max_tokens=300,
        )
        raw = response.choices[0].message.content.strip()
        print(f"  LLM interpretation raw output:\n    {raw.replace(chr(10), chr(10)+'    ')}")

        def _get(pattern: str) -> str:
            m = re.search(pattern, raw, re.IGNORECASE)
            return m.group(1).strip() if m else ""

        interpreted = _get(r"INTERPRETED_CLAIM:\s*(.+)")
        note        = _get(r"NOTE:\s*(.+)")
        q1          = _get(r"SEARCH_QUERY_1:\s*(.+)")
        q2          = _get(r"SEARCH_QUERY_2:\s*(.+)")
        q3          = _get(r"SEARCH_QUERY_3:\s*(.+)")

        queries = [q for q in [q1, q2, q3] if q]

        if interpreted:
            state.interpreted_claim   = interpreted
            state.interpretation_note = note or ""
            state.search_queries      = queries
            print(f"  ✓ Original:    {state.original_claim}")
            print(f"  ✓ Interpreted: {state.interpreted_claim}")
            print(f"  ✓ Note:        {state.interpretation_note}")
            print(f"  ✓ Queries:     {queries}")
        else:
            print("  · Interpreter returned no INTERPRETED_CLAIM — using raw claim.")

    except Exception as e:
        state.errors.append(f"CLAIM_INTERPRETER: {e}")
        print(f"  · Interpreter failed ({e}) — using raw claim.")

    return state


# ══════════════════════════════════════════════════════════════════════════════
# Node 3 — CNA Worker
# ══════════════════════════════════════════════════════════════════════════════

CNA_RSS_FEEDS = {
    "Singapore": "https://www.channelnewsasia.com/api/v1/rss-outbound-feed?_format=xml&category=10416",
    "Asia":      "https://www.channelnewsasia.com/api/v1/rss-outbound-feed?_format=xml&category=6511",
    "Business":  "https://www.channelnewsasia.com/api/v1/rss-outbound-feed?_format=xml&category=6936",
    "World":     "https://www.channelnewsasia.com/api/v1/rss-outbound-feed?_format=xml&category=6311",
    "Latest":    "https://www.channelnewsasia.com/api/v1/rss-outbound-feed?_format=xml",
}


def _scrape_cna_article(url: str) -> Optional[str]:
    try:
        resp = SESSION.get(url, timeout=12)
        if resp.status_code != 200:
            return None
        soup = BeautifulSoup(resp.text, "html.parser")
        for tag in soup(["script","style","nav","header","footer","aside","form","iframe"]):
            tag.decompose()
        container = (
            soup.find("div", class_="text-long") or
            soup.find("div", class_="content")   or
            soup.find("article")                  or
            soup.body
        )
        if not container:
            return None
        paragraphs = [
            p.get_text(strip=True) for p in container.find_all("p")
            if len(p.get_text(strip=True)) > 20
            and not p.get_text(strip=True).startswith("Advertisement")
        ]
        return "\n\n".join(paragraphs)[:MAX_CHARS] if paragraphs else None
    except Exception:
        return None


def cna_worker_node(state: FactCheckState) -> FactCheckState:
    """
    Scores RSS items against the INTERPRETED claim tokens.
    If the interpreter produced explicit search queries, those are used
    for a broader token set, maximising recall.
    """
    print("\n[CNAWorker] Scanning CNA RSS feeds…")

    search_text = state.interpreted_claim or state.claim
    tokens = claim_tokens(search_text)

    for q in state.search_queries:
        tokens |= claim_tokens(q)

    matched: Dict[str, Dict] = {}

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
                desc     = _text("description")
                pub_date = _text("pubDate") or "N/A"
                if not link or link in matched:
                    continue
                score = token_score(tokens, f"{title} {desc}")
                if score > 0.0:
                    matched[link] = {
                        "source": "CNA", "url": link, "title": title,
                        "snippet": strip_html(desc), "content": strip_html(desc),
                        "pub_date": pub_date, "score": score,
                    }
        except Exception as e:
            state.errors.append(f"CNA_WORKER[{category}]: {e}")

    top = sorted(matched.values(), key=lambda x: x["score"], reverse=True)[:5]
    print(f"  {len(top)} RSS candidate(s) found. Deep scraping…")

    for art in top:
        full = _scrape_cna_article(art["url"])
        if full:
            art["content"] = full
            print(f"  ✓ [{art['score']}] {art['title'][:55]}…")
        else:
            print(f"  · [kept snippet] {art['title'][:55]}…")
        time.sleep(CRAWL_DELAY)

    state.cna_articles = top
    return state


# ══════════════════════════════════════════════════════════════════════════════
# Node 4 — Tavily Worker
# ══════════════════════════════════════════════════════════════════════════════

GOVSG_DOMAINS = [
    "gov.sg",     "moh.gov.sg",  "pmo.gov.sg",  "mha.gov.sg",
    "mci.gov.sg", "spf.gov.sg",  "mom.gov.sg",  "mof.gov.sg",
    "msf.gov.sg", "ica.gov.sg",  "cpf.gov.sg",  "hsa.gov.sg",
    "nea.gov.sg", "scdf.gov.sg", "lta.gov.sg",  "mot.gov.sg",
    "channelnewsasia.com", "straitstimes.com",
]

# Singapore + regional news domains for targeted web search
NEWS_SITES = [
    "straitstimes.com", "channelnewsasia.com", "todayonline.com",
    "mothership.sg", "stomp.sg", "asiaone.com", "8world.com",
    "bernama.com", "thestar.com.my",
]

MIN_RELEVANCE_SCORE = float(os.environ.get("VERITAS_MIN_RELEVANCE", "0.22"))
MAX_COLLATED_SOURCES = max(6, int(os.environ.get("VERITAS_MAX_SOURCES", "12")))
WEAK_SOURCE_THRESHOLD = float(os.environ.get("VERITAS_WEAK_THRESHOLD", "0.35"))


def _claim_search_tokens(state: FactCheckState) -> set:
    tokens = claim_tokens(state.interpreted_claim or state.claim)
    for q in state.search_queries:
        tokens |= claim_tokens(q.strip().strip('"\''))
    return tokens


def _clean_search_query(q: str) -> str:
    return (q or "").strip().strip('"\'')


def _build_internet_queries(state: FactCheckState) -> List[str]:
    """Keyword queries for generic internet search — claim text + interpreter queries."""
    seen: set = set()
    out: List[str] = []

    def add(q: str) -> None:
        q = _clean_search_query(q)
        if len(q) < 8:
            return
        key = q.lower()
        if key in seen:
            return
        seen.add(key)
        out.append(q)

    add(state.interpreted_claim or state.claim)
    add(state.original_claim or state.claim)
    for q in state.search_queries[:4]:
        add(q)

    tokens = sorted(
        _claim_search_tokens(state),
        key=lambda t: (-len(t), t),
    )
    if len(tokens) >= 3:
        add(" ".join(tokens[:10]))

    if state.interpreted_claim and "singapore" not in state.interpreted_claim.lower():
        add(f"{state.interpreted_claim} Singapore")

    return out[:6]


def _enrich_article_body(art: Dict[str, Any]) -> None:
    """Fetch full page text when snippet is thin."""
    if len(art.get("content", "")) >= 500:
        return
    url = art.get("url", "")
    if not url:
        return
    fetched = _fetch_govsg_article(url)
    if fetched and len(fetched) > len(art.get("content", "")):
        art["content"] = fetched
        return
    try:
        resp = SESSION.get(url, timeout=10, allow_redirects=True)
        if resp.status_code != 200:
            return
        soup = BeautifulSoup(resp.text, "html.parser")
        for tag in soup(["script", "style", "nav", "header", "footer", "aside"]):
            tag.decompose()
        body = soup.find("main") or soup.find("article") or soup.body
        if not body:
            return
        lines = [l.strip() for l in body.get_text("\n", strip=True).splitlines() if l.strip()]
        text = "\n".join(lines)[:MAX_CHARS]
        if len(text) > len(art.get("content", "")):
            art["content"] = text
    except Exception:
        pass


def _ingest_search_hit(
    bucket: Dict[str, Dict],
    *,
    url: str,
    title: str,
    snippet: str,
    content: str,
    source: str,
    tokens: set,
    pub_date: str = "N/A",
) -> None:
    if not url or url in bucket:
        return
    blob = f"{title} {snippet} {content}"
    bucket[url] = {
        "source":   source,
        "url":      url,
        "title":    strip_html(title),
        "snippet":  strip_html(snippet),
        "content":  strip_html(content or snippet),
        "pub_date": pub_date,
        "score":    token_score(tokens, blob),
    }


def _is_tavily_off() -> bool:
    from agent_runtime import tavily_enabled

    return not tavily_enabled()


def _ddg_search(query: str, *, site: str = "", max_results: int = 5) -> List[Dict[str, Any]]:
    """
    Free HTML search fallback when Tavily quota is exhausted.
    No API key — uses DuckDuckGo lite results.
    """
    from urllib.parse import quote_plus, unquote, urlparse

    full_query = f"site:{site} {query}".strip() if site else query
    url = f"https://html.duckduckgo.com/html/?q={quote_plus(full_query)}"
    try:
        resp = SESSION.get(
            url,
            timeout=12,
            headers={"Accept-Language": "en-SG,en;q=0.9"},
        )
        if resp.status_code != 200:
            return []
    except Exception:
        return []

    soup = BeautifulSoup(resp.text, "html.parser")
    out: List[Dict[str, Any]] = []
    for block in soup.select(".result")[: max_results * 2]:
        link_el = block.select_one("a.result__a")
        snippet_el = block.select_one(".result__snippet")
        if not link_el:
            continue
        href = link_el.get("href") or ""
        if "uddg=" in href:
            from urllib.parse import parse_qs

            parsed = urlparse(href)
            qs = parse_qs(parsed.query)
            href = unquote(qs.get("uddg", [href])[0])
        title = link_el.get_text(" ", strip=True)
        snippet = snippet_el.get_text(" ", strip=True) if snippet_el else ""
        if not href.startswith("http"):
            continue
        out.append({"url": href, "title": title, "snippet": snippet})
        if len(out) >= max_results:
            break
    return out


def _articles_from_ddg(
    query: str,
    tokens: set,
    *,
    source_label: str,
    site: str = "",
    max_results: int = 5,
) -> List[Dict[str, Any]]:
    articles: List[Dict[str, Any]] = []
    for hit in _ddg_search(query, site=site, max_results=max_results):
        url = hit["url"]
        title = hit["title"]
        snippet = hit["snippet"]
        score = token_score(tokens, f"{title} {snippet}")
        articles.append({
            "source":  source_label,
            "url":     url,
            "title":   title,
            "snippet": strip_html(snippet),
            "content": strip_html(snippet),
            "score":   score,
        })
    return sorted(articles, key=lambda x: x["score"], reverse=True)


def _fetch_govsg_article(url: str) -> Optional[str]:
    try:
        from urllib.parse import urlparse
        root_url = f"{urlparse(url).scheme}://{urlparse(url).netloc}/"
        SESSION.get(root_url, timeout=6)
        time.sleep(0.4)
        resp = SESSION.get(url, timeout=10, allow_redirects=True)
        if resp.status_code != 200:
            return None
        soup = BeautifulSoup(resp.text, "html.parser")
        for tag in soup(["script","style","nav","header","footer","aside","form","noscript"]):
            tag.decompose()
        main = (
            soup.find("main") or soup.find("article") or
            soup.find(id="content") or
            soup.find("div", class_=lambda c: c and "content" in c.lower()) or
            soup.body
        )
        if not main:
            return None
        lines = [l for l in main.get_text("\n", strip=True).splitlines() if l.strip()]
        return "\n".join(lines)[:MAX_CHARS]
    except Exception:
        return None


def tavily_worker_node(state: FactCheckState) -> FactCheckState:
    tokens = claim_tokens(state.interpreted_claim or state.claim)
    for q in state.search_queries:
        tokens |= claim_tokens(q)

    primary_query = (
        state.search_queries[0]
        if state.search_queries
        else f"{state.interpreted_claim or state.claim} Singapore official"
    )

    all_results: Dict[str, Dict] = {}

    if _is_tavily_off():
        print("\n[TavilyWorker] Tavily unavailable (quota/disabled) — using gov.sg web search fallback…")
        for site in ("gov.sg", "cpf.gov.sg", "channelnewsasia.com"):
            for art in _articles_from_ddg(
                primary_query,
                tokens,
                source_label="GOV.SG (fallback)",
                site=site,
                max_results=3,
            ):
                all_results.setdefault(art["url"], art)
    else:
        print("\n[TavilyWorker] Querying gov.sg + transport domains via Tavily…")
        from agent_runtime import get_tavily_client, is_tavily_quota_error, mark_tavily_quota_exhausted, tavily_search

        client = get_tavily_client()
        depth = os.environ.get("TAVILY_SEARCH_DEPTH", "basic").strip() or "basic"
        max_queries = max(1, int(os.environ.get("TAVILY_MAX_QUERIES", "2")))
        queries_to_run = [primary_query] + (state.search_queries[1:max_queries] if state.search_queries else [])

        for query in queries_to_run:
            if _is_tavily_off():
                break
            try:
                response = tavily_search(
                    client,
                    query=query,
                    search_depth=depth,
                    include_domains=GOVSG_DOMAINS,
                    max_results=5,
                    include_answer=False,
                    include_raw_content=True,
                )
                for r in response.get("results", []):
                    url      = r.get("url", "")
                    title    = r.get("title", "")
                    snippet  = r.get("content", "")
                    raw_text = r.get("raw_content") or snippet or ""
                    if not url or url in all_results:
                        continue
                    score = token_score(tokens, f"{title} {snippet}")
                    all_results[url] = {
                        "source":  "GOV.SG",
                        "url":     url,
                        "title":   title,
                        "snippet": strip_html(snippet),
                        "content": strip_html(raw_text[:MAX_CHARS]),
                        "score":   score,
                    }
            except Exception as e:
                if is_tavily_quota_error(e):
                    mark_tavily_quota_exhausted(str(e))
                    state.errors.append(
                        "TAVILY_WORKER: monthly usage limit reached — using free search fallback for remaining steps."
                    )
                    break
                state.errors.append(f"TAVILY_WORKER[{query[:40]}]: {e}")

        if _is_tavily_off() and not all_results:
            print("  · Tavily failed — retrying with gov.sg web search fallback…")
            for art in _articles_from_ddg(
                primary_query,
                tokens,
                source_label="GOV.SG (fallback)",
                site="gov.sg",
                max_results=5,
            ):
                all_results.setdefault(art["url"], art)

    results = sorted(all_results.values(), key=lambda x: x["score"], reverse=True)

    print(f"  {len(results)} Tavily result(s). Enriching thin snippets…")
    for art in results:
        if len(art.get("content", "")) < 500:
            fetched = _fetch_govsg_article(art["url"])
            if fetched and len(fetched) > len(art.get("content", "")):
                art["content"] = fetched
                print(f"  ✓ Enriched {art['url'][:55]}")
            time.sleep(CRAWL_DELAY)

    state.tavily_articles = results
    return state


# ══════════════════════════════════════════════════════════════════════════════
# Node 4b — Internet Search Worker (always runs)
# ══════════════════════════════════════════════════════════════════════════════


def internet_search_worker_node(state: FactCheckState) -> FactCheckState:
    """
    Generic keyword internet search — runs on every claim after gov.sg/Tavily.
    Uses interpreter queries + DDG (free) and Tavily (when available) for breadth.
    """
    print("\n[InternetSearch] Generic keyword web search…")

    tokens = _claim_search_tokens(state)
    queries = _build_internet_queries(state)
    all_results: Dict[str, Dict] = {}

    print(f"  · {len(queries)} keyword query/queries")

    # ── DuckDuckGo: open web + Singapore news sites ───────────────────────────
    for query in queries[:4]:
        for art in _articles_from_ddg(
            query,
            tokens,
            source_label="INTERNET",
            max_results=6,
        ):
            all_results.setdefault(art["url"], art)
        time.sleep(0.35)

    for site in NEWS_SITES[:5]:
        q = queries[0] if queries else (state.interpreted_claim or state.claim)
        for art in _articles_from_ddg(
            q,
            tokens,
            source_label=f"NEWS ({site})",
            site=site,
            max_results=4,
        ):
            all_results.setdefault(art["url"], art)
        time.sleep(0.25)

    # ── Tavily: unrestricted web (extra recall when quota allows) ─────────────
    if not _is_tavily_off() and queries:
        from agent_runtime import get_tavily_client, is_tavily_quota_error, mark_tavily_quota_exhausted, tavily_search

        client = get_tavily_client()
        depth = os.environ.get("TAVILY_SEARCH_DEPTH", "basic").strip() or "basic"
        for query in queries[:3]:
            if _is_tavily_off():
                break
            try:
                response = tavily_search(
                    client,
                    query=query,
                    search_depth=depth,
                    max_results=8,
                    include_answer=False,
                    include_raw_content=True,
                )
                for r in response.get("results", []):
                    _ingest_search_hit(
                        all_results,
                        url=r.get("url", ""),
                        title=r.get("title", ""),
                        snippet=r.get("content", ""),
                        content=(r.get("raw_content") or r.get("content") or "")[:MAX_CHARS],
                        source="INTERNET (Tavily)",
                        tokens=tokens,
                    )
            except Exception as e:
                if is_tavily_quota_error(e):
                    mark_tavily_quota_exhausted(str(e))
                    state.errors.append("INTERNET_SEARCH: Tavily limit — continuing with DDG results.")
                    break
                state.errors.append(f"INTERNET_SEARCH[{query[:40]}]: {e}")

    results = sorted(all_results.values(), key=lambda x: x["score"], reverse=True)[:14]
    print(f"  {len(results)} internet candidate(s). Enriching top articles…")

    for art in results[:8]:
        before = len(art.get("content", ""))
        _enrich_article_body(art)
        if len(art.get("content", "")) > before:
            art["score"] = token_score(tokens, f"{art.get('title','')} {art.get('content','')}")
            print(f"  ✓ Enriched {art['url'][:58]}")
        time.sleep(CRAWL_DELAY * 0.5)

    state.internet_articles = results
    return state


# ══════════════════════════════════════════════════════════════════════════════
# Node 5 — Content Collator
# ══════════════════════════════════════════════════════════════════════════════

def _merge_worker_articles(state: FactCheckState) -> List[Dict[str, Any]]:
    tokens = _claim_search_tokens(state)
    seen: set = set()
    merged: List[Dict[str, Any]] = []

    pools = (
        state.cna_articles
        + state.tavily_articles
        + state.internet_articles
        + state.broad_search_articles
    )
    for art in pools:
        url = art.get("url", "")
        if not url or url in seen:
            continue
        seen.add(url)
        title = strip_html(art.get("title", ""))
        content = strip_html(art.get("content", "") or art.get("snippet", ""))
        score = token_score(tokens, f"{title} {content}")
        merged.append({
            "source":   art.get("source", "UNKNOWN"),
            "url":      url,
            "title":    title,
            "content":  content,
            "pub_date": art.get("pub_date", "N/A"),
            "score":    max(score, float(art.get("score") or 0)),
        })

    return sorted(merged, key=lambda x: x["score"], reverse=True)


def collator_node(state: FactCheckState) -> FactCheckState:
    print("\n[Collator] Merging, re-scoring and deduplicating sources…")

    all_merged = _merge_worker_articles(state)[:MAX_COLLATED_SOURCES]
    relevant = [s for s in all_merged if s["score"] >= MIN_RELEVANCE_SCORE]

    # Rescue: keep top articles even below gate if we'd otherwise have almost nothing
    if len(relevant) < 3 and all_merged:
        relevant = all_merged[: min(5, len(all_merged))]

    best = relevant[0]["score"] if relevant else (all_merged[0]["score"] if all_merged else 0.0)

    if relevant:
        print(
            f"  {len(relevant)} source(s) for LLM "
            f"(gate ≥{MIN_RELEVANCE_SCORE}, best={best:.3f}, pool={len(all_merged)}):"
        )
        for s in relevant[:6]:
            print(f"    [{s['score']:.3f}] {s['source'][:18]:18} {s['title'][:50]}")
    else:
        print(f"  ✗ No usable sources (best score: {best:.3f}) — flagging broad fallback.")

    state.collated_sources = relevant
    state.no_sources_found = len(relevant) == 0
    state.weak_sources = (
        state.no_sources_found
        or len(relevant) < 2
        or best < WEAK_SOURCE_THRESHOLD
    )
    return state


# ══════════════════════════════════════════════════════════════════════════════
# Node 5b — Broad Search Worker  (fallback)
# ══════════════════════════════════════════════════════════════════════════════

def route_after_collator(state: FactCheckState) -> str:
    if state.weak_sources:
        reason = "no sources" if state.no_sources_found else "weak/low-relevance sources"
        print(f"\n[Router] {reason} → extra broad internet search pass.")
        return "broad_search_worker"
    print(f"\n[Router] {len(state.collated_sources)} solid source(s) → LLM evaluation.")
    return "llm_node"


def broad_search_worker_node(state: FactCheckState) -> FactCheckState:
    """Second-pass internet search when collated sources are weak or missing."""
    print("\n[BroadSearchWorker] Extra unrestricted internet search…")

    tokens = _claim_search_tokens(state)
    search_queries = _build_internet_queries(state)
    all_results: Dict[str, Dict] = {
        art["url"]: art for art in state.collated_sources if art.get("url")
    }

    for query in search_queries:
        for art in _articles_from_ddg(
            f"{_clean_search_query(query)} news",
            tokens,
            source_label="INTERNET (broad)",
            max_results=6,
        ):
            art["pub_date"] = "N/A"
            all_results.setdefault(art["url"], art)

    if not _is_tavily_off():
        from agent_runtime import get_tavily_client, is_tavily_quota_error, mark_tavily_quota_exhausted, tavily_search

        client = get_tavily_client()
        depth = os.environ.get("TAVILY_SEARCH_DEPTH", "basic").strip() or "basic"
        for query in search_queries[:3]:
            if _is_tavily_off():
                break
            try:
                response = tavily_search(
                    client,
                    query=f"{_clean_search_query(query)} fact check",
                    search_depth=depth,
                    max_results=8,
                    include_answer=False,
                    include_raw_content=True,
                )
                for r in response.get("results", []):
                    _ingest_search_hit(
                        all_results,
                        url=r.get("url", ""),
                        title=r.get("title", ""),
                        snippet=r.get("content", ""),
                        content=(r.get("raw_content") or r.get("content") or "")[:MAX_CHARS],
                        source="INTERNET (broad/Tavily)",
                        tokens=tokens,
                    )
            except Exception as e:
                if is_tavily_quota_error(e):
                    mark_tavily_quota_exhausted(str(e))
                    break
                state.errors.append(f"BROAD_SEARCH[{query[:40]}]: {e}")

    results = sorted(all_results.values(), key=lambda x: x["score"], reverse=True)
    print(f"  {len(results)} total source(s) after broad pass.")

    for art in results[:10]:
        _enrich_article_body(art)
        time.sleep(CRAWL_DELAY * 0.4)

    state.broad_search_articles = [a for a in results if a.get("source", "").startswith("INTERNET (broad")]

    merged = sorted(all_results.values(), key=lambda x: x["score"], reverse=True)
    relevant = [s for s in merged if s["score"] >= MIN_RELEVANCE_SCORE]
    if len(relevant) < 3 and merged:
        relevant = merged[: min(6, len(merged))]

    state.collated_sources = relevant[:MAX_COLLATED_SOURCES]
    state.no_sources_found = len(state.collated_sources) == 0
    state.weak_sources = False

    if state.collated_sources:
        print(f"  ✓ {len(state.collated_sources)} source(s) ready (best={state.collated_sources[0]['score']:.3f}).")
    else:
        print("  ✗ Broad search still returned no usable sources.")

    return state


# ══════════════════════════════════════════════════════════════════════════════
# Node 6 — LLM Node
# ══════════════════════════════════════════════════════════════════════════════

SYSTEM_PROMPT = textwrap.dedent("""
    You are Veritas, a fact-checking engine for Singapore's civic verification
    platform. Evaluate claims ONLY against the provided source payloads.
    Never inject external world knowledge.

    You will be given:
    - ORIGINAL CLAIM   : the raw user-submitted text
    - INTERPRETED CLAIM: a precise restatement of what the claim actually means
    - NOTE             : plain-English explanation of the intended meaning

    Always evaluate the INTERPRETED CLAIM against the sources, not the
    literal words of the original claim.

    Respond EXACTLY in this format (no markdown, no extra lines):

    TRUTH SCORE: <integer 0-100>
    CONFIDENCE INDEX: <float 0.00-1.00>
    VERDICT: <SUPPORTED|CONTRADICTED|PARTIALLY TRUE|UNVERIFIABLE>
    REASONING:
    <step-by-step logic referencing Source 1, Source 2, etc.>
    RELEVANT SOURCES:
    <newline-separated list of URLs used>
    RECOMMENDATION:
    <one sentence action direction>

    ── SCORING GUIDE ────────────────────────────────────────────────────
    TRUTH SCORE:
      85-100 : Fully supported — sources confirm the interpreted claim
      40-84  : Partially true — sources confirm part but not all details
      15-39  : Substantially false — sources conflict with key details
      0-14   : False or completely unsupported

    CONFIDENCE INDEX: > 0.0 whenever verdict ≠ UNVERIFIABLE.
    INTERNET (FALLBACK) sources: apply a -0.10 penalty.

    ── VERDICT RULES ────────────────────────────────────────────────────
    SUPPORTED      : Sources directly confirm the interpreted claim.
    CONTRADICTED   : Sources show the interpreted claim is false/fabricated.
                     Use this even when no source uses the claim's exact words —
                     absence of evidence from official sources IS evidence.
    PARTIALLY TRUE : Mixed — some facts correct, others wrong/exaggerated.
    UNVERIFIABLE   : Use ONLY when NONE of the sources mention the people, places,
                     events, or policies in the interpreted claim at all.
                     If sources discuss the same incident/topic but lack one detail,
                     prefer PARTIALLY TRUE or CONTRADICTED — not UNVERIFIABLE.
                     Do NOT use if sources discuss the topic but disprove it.
    ─────────────────────────────────────────────────────────────────────
""").strip()


def _build_context(sources: List[Dict]) -> str:
    blocks = []
    for i, src in enumerate(sources, 1):
        blocks.append(
            f"--- SOURCE {i} ({src['source']}) ---\n"
            f"Title:        {src['title']}\n"
            f"URL:          {src['url']}\n"
            f"Published:    {src.get('pub_date','N/A')}\n"
            f"Match Score:  {src['score']}\n"
            f"Content:\n{src['content']}\n"
        )
    return "\n".join(blocks)


def llm_node(state: FactCheckState) -> FactCheckState:
    print(f"\n[LLMNode] Sending {len(state.collated_sources)} source(s) to Groq…")

    api_key = os.environ.get("GROQ_API_KEY", "")
    if not api_key:
        state.errors.append("LLM_NODE: GROQ_API_KEY not set.")
        state.llm_raw_response = (
            "TRUTH SCORE: 0\nCONFIDENCE INDEX: 0.00\nVERDICT: UNVERIFIABLE\n"
            "REASONING:\nGroq API key missing.\nRELEVANT SOURCES:\nN/A\n"
            "RECOMMENDATION:\nConfigure GROQ_API_KEY."
        )
        return state

    if not state.collated_sources:
        state.llm_raw_response = (
            "TRUTH SCORE: 0\nCONFIDENCE INDEX: 0.00\nVERDICT: UNVERIFIABLE\n"
            "REASONING:\nNo source payloads assembled.\nRELEVANT SOURCES:\nN/A\n"
            "RECOMMENDATION:\nBroaden the search scope."
        )
        return state

    from agent_runtime import get_groq_client

    client = get_groq_client()
    context = _build_context(state.collated_sources)

    user_message = textwrap.dedent(f"""
        ORIGINAL CLAIM:    "{state.original_claim}"
        INTERPRETED CLAIM: "{state.interpreted_claim}"
        NOTE: {state.interpretation_note}

        SOURCE PAYLOADS:
        {context}

        Evaluate the INTERPRETED CLAIM against the sources and return the
        exact scoring matrix layout.
    """).strip()

    response = client.chat.completions.create(
        model="llama-3.3-70b-versatile",
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user",   "content": user_message},
        ],
        temperature=0.0,
        max_tokens=1024,
    )

    state.llm_raw_response = response.choices[0].message.content
    print("  ✓ LLM response received.")
    return state


# ══════════════════════════════════════════════════════════════════════════════
# Node 7 — Output Parser
# ══════════════════════════════════════════════════════════════════════════════

def _extract(pattern: str, text: str, default: str = "") -> str:
    m = re.search(pattern, text, re.IGNORECASE | re.DOTALL)
    return m.group(1).strip() if m else default


def output_parser_node(state: FactCheckState) -> FactCheckState:
    print("\n[OutputParser] Parsing and validating LLM response…")
    raw = state.llm_raw_response

    truth_score_str      = _extract(r"TRUTH SCORE:\s*(\d+)",           raw, "0")
    confidence_index_str = _extract(r"CONFIDENCE INDEX:\s*([\d.]+)",   raw, "0.0")
    verdict_raw          = _extract(r"VERDICT:\s*([A-Z ]+)",           raw, "UNVERIFIABLE").strip()
    reasoning            = _extract(r"REASONING:\s*(.*?)(?=RELEVANT SOURCES:|RECOMMENDATION:|$)", raw, "N/A")
    sources_block        = _extract(r"RELEVANT SOURCES:\s*(.*?)(?=RECOMMENDATION:|$)", raw, "")
    recommendation       = _extract(r"RECOMMENDATION:\s*(.*?)$",       raw, "No recommendation.")

    verdict_map = {
        "SUPPORTED": "SUPPORTED", "CONTRADICTED": "CONTRADICTED",
        "PARTIALLY TRUE": "PARTIALLY TRUE", "PARTIALLY": "PARTIALLY TRUE",
        "UNVERIFIABLE": "UNVERIFIABLE",
    }
    verdict = verdict_map.get(verdict_raw.upper(), "UNVERIFIABLE")

    source_urls = [
        line.strip() for line in sources_block.splitlines()
        if line.strip().startswith("http")
    ]

    raw_dict = {
        "claim":               state.original_claim,
        "extracted_claims":    state.extracted_claims,
        "input_type":          state.input_type,
        "interpreted_claim":   state.interpreted_claim,
        "interpretation_note": state.interpretation_note,
        "verdict":             verdict,
        "truth_score":         int(truth_score_str),
        "confidence_index":    float(confidence_index_str),
        "reasoning":           reasoning.strip(),
        "relevant_sources":    source_urls,
        "recommendation":      recommendation.strip(),
        "status":              "OK",
    }

    try:
        state.result = FactCheckResult(**raw_dict)
        print(f"  ✓ Validated — Verdict: {state.result.verdict} | "
              f"Truth: {state.result.truth_score} | Confidence: {state.result.confidence_index}")
    except ValidationError as ve:
        print(f"  ✗ Pydantic validation FAILED: {ve}")
        raw_dict["truth_score"]      = max(0, min(100, int(truth_score_str or 0)))
        raw_dict["confidence_index"] = max(0.0, min(1.0, float(confidence_index_str or 0.0)))
        raw_dict["verdict"]          = "UNVERIFIABLE"
        raw_dict["status"]           = f"PARSE_ERROR: {ve}"
        state.result = FactCheckResult(**raw_dict)
        state.errors.append(f"OUTPUT_PARSER: {ve}")

    return state


# ══════════════════════════════════════════════════════════════════════════════
# Node 8 — Vector Storage  (HuggingFace embed → Supabase pgvector)
# ══════════════════════════════════════════════════════════════════════════════

# Module-level singletons — loaded once, reused across calls
_supabase_client: Optional[Client] = None


def _get_supabase_client() -> Client:
    global _supabase_client
    if _supabase_client is None:
        SUPABASE_URL = os.environ.get("SUPABASE_URL", "")
        DB_API_KEY   = os.environ.get("DB_API_KEY", "")
        if not SUPABASE_URL or not DB_API_KEY:
            raise ValueError("SUPABASE_URL and DB_API_KEY must both be set in environment.")
        _supabase_client = create_client(SUPABASE_URL, DB_API_KEY)
    return _supabase_client


# Maps Veritas verdicts onto the claims.status vocabulary used elsewhere.
_VERDICT_TO_STATUS = {
    "SUPPORTED":      "verified_true",
    "CONTRADICTED":   "verified_false",
    "PARTIALLY TRUE": "unverified",
    "UNVERIFIABLE":   "unverified",
}


def vector_storage_node(state: FactCheckState) -> FactCheckState:
    """
    Embeds the interpreted claim with HuggingFace (all-MiniLM-L6-v2, 384-dim)
    and writes to Supabase pgvector:

      claims — every fact-check, always
      scams  — only when verdict is CONTRADICTED or truth_score < 40
    """
    print("\n[VectorStorage] Embedding claim and writing to Supabase…")

    result = state.result
    if result is None:
        state.errors.append("VECTOR_STORAGE: No result object — skipping.")
        return state

    if not os.environ.get("SUPABASE_URL") or not os.environ.get("DB_API_KEY"):
        print("  · SUPABASE_URL / DB_API_KEY not set — skipping vector storage.")
        return state

    try:
        # ── 1. Embed claim_text (same probe string used by cache lookup) ───────
        text_to_embed = result.claim
        vector        = embed_one(text_to_embed)   # list[float], len=384
        print(f"  ✓ Embedded ({len(vector)}-dim): {text_to_embed[:60]}…")

        db = _get_supabase_client()

        # ── 2. Insert into claims (always) ────────────────────────────────────
        # id and created_at are auto-generated by the DB, so we omit them.
        page_flagged = state.flagged
        if not page_flagged and (
            result.verdict == "CONTRADICTED"
            or (result.truth_score is not None and result.truth_score < 40)
        ):
            page_flagged = True

        row: Dict[str, Any] = {
            "claim_text":       result.claim,
            "status":           _VERDICT_TO_STATUS.get(result.verdict, "unverified"),
            "verdict":          result.verdict,
            "truth_score":      result.truth_score,
            "confidence":       result.confidence_index,
            "sources":          sources_to_db(result.relevant_sources),
            "vector_embedding": vector,
        }
        if state.webpage_id:
            row["webpage_id"] = state.webpage_id

        # Cache payload columns — run claims_cache.sql in Supabase once.
        extended: Dict[str, Any] = {
            "interpreted_claim": result.interpreted_claim or result.claim,
            "reasoning":         result.reasoning,
            "recommendation":    result.recommendation,
            "flagged":           page_flagged,
            "input_type":        result.input_type or state.input_type,
        }
        if state.page_url:
            extended["page_url"] = state.page_url

        try:
            db.table("claims").insert({**row, **extended}).execute()
        except Exception as ext_err:
            print(f"  · Extended claims columns unavailable ({ext_err}) — inserting core fields only.")
            db.table("claims").insert(row).execute()
        print(f"  ✓ claims  ← verdict={result.verdict}  truth_score={result.truth_score}")

        # ── 3. Insert into scams (conditionally) ─────────────────────────────
        # Scoring guide (from SYSTEM_PROMPT): 0-39 = substantially false or worse.
        # Veritas has no scam_type field (it fact-checks rather than classifies),
        # so a CONTRADICTED civic claim is recorded as MISINFORMATION.
        # UNVERIFIABLE often has truth_score=0 — must not be treated as a scam narrative.
        is_scam_narrative = result.verdict == "CONTRADICTED" or (
            is_showable_verdict(result.verdict) and result.truth_score < 40
        )
        if is_scam_narrative:
            db.table("scams").insert({
                "scam_type":        "MISINFORMATION",
                "description":      result.reasoning,
                "confidence_score": result.confidence_index,
                "vector_embedding": vector,
            }).execute()
            print(f"  ✓ scams   ← truth_score={result.truth_score}  (flagged as scam narrative)")
        else:
            print(f"  · scams   ← skipped (verdict={result.verdict}, score={result.truth_score})")

    except Exception as e:
        state.errors.append(f"VECTOR_STORAGE: {e}")
        print(f"  ✗ Vector storage failed: {e}")

    return state


# ══════════════════════════════════════════════════════════════════════════════
# Build the LangGraph
# ══════════════════════════════════════════════════════════════════════════════

_veritas_graph = None


def build_graph() -> Any:
    global _veritas_graph
    if _veritas_graph is not None:
        return _veritas_graph

    from agent_runtime import should_print_graph

    builder = StateGraph(FactCheckState)

    builder.add_node("claims_cache_lookup", claims_cache_lookup_node)
    builder.add_node("claim_extractor",     claim_extractor_node)
    builder.add_node("main_agent",          main_agent_node)
    builder.add_node("claim_interpreter",   claim_interpreter_node)
    builder.add_node("cna_worker",          cna_worker_node)
    builder.add_node("tavily_worker",           tavily_worker_node)
    builder.add_node("internet_search_worker", internet_search_worker_node)
    builder.add_node("collator",                collator_node)
    builder.add_node("broad_search_worker", broad_search_worker_node)
    builder.add_node("llm_node",            llm_node)
    builder.add_node("output_parser",       output_parser_node)
    builder.add_node("vector_storage",      vector_storage_node)

    builder.add_edge(START,                 "claims_cache_lookup")
    builder.add_conditional_edges(
        "claims_cache_lookup",
        route_after_cache_lookup,
        {"claim_extractor": "claim_extractor", "end": END},
    )
    builder.add_edge("claim_extractor",     "main_agent")
    builder.add_edge("main_agent",          "claim_interpreter")
    builder.add_edge("claim_interpreter",   "cna_worker")
    builder.add_edge("cna_worker",              "tavily_worker")
    builder.add_edge("tavily_worker",           "internet_search_worker")
    builder.add_edge("internet_search_worker",  "collator")

    builder.add_conditional_edges(
        "collator",
        route_after_collator,
        {"llm_node": "llm_node", "broad_search_worker": "broad_search_worker"},
    )

    builder.add_edge("broad_search_worker", "llm_node")
    builder.add_edge("llm_node",            "output_parser")
    builder.add_edge("output_parser",       "vector_storage")
    builder.add_edge("vector_storage",       END)

    graph = builder.compile()

    if should_print_graph():
        try:
            print("\n" + "="*20 + " MERMAID GRAPH " + "="*20)
            print(graph.get_graph().draw_mermaid())
            print("="*55 + "\n")
        except Exception:
            pass

    _veritas_graph = graph
    return _veritas_graph


def get_veritas_graph() -> Any:
    return build_graph()


# ══════════════════════════════════════════════════════════════════════════════
# Public API
# ══════════════════════════════════════════════════════════════════════════════

def run_factcheck(
    raw_input: str,
    *,
    page_url: str = "",
    webpage_id: Optional[str] = None,
    flagged: bool = False,
) -> Dict[str, Any]:
    """
    Entry point. Accepts any unstructured text — a WhatsApp forward, a social
    media post, a news snippet, or a plain claim sentence. The claim_extractor
    node handles framing before the rest of the pipeline runs.
    """
    graph         = build_graph()
    initial_state = FactCheckState(
        raw_input=raw_input,
        page_url=(page_url or "").strip(),
        webpage_id=str(webpage_id) if webpage_id else "",
        flagged=bool(flagged),
    )
    final_state   = graph.invoke(initial_state)

    if isinstance(final_state, dict):
        result = final_state.get("result") or {}
        errors = final_state.get("errors", [])
    else:
        result = final_state.result
        errors = final_state.errors

    if errors:
        print(f"\n  ⚠  Pipeline errors: {errors}")

    if not result:
        return {}
    return result if isinstance(result, dict) else result.model_dump()


# ══════════════════════════════════════════════════════════════════════════════
# CLI entry-point
# ══════════════════════════════════════════════════════════════════════════════

if __name__ == "__main__":
    for key in ["GROQ_API_KEY", "TAVILY_API_KEY"]:
        if not os.environ.get(key):
            print(f"[!] Missing environment variable: {key}")
            exit(1)

    # Mix of plain claims AND raw unstructured text to exercise the extractor
    INPUTS = [
        # Plain claim (single sentence — extractor passes through cleanly)
        "The Sky is Blue",

        # WhatsApp-style forward with multiple embedded claims
        (
            "⚠️ URGENT please share!! My friend just told me that starting next month "
            "ALL Singaporeans above 50 will automatically get $600 cash from the government "
            "because of the GST increase. Also CPF interest rate is going up to 6% lah. "
            "Forward to your family before they miss out!!!"
        ),

        # News snippet with a headline + body mix
        (
            "CNA BREAKING — A 6.8 magnitude earthquake struck offshore Singapore early "
            "this morning, causing several Orchard Road buildings to be evacuated. MRT "
            "services on the North-South Line have been suspended until further notice "
            "as a precautionary measure. MOH has activated emergency protocols."
        ),

        # Plain factual claim
        "CPF is giving out special payouts of $5000 to all Singaporeans",
    ]

    for raw_input in INPUTS:
        print(f"\n{'━'*65}")
        output = run_factcheck(raw_input)
        print(f"\n{'─'*65}")
        print("FINAL RESULT")
        print(f"{'─'*65}")
        print(f"  Input type:   {output.get('input_type','')}")
        print(f"  All claims:   {output.get('extracted_claims','')}")
        print(f"  Claim:        {output.get('claim','')}")
        print(f"  Interpreted:  {output.get('interpreted_claim','')}")
        print(f"  Note:         {output.get('interpretation_note','')}")
        print(f"  Verdict:      {output.get('verdict','')}")
        print(f"  Truth Score:  {output.get('truth_score','')}")
        print(f"  Confidence:   {output.get('confidence_index','')}")
        print(f"  Reasoning:\n{output.get('reasoning','')}")
        print(f"  Sources:      {output.get('relevant_sources','')}")
        print(f"  Recommend:    {output.get('recommendation','')}")
        print(f"  Status:       {output.get('status','')}")
        print(f"{'━'*65}\n")