"""
Fetch a public webpage and extract visible text for Veritas fact-checking.
"""

from __future__ import annotations

import ipaddress
import os
import re
import socket
from typing import Any, Dict, Optional
from urllib.parse import urlparse

import requests
from bs4 import BeautifulSoup

from scan_policy import is_challenge_or_thin_page

MAX_PAGE_CHARS = 20_000
FETCH_TIMEOUT = 15
USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/122.0.0.0 Safari/537.36"
)

_SESSION = requests.Session()
_SESSION.headers.update({
    "User-Agent": USER_AGENT,
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-SG,en;q=0.9",
})


def _normalize_url(url: str) -> str:
    raw = (url or "").strip()
    if not raw:
        return ""
    if not raw.startswith(("http://", "https://")):
        raw = f"https://{raw}"
    return raw


def _is_blocked_ip(addr: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    return (
        addr.is_private
        or addr.is_loopback
        or addr.is_link_local
        or addr.is_reserved
        or addr.is_multicast
    )


def _resolve_host_ips(host: str) -> list[str]:
    if not host:
        return []
    try:
        infos = socket.getaddrinfo(host, None)
    except socket.gaierror:
        return []
    return list({info[4][0] for info in infos})


def _assert_public_url(url: str) -> str:
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"}:
        raise ValueError("Only http:// and https:// URLs are supported.")
    host = (parsed.hostname or "").lower()
    if not host:
        raise ValueError("URL is missing a hostname.")
    if host in {"localhost", "127.0.0.1", "0.0.0.0", "::1"}:
        raise ValueError("Local URLs cannot be checked.")
    if host.endswith(".local") or host.endswith(".internal"):
        raise ValueError("Internal hostnames cannot be checked.")

    for ip_str in _resolve_host_ips(host):
        try:
            addr = ipaddress.ip_address(ip_str)
        except ValueError:
            continue
        if _is_blocked_ip(addr):
            raise ValueError("URL resolves to a private or local network address.")

    return url


def _extract_visible_text(soup: BeautifulSoup) -> str:
    clone = BeautifulSoup(str(soup), "html.parser")
    for tag in clone(["script", "style", "noscript", "nav", "footer", "iframe", "svg"]):
        tag.decompose()
    body = clone.body or clone
    raw = body.get_text("\n", strip=True)
    lines = [line.strip() for line in raw.splitlines() if line.strip()]
    return "\n".join(lines)[:MAX_PAGE_CHARS]


def _meta_content(tag) -> str:
    if not tag:
        return ""
    return (tag.get("content") or tag.get("value") or "").strip()


def _extract_meta(soup: BeautifulSoup, html_title: str = "") -> Dict[str, str]:
    """Pull title/description from Open Graph and meta tags."""
    og_title = _meta_content(soup.find("meta", property="og:title"))
    og_desc = _meta_content(soup.find("meta", property="og:description"))
    meta_desc = _meta_content(soup.find("meta", attrs={"name": re.compile(r"^description$", re.I)}))
    twitter_desc = _meta_content(soup.find("meta", attrs={"name": "twitter:description"}))

    title = og_title or html_title
    description = og_desc or meta_desc or twitter_desc
    return {"title": title, "description": description}


def _tavily_extract(url: str) -> Optional[str]:
    """Use Tavily extract when direct fetch returns a bot-check shell."""
    api_key = os.environ.get("TAVILY_API_KEY", "")
    if not api_key:
        return None
    try:
        from agent_runtime import get_tavily_client

        result = get_tavily_client().extract(url)
        for row in result.get("results") or []:
            content = (row.get("raw_content") or "").strip()
            if len(content) >= 80:
                return content[:MAX_PAGE_CHARS]
    except Exception:
        pass
    return None


def _merge_page_text(visible: str, description: str) -> str:
    parts: list[str] = []
    body = (visible or "").strip()
    desc = (description or "").strip()
    if body:
        parts.append(body)
    if desc and desc.lower() not in body.lower():
        parts.append(desc)
    return "\n\n".join(parts)[:MAX_PAGE_CHARS]


def _extract_images(soup: BeautifulSoup) -> list[dict[str, str]]:
    images: list[dict[str, str]] = []
    for img in soup.find_all("img", limit=24):
        src = (img.get("src") or "").strip()
        alt = (img.get("alt") or "").strip()
        if src:
            images.append({"src": src, "alt": alt})
    return images


def fetch_page(url: str) -> Dict[str, Any]:
    """
    Fetch a URL and return title + cleaned visible text.
    On failure, `error` is set and `text` may be empty.
    """
    normalized = _normalize_url(url)
    if not normalized:
        return {
            "url": url,
            "title": "",
            "text": "",
            "html": "",
            "images": [],
            "site_name": "",
            "error": "URL is required.",
        }

    try:
        safe_url = _assert_public_url(normalized)
        resp = _SESSION.get(safe_url, timeout=FETCH_TIMEOUT, allow_redirects=True)
        final_url = resp.url or safe_url
        _assert_public_url(final_url)

        if resp.status_code >= 400:
            return {
                "url": final_url,
                "title": "",
                "text": "",
                "html": "",
                "images": [],
                "site_name": urlparse(final_url).netloc,
                "error": f"Page returned HTTP {resp.status_code}.",
            }

        content_type = (resp.headers.get("content-type") or "").lower()
        if "html" not in content_type and "text/" not in content_type:
            return {
                "url": final_url,
                "title": "",
                "text": "",
                "html": "",
                "images": [],
                "site_name": urlparse(final_url).netloc,
                "error": "URL did not return an HTML page.",
            }

        html = resp.text[:MAX_PAGE_CHARS * 4]
        soup = BeautifulSoup(html, "html.parser")
        html_title = (soup.title.string or "").strip() if soup.title and soup.title.string else ""
        meta = _extract_meta(soup, html_title)
        title = meta["title"] or html_title
        text = _merge_page_text(_extract_visible_text(soup), meta["description"])

        if is_challenge_or_thin_page(title, text):
            tavily_text = _tavily_extract(final_url)
            if tavily_text:
                text = tavily_text
            elif meta["description"] and not is_challenge_or_thin_page(title, meta["description"]):
                text = meta["description"]

        images = _extract_images(soup)

        return {
            "url": final_url,
            "title": title,
            "text": text,
            "html": html,
            "images": images,
            "site_name": urlparse(final_url).netloc,
            "error": None,
        }
    except ValueError as exc:
        return {
            "url": normalized,
            "title": "",
            "text": "",
            "html": "",
            "images": [],
            "site_name": urlparse(normalized).netloc if normalized else "",
            "error": str(exc),
        }
    except requests.RequestException as exc:
        return {
            "url": normalized,
            "title": "",
            "text": "",
            "html": "",
            "images": [],
            "site_name": urlparse(normalized).netloc if normalized else "",
            "error": f"Could not fetch URL: {exc}",
        }
