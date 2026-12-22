"""Fetch readable text for an item whose feed gave us little or no body.

Hacker News and GitHub hits arrive as a title and a link. Without the linked
page, triage judges on the headline alone and the summary agent writes from the
title, which is where invented details come from. These helpers fill
`RawData.content` at ingestion time so every downstream step has real text.

The URLs come from third parties (any Hacker News submitter, any feed), so every
fetch is bounded: public http(s) destinations only, checked again on each
redirect; a byte cap and a per-fetch deadline; and one time budget for the whole
ingestion run, so enrichment can never keep the healthy sources from being queued.

Both helpers are non-raising: on any failure they return None, and the item is
still queued with whatever the feed gave us.
"""

import ipaddress
import logging
import os
import socket
import time
from urllib.parse import urljoin, urlsplit

import httpx
from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)

MAX_CONTENT_CHARS = 20000  # the bot truncates to 12k anyway; keep a little headroom
MIN_USEFUL_CHARS = 200  # less than this is a cookie wall or a JS shell, not an article

# Bounds on one download. httpx's timeout only bounds each network wait, so a server
# that keeps trickling bytes could hold the run open; these bound the whole fetch.
MAX_DOWNLOAD_BYTES = 2_000_000
FETCH_DEADLINE_SECONDS = 20
_TIMEOUT = httpx.Timeout(10.0, connect=5.0)
MAX_REDIRECTS = 5

# One budget for every page and README fetch in a run. Once it is spent, the rest
# of the items are queued without fetched text instead of delaying the upsert.
RUN_BUDGET_SECONDS = 300
_run_deadline: float | None = None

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


def _budget_left() -> float:
    """Seconds left in this run's enrichment budget (starts on first use)."""
    global _run_deadline
    if _run_deadline is None:
        _run_deadline = time.monotonic() + RUN_BUDGET_SECONDS
    return _run_deadline - time.monotonic()


def _is_public_destination(url: str) -> bool:
    """True only for http(s) URLs whose host resolves solely to public addresses.

    Blocks loopback, private, link-local (cloud metadata), multicast and reserved
    ranges, so a submitted link or a redirect can't point the runner at an
    internal service. Checked on every hop because redirects are followed by hand.
    """
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return False
    try:
        infos = socket.getaddrinfo(parts.hostname, parts.port or None)
    except OSError:
        return False
    for info in infos:
        address = ipaddress.ip_address(info[4][0].split("%")[0])
        if not address.is_global or address.is_multicast:
            return False
    return bool(infos)


def _decode(body: bytes, encoding: str | None) -> str:
    """Decode with the declared charset, falling back to UTF-8 for odd ones."""
    try:
        return body.decode(encoding or "utf-8", errors="replace")
    except (LookupError, TypeError, ValueError):
        # e.g. `charset=base64_codec`: a real codec, but not a text encoding.
        return body.decode("utf-8", errors="replace")


def _download(url: str, headers: dict, *, html_only: bool) -> str | None:
    """GET `url` within every bound above; return the decoded body or None."""
    if _budget_left() <= 0:
        return None
    deadline = time.monotonic() + min(FETCH_DEADLINE_SECONDS, _budget_left())
    origin = urlsplit(url).hostname

    try:
        with httpx.Client(timeout=_TIMEOUT, follow_redirects=False) as client:
            for _ in range(MAX_REDIRECTS + 1):
                if not _is_public_destination(url):
                    logger.info("page fetch refused for %s: not a public address", url)
                    return None
                hop_headers = dict(headers)
                if urlsplit(url).hostname != origin:
                    # Never forward a token (the README call's) to another host.
                    hop_headers.pop("Authorization", None)

                with client.stream("GET", url, headers=hop_headers) as response:
                    if response.is_redirect:
                        location = response.headers.get("location")
                        if not location:
                            return None
                        url = urljoin(url, location)
                        continue

                    response.raise_for_status()
                    content_type = response.headers.get("content-type", "")
                    if html_only and "html" not in content_type:
                        return None

                    body = bytearray()
                    for chunk in response.iter_bytes():
                        body.extend(chunk)
                        if len(body) > MAX_DOWNLOAD_BYTES:
                            logger.info("page fetch abandoned for %s: too large", url)
                            return None
                        if time.monotonic() > deadline:
                            logger.info("page fetch abandoned for %s: too slow", url)
                            return None
                    return _decode(bytes(body), response.encoding)
            logger.info("page fetch abandoned for %s: too many redirects", url)
            return None
    except Exception as e:
        logger.info("page fetch failed for %s: %s", url, e)
        return None


def _bounded_text(tag, limit: int = MAX_CONTENT_CHARS) -> str:
    """Visible text of `tag`, whitespace collapsed, reading at most ~`limit` chars.

    Stops walking the tree once it has enough, so a huge or deeply nested page
    can't make extraction itself slow or memory-hungry. "" for a missing tag.
    """
    if tag is None:
        return ""
    words: list[str] = []
    size = 0
    for piece in tag.strings:
        for word in piece.split():
            words.append(word)
            size += len(word) + 1
            if size >= limit:
                return " ".join(words)[:limit]
    return " ".join(words)


def _top_level_articles(root) -> list:
    """<article> tags that aren't inside another <article>, in one tree walk.

    Nested articles are skipped rather than extracted again, so the total work is
    linear in the page size however the tags are nested.
    """
    found = []
    stack = [root]
    while stack:
        node = stack.pop()
        for child in getattr(node, "children", ()):
            name = getattr(child, "name", None)
            if name is None:
                continue
            if name == "article":
                found.append(child)
            else:
                stack.append(child)
    return found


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
        for tag in soup(_NOISE_TAGS):
            tag.decompose()

        # Prefer the article body when the page marks one, then <main>, then the
        # whole page. Pages often hold several <article> tags (related-post cards),
        # so take the longest top-level one rather than the first.
        articles = [_bounded_text(tag) for tag in _top_level_articles(soup)]
        candidates = [max(articles, key=len)] if articles else []
        candidates += [_bounded_text(soup.find("main")), _bounded_text(soup.body)]
    except Exception as e:
        logger.info("page parse failed for %s: %s", url, e)
        return None

    for text in candidates:
        if len(text) >= MIN_USEFUL_CHARS:
            return text
    return None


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
