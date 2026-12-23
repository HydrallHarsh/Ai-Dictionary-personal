"""Hugging Face Daily Papers: research the community upvoted.

Replaces the raw arXiv feed, which queued the 20 newest papers a day whether
anyone cared or not. Reads yesterday's list, because today's is only a few
hours old at run time and its vote counts mean nothing yet.
"""

import logging
from datetime import datetime, timedelta, timezone

import httpx

from ..base import RawData, SourceAdapter

logger = logging.getLogger(__name__)

_API_URL = "https://huggingface.co/api/daily_papers"

MIN_UPVOTES = 15  # roughly the top third of a day's list once votes settle
MAX_PAPERS = 8  # hard cap so papers can never crowd out news again
# Weekends can be empty; walk back to find a list (the upsert dedups repeats).
MAX_DAYS_BACK = 3


class HuggingFaceDailyPapersAdapter(SourceAdapter):
    source_name = "Hugging Face Daily Papers"
    source_type = "api"
    tier = 1

    def _fetch_day(self, day: str) -> list[dict]:
        try:
            response = httpx.get(_API_URL, params={"date": day}, timeout=15)
            response.raise_for_status()
            data = response.json()
        except Exception as e:
            logger.error("HuggingFaceDailyPapersAdapter: %s failed: %s", day, e)
            return []
        return data if isinstance(data, list) else []

    def fetch(self) -> list[RawData]:
        today = datetime.now(timezone.utc).date()
        entries: list[dict] = []
        for days_back in range(1, MAX_DAYS_BACK + 1):
            entries = self._fetch_day((today - timedelta(days=days_back)).isoformat())
            if entries:
                break

        items = []
        for entry in entries:
            paper = entry.get("paper") or {}
            arxiv_id = paper.get("id")
            title = (entry.get("title") or paper.get("title") or "").strip()
            upvotes = paper.get("upvotes") or 0
            if not arxiv_id or not title or upvotes < MIN_UPVOTES:
                continue

            # The author's abstract only, not Hugging Face's AI summary.
            abstract = (paper.get("summary") or entry.get("summary") or "").strip()
            if not abstract:
                continue
            items.append(
                RawData(
                    title=title,
                    description=abstract,
                    source_url=f"https://arxiv.org/abs/{arxiv_id}",
                    source_name=self.source_name,
                    source_type=self.source_type,
                    engagement_meta={
                        "upvotes": upvotes,
                        "num_comments": entry.get("numComments", 0),
                        "hf_url": f"https://huggingface.co/papers/{arxiv_id}",
                    },
                )
            )

        # Most-upvoted first, then cap.
        items.sort(
            key=lambda item: item.engagement_meta.get("upvotes", 0), reverse=True
        )
        return items[:MAX_PAPERS]
