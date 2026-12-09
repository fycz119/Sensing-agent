"""arXiv official Atom API adapter. Rate-limited per arXiv API terms (>=3s)."""
from __future__ import annotations

from datetime import datetime, timezone

import feedparser

from .base import FetchResult, NormalizedArticle, SourceAdapter

ARXIV_API = "http://export.arxiv.org/api/query"
DEFAULT_CATEGORIES = ["cs.AI", "cs.CL", "cs.LG", "cs.CV", "cs.DC", "cs.SE", "cs.RO"]


class ArxivAdapter(SourceAdapter):
    adapter_type = "arxiv"
    default_interval_minutes = 60
    min_request_interval_seconds = 3.0

    def fetch(self, cursor: dict | None = None) -> FetchResult:
        cursor = cursor or {}
        categories = self.config.get("categories", DEFAULT_CATEGORIES)
        max_results = int(self.config.get("max_results", 50))
        query = " OR ".join(f"cat:{c}" for c in categories)
        resp = self.http.get(
            self.config.get("api_url", ARXIV_API),
            params={"search_query": query, "sortBy": "submittedDate",
                    "sortOrder": "descending", "start": 0, "max_results": max_results},
            min_interval_seconds=self.min_request_interval_seconds,
        )
        parsed = feedparser.parse(resp.content)
        since = None
        if cursor.get("last_success_ts"):
            since = datetime.fromisoformat(cursor["last_success_ts"])
        items: list[NormalizedArticle] = []
        latest = None
        for entry in parsed.entries:
            item = self.normalize(entry)
            if not self.validate(item):
                continue
            if item.published_at:
                if latest is None or item.published_at > latest:
                    latest = item.published_at
                if since and item.published_at <= since:
                    continue
            items.append(item)
        return FetchResult(items, latest_timestamp=latest)

    def normalize(self, raw: dict) -> NormalizedArticle:
        import re

        arxiv_id = raw.get("id", "")
        summary = re.sub(r"\s+", " ", raw.get("summary", "")).strip()[:2000]
        authors = [a.get("name", "") for a in raw.get("authors", [])]
        published = None
        if raw.get("published_parsed"):
            import calendar

            published = datetime.fromtimestamp(calendar.timegm(raw["published_parsed"]), tz=timezone.utc)
        tags = [t.get("term", "") for t in raw.get("tags", [])]
        return NormalizedArticle(
            url=arxiv_id.replace("http://", "https://"),
            title=re.sub(r"\s+", " ", raw.get("title", "")).strip(),
            summary=summary,
            author=", ".join(authors[:10]),
            published_at=published,
            language="en",
            tags=tags,
            source_external_id=arxiv_id.rsplit("/", 1)[-1],
            content_kind="paper",
            raw_reference={"arxiv_id": arxiv_id, "categories": tags,
                           "primary_category": raw.get("arxiv_primary_category", {}).get("term", "")},
        )