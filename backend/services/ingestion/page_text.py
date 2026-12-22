"""Fetch readable text for an item whose feed gave us little or no body.

Hacker News and GitHub hits arrive as a title and a link. Without the linked
page, triage judges on the headline alone and the summary agent writes from the
title, which is where invented details come from. These helpers fill
`RawData.content` at ingestion time so every downstream step has real text.

The URLs come from third parties (any Hacker News submitter, any feed), so every
fetch is bounded: public http(s) destinations only, checked again on each redirect
and connected to by the checked address; a byte cap; one deadline for the whole
fetch (DNS, headers, redirects and body); and one time budget for the whole
ingestion run, so enrichment can never keep the healthy sources from being queued.

Both helpers are non-raising: on any failure they return None, and the item is
still queued with whatever the feed gave us.
"""

import ipaddress
import logging
import os
import socket
import threading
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


def _resolve_public(url: str) -> str | None:
    """Return one public IP for an http(s) URL's host, or None to refuse it.

    Refuses the URL if any address the host resolves to is loopback, private,
    link-local (cloud metadata), multicast or reserved, so a submitted link or a
    redirect can't point the runner at an internal service. The caller connects
    to the returned address, not the name, so DNS can't be swapped between this
    check and the connection (DNS rebinding).
    """
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return None
    try:
        infos = socket.getaddrinfo(
            parts.hostname, parts.port or None, proto=socket.IPPROTO_TCP
        )
    except OSError:
        return None
    addresses = [ipaddress.ip_address(info[4][0].split("%")[0]) for info in infos]
    if not addresses or any(not a.is_global or a.is_multicast for a in addresses):
        return None
    return str(addresses[0])


def _pinned_request(url: str, ip: str) -> tuple[str, dict, dict]:
    """URL rewritten to connect to `ip`, plus the Host header and TLS name to keep.

    The request still says `Host: <name>`, and for https the TLS handshake still
    sends and verifies the certificate against the original name (`sni_hostname`),
    so virtual hosting and certificate checks work as if we had used the name.
    """
    parts = urlsplit(url)
    host = f"[{ip}]" if ":" in ip else ip
    netloc = f"{host}:{parts.port}" if parts.port else host
    pinned = parts._replace(netloc=netloc).geturl()
    host_header = f"{parts.hostname}:{parts.port}" if parts.port else parts.hostname
    extensions = {"sni_hostname": parts.hostname} if parts.scheme == "https" else {}
    return pinned, {"Host": host_header}, extensions


def _decode(body: bytes, encoding: str | None) -> str:
    """Decode with the declared charset, falling back to UTF-8 for odd ones."""
    try:
        return body.decode(encoding or "utf-8", errors="replace")
    except (LookupError, TypeError, ValueError):
        # e.g. `charset=base64_codec`: a real codec, but not a text encoding.
        return body.decode("utf-8", errors="replace")


class _Cancel:
    """Lets the caller stop a fetch running in another thread.

    httpcore reports each new TCP connection through its `trace` hook. We keep a
    duplicate of that socket: for https, httpcore wraps the original for TLS and
    detaches it, but the duplicate still refers to the same connection. Shutting
    it down makes a read blocked in the worker (plain or TLS) fail at once.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._sock: socket.socket | None = None
        self.cancelled = False

    def trace(self, event_name: str, info: dict) -> None:
        if event_name != "connection.connect_tcp.complete":
            return
        stream = info.get("return_value")
        sock = stream.get_extra_info("socket") if stream is not None else None
        if sock is None:
            return
        with self._lock:
            self._close()
            self._sock = sock.dup()
            if self.cancelled:
                self._shutdown()

    def cancel(self) -> None:
        with self._lock:
            self.cancelled = True
            self._shutdown()

    def release(self) -> None:
        """Close our duplicate once the fetch is over (cancelled or not)."""
        with self._lock:
            self._close()

    def _shutdown(self) -> None:
        if self._sock is not None:
            try:
                self._sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass

    def _close(self) -> None:
        if self._sock is not None:
            self._sock.close()
            self._sock = None


def _download(url: str, headers: dict, *, html_only: bool) -> str | None:
    """GET `url` within every bound above; return the decoded body or None.

    httpx's timeouts only bound each single network wait, and DNS lookups have
    none, so a server sending headers a byte at a time could hold one fetch open
    far past the deadline. The fetch therefore runs in a daemon thread. At the
    deadline we stop waiting and cancel it: its socket is shut down, so a blocked
    read fails at once, and it starts no further redirect hop. A DNS lookup can't
    be interrupted, but it ends on the system resolver's own timeout (glibc: 5 s
    per try, 2 tries per nameserver, at most 3 nameservers) and the worker then
    stops before connecting.
    """
    if _budget_left() <= 0:
        return None
    budget = min(FETCH_DEADLINE_SECONDS, _budget_left())
    deadline = time.monotonic() + budget
    cancel = _Cancel()
    result: list[str | None] = [None]

    def work() -> None:
        result[0] = _download_now(
            url, headers, html_only=html_only, deadline=deadline, cancel=cancel
        )

    worker = threading.Thread(target=work, daemon=True, name="page-fetch")
    worker.start()
    worker.join(budget)
    timed_out = worker.is_alive()
    if timed_out:
        cancel.cancel()
        logger.info("page fetch abandoned for %s: deadline passed", url)
        worker.join(1)  # a shut-down socket ends the worker almost at once
    cancel.release()
    return None if timed_out else result[0]


def _download_now(
    url: str, headers: dict, *, html_only: bool, deadline: float, cancel: _Cancel
) -> str | None:
    """The fetch itself; `_download` bounds its total time."""
    origin = urlsplit(url).hostname

    try:
        # trust_env=False: no proxy from the environment. Through an HTTP proxy,
        # httpcore verifies TLS against the pinned IP instead of `sni_hostname`, and
        # the proxy would resolve names itself, so pinning only holds on a direct
        # connection. The ingestion runner doesn't use a proxy.
        with httpx.Client(
            timeout=_TIMEOUT, follow_redirects=False, trust_env=False
        ) as client:
            for _ in range(MAX_REDIRECTS + 1):
                ip = _resolve_public(url)
                if cancel.cancelled:
                    return None
                if ip is None:
                    logger.info("page fetch refused for %s: not a public address", url)
                    return None
                hop_headers = dict(headers)
                if urlsplit(url).hostname != origin:
                    # Never forward a token (the README call's) to another host.
                    hop_headers.pop("Authorization", None)
                pinned_url, host_header, extensions = _pinned_request(url, ip)
                hop_headers.update(host_header)
                extensions["trace"] = cancel.trace

                with client.stream(
                    "GET", pinned_url, headers=hop_headers, extensions=extensions
                ) as response:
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
