"""Hacker News official Firebase API adapter. Incremental by max item id."""
from __future__ import annotations

from datetime import datetime, timezone

from .base import FetchResult, NormalizedArticle, SourceAdapter

HN_API = "https://hacker-news.firebaseio.com/v0"


class HackerNewsAdapter(SourceAdapter):
    adapter_type = "hackernews"
    default_interval_minutes = 30
    min_request_interval_seconds = 0.1

    def fetch(self, cursor: dict | None = None) -> FetchResult:
        cursor = cursor or {}
        base = self.config.get("api_url", HN_API)
        feed = self.config.get("feed", "topstories")
        limit = int(self.config.get("limit", 60))
        min_score = int(self.config.get("min_score", 50))
        last_id = int(cursor.get("max_item_id", 0))
        resp = self.http.get(f"{base}/{feed}.json", min_interval_seconds=self.min_request_interval_seconds)
        ids = resp.json() or []
        new_ids = [i for i in ids[:limit] if i > last_id]
        items: list[NormalizedArticle] = []
        max_id = last_id
        latest = None
        for item_id in new_ids:
            max_id = max(max_id, item_id)
            try:
                item_resp = self.http.get(f"{base}/item/{item_id}.json",
                                          min_interval_seconds=self.min_request_interval_seconds)
                raw = item_resp.json()
            except Exception:
                continue  # item-level failure isolation
            if not raw or raw.get("type") != "story" or raw.get("score", 0) < min_score:
                continue
            item = self.normalize(raw)
            if self.validate(item):
                items.append(item)
                if item.published_at and (latest is None or item.published_at > latest):
                    latest = item.published_at
        result = FetchResult(items, latest_timestamp=latest)
        result.next_cursor = str(max_id)
        return result

    def update_cursor(self, state: dict, result: FetchResult) -> dict:
        state = super().update_cursor(state, result)
        if result.next_cursor:
            state["max_item_id"] = int(result.next_cursor)
        return state

    def normalize(self, raw: dict) -> NormalizedArticle:
        item_id = raw.get("id")
        url = raw.get("url") or f"https://news.ycombinator.com/item?id={item_id}"
        published = None
        if raw.get("time"):
            published = datetime.fromtimestamp(raw["time"], tz=timezone.utc)
        return NormalizedArticle(
            url=url,
            title=raw.get("title", ""),
            summary="",  # HN API provides no article body; discussion link kept as reference
            author=raw.get("by", ""),
            published_at=published,
            language="en",
            tags=["hackernews"],
            source_external_id=str(item_id),
            content_kind="discussion",
            raw_reference={"hn_score": raw.get("score", 0), "hn_comments": raw.get("descendants", 0),
                           "discussion_url": f"https://news.ycombinator.com/item?id={item_id}"},
        )