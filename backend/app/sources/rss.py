"""RSS / Atom adapter via feedparser. Incremental by timestamp + ETag/Last-Modified."""
from __future__ import annotations

import calendar
from datetime import datetime, timezone

import feedparser

from .base import FetchResult, NormalizedArticle, SourceAdapter


def _entry_time(entry) -> datetime | None:
    for key in ("published_parsed", "updated_parsed"):
        value = entry.get(key)
        if value:
            return datetime.fromtimestamp(calendar.timegm(value), tz=timezone.utc)
    return None


class RSSAdapter(SourceAdapter):
    adapter_type = "rss"
    default_interval_minutes = 30
    min_request_interval_seconds = 1.0

    def fetch(self, cursor: dict | None = None) -> FetchResult:
        cursor = cursor or {}
        url = self.config["feed_url"]
        resp = self.http.get(url, etag=cursor.get("etag"), last_modified=cursor.get("last_modified"),
                             min_interval_seconds=self.min_request_interval_seconds)
        if resp.status_code == 304:
            return FetchResult([], not_modified=True)
        parsed = feedparser.parse(resp.content)
        if parsed.bozo and not parsed.entries:
            from .base import SourceFetchError

            raise SourceFetchError(f"Feed parse failed: {parsed.get('bozo_exception')}")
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
        return FetchResult(items, etag=resp.headers.get("ETag"),
                           last_modified=resp.headers.get("Last-Modified"), latest_timestamp=latest)

    def normalize(self, raw: dict) -> NormalizedArticle:
        link = raw.get("link", "")
        summary = raw.get("summary", "") or ""
        # Keep permitted excerpt only — strip HTML, cap length (no full-text storage).
        import re

        summary = re.sub(r"<[^>]+>", " ", summary)
        summary = re.sub(r"\s+", " ", summary).strip()[:2000]
        authors = raw.get("authors") or []
        author = raw.get("author") or (authors[0].get("name", "") if authors else "")
        tags = [t.get("term", "") for t in raw.get("tags", []) if t.get("term")]
        return NormalizedArticle(
            url=link,
            title=(raw.get("title") or "").strip(),
            summary=summary,
            author=author,
            published_at=_entry_time(raw),
            language=self.config.get("language", "en"),
            tags=tags[:20],
            source_external_id=raw.get("id") or link,
            content_kind="article",
            raw_reference={"feed_title": raw.get("source", {}).get("title", ""), "link": link},
        )