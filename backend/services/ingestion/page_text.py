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
import time

import httpx
from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)

PAGE_TIMEOUT = 15  # seconds; same bound as the feeds
MAX_CONTENT_CHARS = 20000  # the bot truncates to 12k anyway; keep a little headroom
MIN_USEFUL_CHARS = 200  # less than this is a cookie wall or a JS shell, not an article
# Bounds on one download. `timeout` alone only bounds each network wait, so a server
# that keeps trickling bytes could hold the run open; these bound the whole fetch.
MAX_DOWNLOAD_BYTES = 2_000_000
FETCH_DEADLINE_SECONDS = 20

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


def _download(url: str, headers: dict, *, html_only: bool) -> str | None:
    """GET `url` under a byte cap and an overall deadline; return the text or None.

    The response is streamed, so the content type is checked before the body is read
    and an oversized or slow body is abandoned instead of being buffered.
    """
    deadline = time.monotonic() + FETCH_DEADLINE_SECONDS
    try:
        with httpx.stream(
            "GET", url, timeout=PAGE_TIMEOUT, follow_redirects=True, headers=headers
        ) as response:
            response.raise_for_status()
            if html_only and "html" not in response.headers.get("content-type", ""):
                return None
            body = bytearray()
            for chunk in response.iter_bytes():
                body.extend(chunk)
                if len(body) > MAX_DOWNLOAD_BYTES or time.monotonic() > deadline:
                    logger.info(
                        "page fetch abandoned for %s: too large or too slow", url
                    )
                    return None
            encoding = response.encoding or "utf-8"
    except Exception as e:
        logger.info("page fetch failed for %s: %s", url, e)
        return None
    return bytes(body).decode(encoding, errors="replace")


def fetch_page_text(url: str) -> str | None:
    """Return the main readable text of an HTML page, or None.

    PDFs and other non-HTML responses are skipped: they need a different parser
    and the item still has its title and feed description to fall back on.
    """
    html = _download(url, _HEADERS, html_only=True)
    if html is None:
        return None

    try:
        soup = BeautifulSoup(html, "lxml")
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
    raw = _download(
        f"https://api.github.com/repos/{full_name}/readme", headers, html_only=False
    )
    text = (raw or "").strip()
    if not text:
        return None
    return text[:MAX_CONTENT_CHARS]
