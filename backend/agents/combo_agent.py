"""
combo_agent.py — Inference Combination Agent
════════════════════════════════════════════════════════════════════════════

Fuses the two independent KampongWatch analysers into ONE verdict for a single
website / message:

    • Aegis   (aegis_agent.scan_image)   — scam detection on a screenshot,
                                           now also surfaces the *relevant*
                                           embedded images (logos / avatars /
                                           QR codes) it classified.
    • Veritas (veritas_agent.run_factcheck) — fact-check of a claim / page text
                                           against official Singapore sources.

What it produces
----------------
1. Each analyser's result is normalised onto a single **0-100 trust scale**
   (100 = trustworthy, 0 = dangerous).
2. The two are averaged into one **overall trust score** for the site.
3. A short, plain-English **summary** explains *why* the scores came out the
   way they did (LLM-written when GROQ_API_KEY is set, heuristic otherwise).
4. Everything is packed into a compact JSON payload whose top-level shape
   matches the Chrome extension's verdict contract
   (`tier` / `title` / `confidence` / `subject` / `reasons`), so the popup can
   print it directly — plus a `components` block and the relevant images.

Run it
------
    python combo_agent.py --url https://example.com \
        --image sample_data/image.png \
        --claim "CPF is giving $5000 to all Singaporeans"

Any of --image / --claim may be omitted; whichever analyser has no input is
simply skipped and the average uses the remaining one.
"""

from __future__ import annotations

import argparse
import json
import os
import textwrap
from typing import Any, Dict, List, Optional

# ── Sibling agents ──────────────────────────────────────────────────────────
try:
    from aegis_agent import scan_image
except Exception:  # pragma: no cover - import-time only
    scan_image = None  # type: ignore

try:
    from veritas_agent import run_factcheck
except Exception:  # pragma: no cover
    run_factcheck = None  # type: ignore


GROQ_MODEL = "llama-3.3-70b-versatile"


# ══════════════════════════════════════════════════════════════════════════════
# Score normalisation — everything onto a 0-100 "trust" scale (100 = safe)
# ══════════════════════════════════════════════════════════════════════════════

def aegis_trust_score(analysis: Optional[Dict[str, Any]]) -> Optional[int]:
    """
    Aegis reports `is_scam` plus a 0-1 `confidence` *in that verdict*. Fold it
    onto the shared trust scale:

      • is_scam=True  → high scam-confidence means LOW trust:  (1 - conf) * 100
      • is_scam=False → high "it's fine" confidence means HIGH trust, with a
        50-point floor so a low-confidence "not a scam" never looks dangerous:
        50 + conf * 50
    """
    if not analysis:
        return None
    conf = float(analysis.get("confidence", 0.5) or 0.0)
    conf = max(0.0, min(1.0, conf))
    if analysis.get("is_scam"):
        return round((1.0 - conf) * 100)
    return round(50 + conf * 50)


def veritas_trust_score(result: Optional[Dict[str, Any]]) -> Optional[int]:
    """Veritas `truth_score` is already a 0-100 trust value (100 = supported)."""
    if not result:
        return None
    try:
        return max(0, min(100, int(result.get("truth_score", 0))))
    except (TypeError, ValueError):
        return None


def band_for(score: int) -> Dict[str, str]:
    """Map an overall trust score onto the extension's tier vocabulary."""
    if score < 40:
        return {"tier": "scam", "title": "LIKELY SCAM"}
    if score < 70:
        return {"tier": "warn", "title": "SUSPICIOUS"}
    return {"tier": "safe", "title": "LOOKS SAFE"}


# ══════════════════════════════════════════════════════════════════════════════
# Reasoning summariser
# ══════════════════════════════════════════════════════════════════════════════

COMBO_SYSTEM = textwrap.dedent("""
    You are the KampongWatch combination analyst. Two engines have already run:
    Aegis (screenshot scam detection) and Veritas (fact-check vs official
    Singapore sources). You are GIVEN their findings and a computed overall
    trust score (0 = dangerous, 100 = trustworthy).

    Write a single tight paragraph (2-4 sentences, plain neutral English) that
    explains to an everyday user WHY the site landed at that score. Reference
    the concrete signals you were given (scam type, red flags, fact-check
    verdict, sources, relevant images). Do NOT invent facts beyond what you are
    given. End with one clear action ("Safe to proceed" / "Be careful" /
    "Do not engage / do not pay").
""").strip()


def _heuristic_summary(overall: int, aegis: Optional[Dict], veritas: Optional[Dict]) -> str:
    """Deterministic fallback used when no LLM is available."""
    parts: List[str] = []
    if aegis:
        a = aegis
        if a.get("is_scam"):
            parts.append(
                f"Aegis flagged the screenshot as a likely "
                f"{str(a.get('scam_type', 'scam')).replace('_', ' ').lower()} "
                f"({round(float(a.get('confidence', 0)) * 100)}% confidence)."
            )
        else:
            parts.append("Aegis found no clear scam pattern in the screenshot.")
    if veritas:
        v = veritas
        parts.append(
            f"Veritas rated the claim {v.get('verdict', 'UNVERIFIABLE')} "
            f"(truth score {v.get('truth_score', 0)}/100)."
        )
    if overall < 40:
        parts.append("Overall this looks dangerous — do not engage or pay.")
    elif overall < 70:
        parts.append("Overall it's suspicious — be careful and verify first.")
    else:
        parts.append("Overall it looks safe to proceed, but stay alert.")
    return " ".join(parts)


def summarise_reasoning(
    overall: int,
    aegis: Optional[Dict[str, Any]],
    veritas: Optional[Dict[str, Any]],
) -> str:
    """LLM-written explanation of the combined verdict; heuristic fallback."""
    api_key = os.environ.get("GROQ_API_KEY")
    if not api_key:
        return _heuristic_summary(overall, aegis, veritas)

    try:
        from groq import Groq

        facts = {
            "overall_trust_score": overall,
            "aegis": None if not aegis else {
                "is_scam": aegis.get("is_scam"),
                "scam_type": aegis.get("scam_type"),
                "confidence": aegis.get("confidence"),
                "summary_reasoning": aegis.get("summary_reasoning"),
                "red_flags": aegis.get("red_flags", []),
            },
            "veritas": None if not veritas else {
                "verdict": veritas.get("verdict"),
                "truth_score": veritas.get("truth_score"),
                "reasoning": veritas.get("reasoning"),
                "relevant_sources": veritas.get("relevant_sources", []),
                "recommendation": veritas.get("recommendation"),
            },
        }
        client = Groq(api_key=api_key)
        resp = client.chat.completions.create(
            model=GROQ_MODEL,
            messages=[
                {"role": "system", "content": COMBO_SYSTEM},
                {"role": "user", "content": json.dumps(facts, ensure_ascii=False)},
            ],
            temperature=0.2,
            max_tokens=320,
        )
        text = (resp.choices[0].message.content or "").strip()
        return text or _heuristic_summary(overall, aegis, veritas)
    except Exception as e:  # any API hiccup → never block the verdict
        return _heuristic_summary(overall, aegis, veritas) + f"  (summary fallback: {type(e).__name__})"


# ══════════════════════════════════════════════════════════════════════════════
# Core combination
# ══════════════════════════════════════════════════════════════════════════════

def combine(
    url: str = "",
    aegis_result: Optional[Dict[str, Any]] = None,
    veritas_result: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Fuse pre-computed Aegis + Veritas results into one payload. Use this when
    you already have both engines' output (e.g. inside the FastAPI server);
    use `run_combo` to actually invoke the engines from files/text.
    """
    analysis = (aegis_result or {}).get("scam_analysis") if aegis_result else None
    relevant_images = (aegis_result or {}).get("relevant_images", []) if aegis_result else []

    a_score = aegis_trust_score(analysis)
    v_score = veritas_trust_score(veritas_result)

    component_scores = [s for s in (a_score, v_score) if s is not None]
    overall = round(sum(component_scores) / len(component_scores)) if component_scores else 50

    band = band_for(overall)

    # Combined red-flag / note bullets for the extension's reasons list.
    reasons: List[str] = []
    if analysis:
        for f in analysis.get("red_flags", [])[:5]:
            reasons.append(f"Aegis: {f}")
    if veritas_result and veritas_result.get("reasoning"):
        reasons.append(
            f"Veritas: {veritas_result.get('verdict', 'UNVERIFIABLE')} — "
            f"{veritas_result['reasoning'][:160]}"
        )
    for ri in relevant_images:
        if ri.get("label") in ("BRAND_LOGO", "QR_CODE"):
            reasons.append(
                f"Image: {ri['label'].replace('_', ' ').lower()} detected "
                f"({ri.get('reason', '')})"
            )
    if not reasons:
        reasons.append("No strong scam or misinformation signals were found.")

    summary = summarise_reasoning(overall, analysis, veritas_result)

    if veritas_result and veritas_result.get("recommendation"):
        recommendation = veritas_result["recommendation"]
    elif analysis and analysis.get("is_scam"):
        recommendation = "Do not reply, click links, or transfer money."
    else:
        recommendation = "Looks clear, but verify on official channels before acting."

    return {
        # ── Extension verdict contract (top-level, printable as-is) ──
        "subject": url or "(combined check)",
        "tier": band["tier"],
        "title": band["title"],
        "overall_score": overall,
        "confidence": round(overall / 100, 2),
        "summary": summary,
        "recommendation": recommendation,
        "reasons": reasons,
        "relevant_images": relevant_images,

        # ── Per-engine breakdown ──
        "components": {
            "aegis": {
                "ran": analysis is not None,
                "trust_score": a_score,
                "is_scam": analysis.get("is_scam") if analysis else None,
                "scam_type": analysis.get("scam_type") if analysis else None,
                "confidence": analysis.get("confidence") if analysis else None,
                "reasoning": analysis.get("summary_reasoning") if analysis else None,
                "red_flags": analysis.get("red_flags", []) if analysis else [],
                "relevant_image_count": len(relevant_images),
            },
            "veritas": {
                "ran": veritas_result is not None,
                "trust_score": v_score,
                "verdict": (veritas_result or {}).get("verdict"),
                "confidence_index": (veritas_result or {}).get("confidence_index"),
                "reasoning": (veritas_result or {}).get("reasoning"),
                "sources": (veritas_result or {}).get("relevant_sources", []),
            },
        },
    }


def run_combo(
    url: str = "",
    screenshot_path: Optional[str] = None,
    claim_text: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Top-level entry point. Runs whichever engines have input, then combines.
    `screenshot_path` → Aegis; `claim_text` → Veritas.
    """
    aegis_result: Optional[Dict[str, Any]] = None
    veritas_result: Optional[Dict[str, Any]] = None

    if screenshot_path:
        if scan_image is None:
            print("  [combo] Aegis unavailable (import failed) — skipping screenshot.")
        else:
            print(f"  [combo] Running Aegis on {screenshot_path} …")
            aegis_result = scan_image(screenshot_path)

    if claim_text:
        if run_factcheck is None:
            print("  [combo] Veritas unavailable (import failed) — skipping claim.")
        else:
            print("  [combo] Running Veritas on claim …")
            veritas_result = run_factcheck(claim_text)

    if aegis_result is None and veritas_result is None:
        raise ValueError("Nothing to combine — provide --image and/or --claim.")

    return combine(url=url, aegis_result=aegis_result, veritas_result=veritas_result)


# ══════════════════════════════════════════════════════════════════════════════
# Printable report
# ══════════════════════════════════════════════════════════════════════════════

def render_report(payload: Dict[str, Any]) -> str:
    """Human-readable rendering of the combined payload for the CLI."""
    c = payload["components"]
    lines: List[str] = []
    lines.append("─" * 60)
    lines.append(f"  COMBINED VERDICT — {payload['title']}  ({payload['tier'].upper()})")
    lines.append("─" * 60)
    lines.append(f"  Subject:        {payload['subject']}")
    lines.append(f"  OVERALL TRUST:  {payload['overall_score']}/100")

    a, v = c["aegis"], c["veritas"]
    if a["ran"]:
        lines.append(f"    • Aegis:      {a['trust_score']}/100  "
                     f"(is_scam={a['is_scam']}, type={a['scam_type']})")
    else:
        lines.append("    • Aegis:      not run (no screenshot)")
    if v["ran"]:
        lines.append(f"    • Veritas:    {v['trust_score']}/100  (verdict={v['verdict']})")
    else:
        lines.append("    • Veritas:    not run (no claim)")

    lines.append("")
    lines.append("  WHY:")
    for chunk in textwrap.wrap(payload["summary"], width=56):
        lines.append(f"    {chunk}")

    if payload["reasons"]:
        lines.append("")
        lines.append("  SIGNALS:")
        for r in payload["reasons"]:
            lines.append(f"    • {r}")

    if payload["relevant_images"]:
        lines.append("")
        lines.append(f"  RELEVANT IMAGES ({len(payload['relevant_images'])}):")
        for ri in payload["relevant_images"]:
            lines.append(f"    • {ri['label']} — {ri.get('reason', '')}")

    lines.append("")
    lines.append(f"  RECOMMENDATION: {payload['recommendation']}")
    lines.append("─" * 60)
    return "\n".join(lines)


# ══════════════════════════════════════════════════════════════════════════════
# CLI
# ══════════════════════════════════════════════════════════════════════════════

def main() -> None:
    parser = argparse.ArgumentParser(description="KampongWatch inference combination agent")
    parser.add_argument("--url", default="", help="Website / subject being checked")
    parser.add_argument("--image", default=None, help="Path to a screenshot for Aegis")
    parser.add_argument("--claim", default=None, help="Claim / page text for Veritas")
    parser.add_argument("--json", action="store_true", help="Print the raw JSON payload only")
    args = parser.parse_args()

    if not args.image and not args.claim:
        parser.error("provide at least one of --image or --claim")

    payload = run_combo(url=args.url, screenshot_path=args.image, claim_text=args.claim)

    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print("\n" + render_report(payload))
        print("\n  Chrome-extension payload (JSON):")
        # Trim image data URIs in the echoed JSON so the console stays readable.
        compact = json.loads(json.dumps(payload))
        for ri in compact.get("relevant_images", []):
            if ri.get("image_data_uri"):
                ri["image_data_uri"] = f"<{len(ri['image_data_uri'])} chars>"
        print(json.dumps(compact, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
