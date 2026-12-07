"""
Shared rules for coordinating Aegis scam scans with Veritas fact-checks.
"""

from __future__ import annotations

import re
from typing import Optional, Tuple
from urllib.parse import urlparse

# Aegis tier + confidence at or above this → skip Veritas (untrusted source).
SCAM_SKIP_CONFIDENCE = 0.65

_CHALLENGE_PAGE = re.compile(
    r"please wait|just a moment|checking your browser|verify you are human|"
    r"verification required|enable javascript|cloudflare|access denied|"
    r"one more step|security check|are you a robot|bot detection|"
    r"ddos protection|ray id",
    re.I,
)

_BOILERPLATE_TITLE = re.compile(
    r"^(please wait|just a moment|loading|redirecting|attention required|"
    r"security check|verify|verification)",
    re.I,
)

_TRUSTED_HOST_SUFFIXES = (
    ".gov.sg",
    ".edu.sg",
    "reddit.com",
    "google.com",
    "youtube.com",
    "facebook.com",
    "instagram.com",
    "wikipedia.org",
    "github.com",
    "stackoverflow.com",
    "amazon.com",
    "apple.com",
    "microsoft.com",
    "linkedin.com",
    "twitter.com",
    "x.com",
)


def hostname_of(url: str) -> str:
    try:
        return (urlparse(url).hostname or "").lower()
    except Exception:
        return ""


def is_trusted_hostname(url: str) -> bool:
    host = hostname_of(url)
    if not host:
        return False
    return any(host == suffix.lstrip(".") or host.endswith(suffix) for suffix in _TRUSTED_HOST_SUFFIXES)


def is_challenge_or_thin_page(title: str = "", text: str = "") -> bool:
    body = (text or "").strip()
    if len(body) >= 220:
        return False
    combined = f"{title} {body}".strip()
    if not combined:
        return True
    if _CHALLENGE_PAGE.search(combined):
        return True
    return len(body) < 60


def should_skip_veritas(*, tier: str, confidence: float) -> bool:
    return tier == "scam" and float(confidence or 0) >= SCAM_SKIP_CONFIDENCE


def veritas_skip_reason(*, tier: str, title: str = "") -> str:
    if tier == "scam":
        return (
            "This page was flagged as a likely scam. Claims on untrusted pages "
            "cannot be verified reliably, so Veritas fact-check was skipped."
        )
    return "Fact-check was skipped for this page."


def veritas_skip_tuple(*, tier: str, confidence: float) -> Tuple[bool, Optional[str]]:
    if should_skip_veritas(tier=tier, confidence=confidence):
        return True, veritas_skip_reason(tier=tier)
    return False, None


def aegis_page_scan_context(url: str) -> str:
    host = hostname_of(url) or "unknown"
    trusted = is_trusted_hostname(url)
    lines = [
        "PAGE SCAN CONTEXT (read before classifying):",
        f"- Hostname: {host}",
        "- This is a live webpage fetch, not a private chat or SMS screenshot.",
        (
            "- Anti-bot / CAPTCHA / \"please wait\" interstitials on major sites "
            "(reddit.com, google.com, gov.sg, etc.) are NOT phishing by themselves."
        ),
        (
            "- PHISHING requires credential-harvesting or impersonation on deceptive "
            "domains (look-alike URLs, throwaway TLDs, fake bank/government login)."
        ),
        (
            "- If the only signals are a bot-check interstitial on a well-known hostname, "
            "prefer NOT_SCAM or UNKNOWN — not PHISHING."
        ),
    ]
    if trusted:
        lines.append(
            f"- «{host}» is a well-known legitimate hostname — require strong "
            "impersonation/deceptive-domain evidence before flagging PHISHING."
        )
    return "\n".join(lines)


def is_low_value_claim(claim: str, title: str = "") -> bool:
    c = (claim or "").strip()
    if not c:
        return True
    if title and c.lower() == title.strip().lower():
        if _BOILERPLATE_TITLE.search(c) or _CHALLENGE_PAGE.search(c):
            return True
    if _BOILERPLATE_TITLE.match(c):
        return True
    if _CHALLENGE_PAGE.search(c) and len(c) < 120:
        return True
    return False
