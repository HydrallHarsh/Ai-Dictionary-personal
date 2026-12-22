from ..base import SourceAdapter, RawData
from ..feed_utils import entry_title_link, fetch_feed
from ..page_text import fetch_page_text
import logging
from datetime import datetime, timezone, timedelta
from email.utils import parsedate_to_datetime

logger = logging.getLogger(__name__)

LOOKBACK_DAYS = 2  # ingestion runs daily; 2-day window (with a 1-day overlap) guards
# against run-time drift missing posts near the boundary. The upsert dedups on
# `website` (ignore_duplicates=True), so re-seeing yesterday's posts costs nothing.


def _extract_content(entry) -> str | None:
    """Return the full article body if the feed shipped it (RSS content:encoded),
    else None. Many lab feeds only send a summary; for those, fetch() reads the
    post page itself (nothing downstream re-fetches source_url)."""
    content = entry.get("content")
    if content:
        # feedparser exposes content:encoded as a list of {'value': ...} dicts
        value = content[0].get("value")
        if value:
            return value
    return None


def _parse_date_string(raw: str) -> datetime | None:
    """Parse a raw feed date string (RFC 2822 for RSS, ISO-8601 for Atom)."""
    try:
        return parsedate_to_datetime(raw)
    except Exception:
        pass
    try:
        return datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except Exception:
        return None


def _entry_published(entry) -> datetime | None:
    """Best-effort publish time for an entry, as a tz-aware UTC datetime."""
    for key in ("published_parsed", "updated_parsed"):
        tim = entry.get(key)
        if tim:
            try:
                return datetime(
                    tim[0], tim[1], tim[2], tim[3], tim[4], tim[5], tzinfo=timezone.utc
                )
            except Exception:
                pass

    for key in ("published", "updated"):
        raw = entry.get(key)
        if not raw:
            continue
        parsed = _parse_date_string(raw)
        if parsed is None:
            continue
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc)

    return None


LAB_FEEDS = {
    "OpenAI": "https://openai.com/news/rss.xml",
    # Anthropic publishes no official RSS feed. This is a third-party mirror, so it
    # is attributed to its maintainer rather than to Anthropic — anything it ships
    # gets persisted under this name, and we don't vouch for it as an Anthropic source.
    "Anthropic Engineering (unofficial mirror by Olshansk)": "https://raw.githubusercontent.com/Olshansk/rss-feeds/main/feeds/feed_anthropic_engineering.xml",
    "Hugging Face": "https://huggingface.co/blog/feed.xml",
    "Google DeepMind": "https://deepmind.google/blog/rss.xml",
    "Apple ML Research": "https://machinelearning.apple.com/rss.xml",
    "Amazon Science": "https://www.amazon.science/index.rss",
    "Microsoft Research": "https://www.microsoft.com/en-us/research/feed/",
    "NVIDIA Developer": "https://developer.nvidia.com/blog/feed",
}


class LabBlogAdapter(SourceAdapter):
    source_name = "Lab Releases"
    source_type = "rss"
    tier = 1

    def fetch(self) -> list[RawData]:
        items = []
        cutoff = datetime.now(timezone.utc) - timedelta(days=LOOKBACK_DAYS)

        for lab_name, feed_url in LAB_FEEDS.items():
            feed = fetch_feed(feed_url)
            if feed is None:
                continue
            # `bozo` is only a warning flag — many valid feeds trip it over a cosmetic
            # content-type (text/plain) or a declared-vs-actual encoding mismatch, yet
            # still parse fine. Only treat NO entries as a real failure.
            if not feed.entries:
                logger.error(
                    f"LabBlogAdapter: no entries for {lab_name} "
                    f"(bozo={feed.bozo}, {getattr(feed, 'bozo_exception', '')})"
                )
                continue
            if feed.bozo:
                logger.warning(
                    f"LabBlogAdapter: {lab_name} parsed with a warning "
                    f"({getattr(feed, 'bozo_exception', '')}) — {len(feed.entries)} entries kept"
                )
            for entry in feed.entries:
                published = _entry_published(entry)
                # If we can't parse the date, include it (better to over-ingest than miss).
                # If we can, skip anything older than the cutoff.
                if published is not None and published < cutoff:
                    continue
                pair = entry_title_link(entry)
                if pair is None:
                    continue
                title, link = pair
                items.append(
                    RawData(
                        title=title,
                        description=entry.get("summary", ""),
                        source_url=link,
                        source_name=lab_name,
                        source_type=self.source_type,
                        content=_extract_content(entry) or fetch_page_text(link),
                    )
                )
        return items
