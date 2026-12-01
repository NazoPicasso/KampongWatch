"""
Embed the curated Learn Hut lessons into Pinecone so the Sage tutor can ground
on them (namespace "learn_articles", same aegis-scam-index, same MiniLM 384-dim).

Idempotent: each lesson uses a deterministic id (learn-<topic_id>), so re-running
just overwrites. Run once after editing learn_content.py:

    agents-venv/bin/python ingest_learn.py
"""

from __future__ import annotations

from aegis_agent import get_pinecone_index
from embeddings import embed_texts
from learn_content import LEARN_TOPICS

LEARN_NAMESPACE = "learn_articles"


def ingest() -> int:
    index = get_pinecone_index()
    embed_texts_list = [f"{t['title']}. {t['body']}" for t in LEARN_TOPICS]
    vectors_list = embed_texts(embed_texts_list, normalize=True)

    vectors = []
    for t, vec in zip(LEARN_TOPICS, vectors_list):
        vectors.append({
            "id": f"learn-{t['id']}",
            "values": vec,
            "metadata": {
                "source": "learn_hut",
                "topic_id": t["id"],
                "title": t["title"],
                "icon": t["icon"],
                "level": t["level"],
                "body": t["body"][:1000],  # Pinecone metadata value limit
            },
        })

    index.upsert(vectors=vectors, namespace=LEARN_NAMESPACE)
    return len(vectors)


if __name__ == "__main__":
    n = ingest()
    print(f"✓ Upserted {n} Learn lesson(s) to namespace '{LEARN_NAMESPACE}'.")
