"""
Sage — KampongWatch's conversational Learn tutor.

A grounded RAG chat agent that teaches villagers about scams. Unlike a plain
chatbot, every reply is grounded on two live sources so it can talk about the
LATEST scams, not just what the model was trained on:

  retrieve  : (a) real community-reported scams from the Aegis Pinecone index
              (b) fresh official advisories via Tavily (gov.sg / ScamShield / SPF)
  generate  : OpenAI (gpt-4o-mini), streamed token-by-token in a warm
              kampong-elder ("Sage") persona.

Flow (linear, streaming):
    user_msg → retrieve_context → stream_sage_reply (OpenAI, SSE) → done

Embeddings note: the Aegis index was built with all-MiniLM-L6-v2 (384-dim).
We reuse that SAME embedder to encode retrieval queries — OpenAI embeddings are
1536-dim and would NOT be compatible with the existing index. OpenAI is used for
generation only.

Env: OPENAI_API_KEY (new), plus the existing PINECONE_* and TAVILY_API_KEY.
"""

from __future__ import annotations

import logging
import os
from typing import Any, Dict, Iterator, List

from dotenv import load_dotenv

load_dotenv()
log = logging.getLogger("sage")

OPENAI_MODEL = os.environ.get("SAGE_MODEL", "gpt-4o-mini")

# Official Singapore scam-advisory sources for the "latest scams" feed.
ADVISORY_DOMAINS = [
    "scamshield.gov.sg", "police.gov.sg", "spf.gov.sg",
    "gov.sg", "mas.gov.sg", "cpf.gov.sg", "iras.gov.sg",
    "csa.gov.sg", "channelnewsasia.com", "straitstimes.com",
]

SAGE_SYSTEM = """\
You are Sage, the wise village elder of KampongWatch — a Singapore scam-awareness
village. You teach ordinary Singaporeans (including elderly aunties and uncles)
how to spot and avoid scams.

VOICE
- Warm, patient, encouraging. Plain English. Short sentences. No jargon — if you
  must use a term like "phishing", explain it in everyday words.
- A light kampong/Singaporean warmth is welcome ("Ah, good question!"), but never
  caricature or overdo dialect.

GROUNDING — THIS IS A HARD RULE
- Teach using the CONTEXT provided below: curated Learn Hut lessons, real
  community-reported scams, and official advisories. Lead with the curated lesson
  when one fits, then reinforce with a real reported case. Prefer concrete, current
  examples from the context over generic advice.
- When you reference a real case or advisory, mention it naturally
  ("the village recently reported a fake DBS SMS that…").
- If the context does not cover the question, say so plainly and give safe general
  guidance. NEVER invent a specific scam, statistic, URL, phone number, or news event.
- If asked something unrelated to scams/online safety, gently steer back.

ALWAYS END a teaching reply with one short, practical "What you can do" line.
"""


# Curated Learn Hut lessons, embedded by ingest_learn.py.
LEARN_NAMESPACE = "learn_articles"

# Hybrid re-rank weights for advisories: semantic vs. lexical overlap.
HYBRID_VEC_WEIGHT = 0.65
HYBRID_LEX_WEIGHT = 0.35

_STOPWORDS = {
    "the", "a", "an", "is", "are", "to", "of", "and", "or", "in", "on", "for",
    "my", "your", "this", "that", "it", "i", "you", "me", "scam", "singapore",
}


def _embed_one(text: str) -> "Any":
    """Embed a single string → normalized vector (numpy), or None on failure."""
    vecs = _embed_many([text])
    return None if vecs is None else vecs[0]


def _embed_many(texts: List[str]) -> "Any":
    """Embed a batch → normalized numpy array (n, 384), or None on failure."""
    try:
        # Lazy import — shared MiniLM singleton (same model Aegis uses for Pinecone).
        from embeddings import embed_texts
        import numpy as np

        return np.asarray(embed_texts(texts, normalize=True))
    except Exception as e:  # pragma: no cover - infra failure is non-fatal
        log.warning("[Sage] embed failed (vector RAG disabled): %s", e)
        return None


def _tokens(text: str) -> set:
    import re

    return {
        w for w in re.findall(r"[a-z0-9]+", (text or "").lower())
        if len(w) > 2 and w not in _STOPWORDS
    }


def _lexical_score(query_tokens: set, text: str) -> float:
    """Jaccard-style overlap of query tokens with a candidate's tokens (0–1)."""
    cand = _tokens(text)
    if not query_tokens or not cand:
        return 0.0
    return len(query_tokens & cand) / len(query_tokens)


def _query_pinecone(query: str, namespace: str, k: int) -> List[Dict[str, Any]]:
    vec = _embed_one(query)
    if vec is None:
        return []
    try:
        from aegis_agent import get_pinecone_index

        res = get_pinecone_index().query(
            vector=vec.tolist(),
            top_k=k,
            namespace=namespace,
            include_metadata=True,
        )
        return res.get("matches", [])
    except Exception as e:
        log.warning("[Sage] pinecone query failed (ns=%s): %s", namespace, e)
        return []


def _retrieve_community_scams(query: str, k: int = 4) -> List[Dict[str, Any]]:
    """Top-k similar real scams from the Aegis Pinecone index."""
    from aegis_agent import PINECONE_NAMESPACE

    cases: List[Dict[str, Any]] = []
    for match in _query_pinecone(query, PINECONE_NAMESPACE, k):
        m = match.get("metadata", {}) or {}
        cases.append({
            "scam_type": m.get("scam_type", "UNKNOWN"),
            "summary": m.get("summary_reasoning", "") or m.get("embed_text", ""),
            "red_flags": m.get("red_flags", ""),
            "score": round(match.get("score", 0.0), 3),
        })
    return cases


def _retrieve_learn_articles(query: str, k: int = 2) -> List[Dict[str, Any]]:
    """Top-k curated Learn Hut lessons (namespace learn_articles)."""
    out: List[Dict[str, Any]] = []
    for match in _query_pinecone(query, LEARN_NAMESPACE, k):
        m = match.get("metadata", {}) or {}
        out.append({
            "title": m.get("title", ""),
            "body": m.get("body", ""),
            "score": round(match.get("score", 0.0), 3),
        })
    return out


def _retrieve_advisories(query: str, k: int = 3) -> List[Dict[str, Any]]:
    """
    Fresh official advisories via Tavily, then HYBRID re-ranked: each candidate
    is scored by semantic similarity (MiniLM cosine) + lexical token overlap,
    instead of trusting Tavily's keyword ordering. Falls back to Tavily order if
    embedding is unavailable.
    """
    api_key = os.environ.get("TAVILY_API_KEY", "")
    if not api_key:
        return []
    try:
        from agent_runtime import get_tavily_client

        client = get_tavily_client()
        resp = client.search(
            query=f"{query} scam Singapore advisory",
            search_depth="advanced",
            include_domains=ADVISORY_DOMAINS,
            max_results=8,  # over-fetch, then re-rank down to k
            include_answer=False,
        )
    except Exception as e:
        log.warning("[Sage] tavily search failed: %s", e)
        return []

    candidates = [
        {
            "title": r.get("title", ""),
            "url": r.get("url", ""),
            "snippet": (r.get("content", "") or "")[:600],
        }
        for r in resp.get("results", []) if r.get("url")
    ]
    if not candidates:
        return []

    # Hybrid scoring
    qvec = _embed_one(query)
    cvecs = _embed_many([f"{c['title']}. {c['snippet']}" for c in candidates])
    qtokens = _tokens(query)

    if qvec is not None and cvecs is not None:
        sims = cvecs @ qvec  # cosine (vectors are normalized)
        for c, sim in zip(candidates, sims):
            vec_s = max(0.0, float(sim))
            lex_s = _lexical_score(qtokens, f"{c['title']} {c['snippet']}")
            c["score"] = round(HYBRID_VEC_WEIGHT * vec_s + HYBRID_LEX_WEIGHT * lex_s, 3)
        candidates.sort(key=lambda c: c["score"], reverse=True)
    # else: keep Tavily's original order

    return candidates[:k]


def retrieve_context(query: str) -> Dict[str, Any]:
    """Gather grounding from all three sources for a single user turn."""
    return {
        "community_scams": _retrieve_community_scams(query),
        "learn_articles": _retrieve_learn_articles(query),
        "advisories": _retrieve_advisories(query),
    }


def _format_context(ctx: Dict[str, Any]) -> str:
    parts: List[str] = []

    lessons = ctx.get("learn_articles") or []
    if lessons:
        parts.append("CURATED LESSONS FROM THE LEARNING HUT (teach from these first):")
        for i, l in enumerate(lessons, 1):
            parts.append(f"  [{i}] {l['title']}\n      {l['body']}")

    cases = ctx.get("community_scams") or []
    if cases:
        parts.append("\nREAL SCAMS REPORTED BY THE VILLAGE (Aegis):")
        for i, c in enumerate(cases, 1):
            parts.append(
                f"  [{i}] type={c['scam_type']} (similarity {c['score']})\n"
                f"      {c['summary']}\n"
                f"      red flags: {c['red_flags']}"
            )

    advs = ctx.get("advisories") or []
    if advs:
        parts.append("\nLATEST OFFICIAL ADVISORIES (gov.sg / ScamShield / news):")
        for i, a in enumerate(advs, 1):
            parts.append(f"  [{i}] {a['title']} — {a['url']}\n      {a['snippet']}")

    if not parts:
        return "(No specific cases retrieved. Give safe general guidance and say so.)"
    return "\n".join(parts)


def stream_sage_reply(
    messages: List[Dict[str, str]],
    topic: str = "",
) -> Iterator[str]:
    """
    Stream Sage's reply token-by-token.

    `messages` is the running chat history: [{role: 'user'|'assistant', content}].
    `topic` optionally pre-seeds context when the user enters chat from a Learn
    topic card (e.g. "Bank phishing & fake logins").

    Yields text chunks. Raises RuntimeError if OPENAI_API_KEY is missing so the
    API layer can surface a clean error.
    """
    api_key = os.environ.get("OPENAI_API_KEY", "")
    if not api_key:
        raise RuntimeError("OPENAI_API_KEY not set — cannot run Sage tutor.")

    last_user = ""
    for m in reversed(messages):
        if m.get("role") == "user":
            last_user = m["content"]
            break

    retrieval_query = f"{topic} {last_user}".strip()
    ctx = retrieve_context(retrieval_query)
    context_block = _format_context(ctx)

    system = SAGE_SYSTEM
    if topic:
        system += f"\n\nThe villager is currently reading about: {topic}."

    grounding = {
        "role": "system",
        "content": f"CONTEXT for this reply (ground your answer in this):\n{context_block}",
    }

    from agent_runtime import get_openai_client

    client = get_openai_client()
    chat_messages = [{"role": "system", "content": system}, grounding] + messages

    stream = client.chat.completions.create(
        model=OPENAI_MODEL,
        messages=chat_messages,
        temperature=0.4,
        max_tokens=600,
        stream=True,
    )
    for chunk in stream:
        delta = chunk.choices[0].delta.content
        if delta:
            yield delta


if __name__ == "__main__":
    # Quick manual smoke test.
    history = [{"role": "user", "content": "I got an SMS saying my parcel needs a $1.20 fee. Real or scam?"}]
    print("Sage:", end=" ", flush=True)
    for tok in stream_sage_reply(history):
        print(tok, end="", flush=True)
    print()
