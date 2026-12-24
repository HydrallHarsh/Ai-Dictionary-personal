"""Fetch the readable text of a page or README, for items whose feed has no body.

Both helpers return None on any failure; the item is still queued.
"""

import logging
import os
import time

import httpx
from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)

MAX_CONTENT_CHARS = 20_000  # the bot truncates to 12k anyway
MIN_USEFUL_CHARS = 200  # shorter is a cookie wall or a JS-only page
MAX_DOWNLOAD_BYTES = 2_000_000
FETCH_SECONDS = 20  # the whole download, not each read
_HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; ai-dictionary-ingest/1.0)"}
_NOISE_TAGS = [
    "script",
    "style",
    "noscript",
    "nav",
    "header",
    "footer",
    "aside",
    "form",
]


def _download(url: str, headers: dict, html_only: bool = False) -> str | None:
    """Return the body as text, or None if it's too big, too slow or not HTML."""
    deadline = time.monotonic() + FETCH_SECONDS
    with httpx.stream(
        "GET", url, headers=headers, timeout=15, follow_redirects=True
    ) as r:
        r.raise_for_status()
        if html_only and "html" not in r.headers.get("content-type", ""):
            return None  # PDFs, model weights and the like: skip before downloading
        body = b""
        for chunk in r.iter_bytes():
            body += chunk
            if len(body) > MAX_DOWNLOAD_BYTES or time.monotonic() > deadline:
                return None
        return body.decode(r.encoding or "utf-8", errors="replace")


def fetch_page_text(url: str) -> str | None:
    try:
        html = _download(url, _HEADERS, html_only=True)
        if not html:
            return None
        soup = BeautifulSoup(html, "lxml")
    except Exception as e:
        logger.info("page fetch failed for %s: %s", url, e)
        return None

    for tag in soup(_NOISE_TAGS):
        tag.decompose()
    main = soup.find("article") or soup.find("main") or soup.body or soup
    text = " ".join(main.get_text(separator=" ").split())
    return text[:MAX_CONTENT_CHARS] if len(text) >= MIN_USEFUL_CHARS else None


def fetch_github_readme(full_name: str) -> str | None:
    headers = {"Accept": "application/vnd.github.raw+json", **_HEADERS}
    if token := os.getenv("GITHUB_TOKEN"):
        headers["Authorization"] = f"Bearer {token}"
    try:
        text = _download(f"https://api.github.com/repos/{full_name}/readme", headers)
    except Exception as e:
        logger.info("README fetch failed for %s: %s", full_name, e)
        return None
    return (text or "").strip()[:MAX_CONTENT_CHARS] or None
