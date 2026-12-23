"""Fetch the readable text of a page or README, for items whose feed has no body.

Both helpers return None on any failure; the item is still queued.
"""

import logging
import os

import httpx
from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)

MAX_CONTENT_CHARS = 20_000  # the bot truncates to 12k anyway
MIN_USEFUL_CHARS = 200  # shorter is a cookie wall or a JS-only page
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


def fetch_page_text(url: str) -> str | None:
    try:
        response = httpx.get(url, headers=_HEADERS, timeout=15, follow_redirects=True)
        response.raise_for_status()
        if "html" not in response.headers.get("content-type", ""):
            return None  # PDFs and the like
        soup = BeautifulSoup(response.text, "lxml")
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
        response = httpx.get(
            f"https://api.github.com/repos/{full_name}/readme",
            headers=headers,
            timeout=15,
        )
        response.raise_for_status()
    except Exception as e:
        logger.info("README fetch failed for %s: %s", full_name, e)
        return None
    return response.text.strip()[:MAX_CONTENT_CHARS] or None
