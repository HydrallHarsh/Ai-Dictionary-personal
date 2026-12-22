"""Fetch readable text for an item whose feed gave us little or no body.

Hacker News and GitHub hits arrive as a title and a link. Without the linked
page, triage judges on the headline alone and the summary agent writes from the
title, which is where invented details come from. These helpers fill
`RawData.content` at ingestion time so every downstream step has real text.

Both helpers are non-raising: on any failure they return None, and the item is
still queued with whatever the feed gave us.
"""

import logging
import os

import httpx
from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)

PAGE_TIMEOUT = 15  # seconds; same bound as the feeds
MAX_CONTENT_CHARS = 20000  # the bot truncates to 12k anyway; keep a little headroom
MIN_USEFUL_CHARS = 200  # less than this is a cookie wall or a JS shell, not an article

# Generic client name; some sites refuse requests with httpx's default UA.
_HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; ai-dictionary-ingest/1.0)"}

# Tags that are never article text.
_NOISE_TAGS = [
    "script",
    "style",
    "noscript",
    "nav",
    "header",
    "footer",
    "aside",
    "form",
    "svg",
]


def fetch_page_text(url: str) -> str | None:
    """Return the main readable text of an HTML page, or None.

    PDFs and other non-HTML responses are skipped: they need a different parser
    and the item still has its title and feed description to fall back on.
    """
    try:
        response = httpx.get(
            url, timeout=PAGE_TIMEOUT, follow_redirects=True, headers=_HEADERS
        )
        response.raise_for_status()
    except Exception as e:
        logger.info("page fetch failed for %s: %s", url, e)
        return None

    content_type = response.headers.get("content-type", "")
    if "html" not in content_type:
        return None

    try:
        soup = BeautifulSoup(response.text, "lxml")
    except Exception as e:
        logger.info("page parse failed for %s: %s", url, e)
        return None

    for tag in soup(_NOISE_TAGS):
        tag.decompose()

    # Prefer the article body when the page marks one, then <main>, then the whole
    # page. Pages often hold several <article> tags (related-post cards), so take
    # the longest one rather than the first, and skip any that are too short.
    articles = [_text(tag) for tag in soup.find_all("article")]
    candidates = [max(articles, key=len)] if articles else []
    candidates += [_text(soup.find("main")), _text(soup.body or soup)]
    for text in candidates:
        if len(text) >= MIN_USEFUL_CHARS:
            return text[:MAX_CONTENT_CHARS]
    return None


def _text(tag) -> str:
    """Visible text of a tag with whitespace collapsed; "" for a missing tag."""
    if tag is None:
        return ""
    return " ".join(tag.get_text(separator=" ").split())


def fetch_github_readme(full_name: str) -> str | None:
    """Return a repository's README as raw text (usually Markdown), or None."""
    headers = {"Accept": "application/vnd.github.raw+json", **_HEADERS}
    token = os.getenv("GITHUB_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    try:
        response = httpx.get(
            f"https://api.github.com/repos/{full_name}/readme",
            headers=headers,
            timeout=PAGE_TIMEOUT,
        )
        response.raise_for_status()
    except Exception as e:
        logger.info("README fetch failed for %s: %s", full_name, e)
        return None

    text = response.text.strip()
    if not text:
        return None
    return text[:MAX_CONTENT_CHARS]
