"""GitHub REST API adapter: notable new repositories per configured queries."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from ..config import get_settings
from .base import FetchResult, NormalizedArticle, SourceAdapter

GITHUB_API = "https://api.github.com"
DEFAULT_QUERIES = [
    "topic:llm stars:>50",
    "topic:ai-agents stars:>30",
    "topic:inference stars:>30",
    "topic:robotics stars:>50",
]


class GitHubAdapter(SourceAdapter):
    adapter_type = "github"
    default_interval_minutes = 15
    min_request_interval_seconds = 2.0
    auth_required = False  # token optional, raises rate limits

    def fetch(self, cursor: dict | None = None) -> FetchResult:
        cursor = cursor or {}
        settings = get_settings()
        headers = {"Accept": "application/vnd.github+json"}
        token = self.config.get("token") or settings.github_token
        if token:
            headers["Authorization"] = f"Bearer {token}"
        since_iso = cursor.get("last_success_ts")
        if since_iso:
            since = datetime.fromisoformat(since_iso)
        else:
            since = datetime.now(timezone.utc) - timedelta(days=7)
        since_date = since.strftime("%Y-%m-%d")
        items: list[NormalizedArticle] = []
        latest = since
        seen: set[str] = set()
        for query in self.config.get("queries", DEFAULT_QUERIES):
            resp = self.http.get(
                f"{self.config.get('api_url', GITHUB_API)}/search/repositories",
                headers=headers,
                params={"q": f"{query} created:>{since_date}", "sort": "updated",
                        "order": "desc", "per_page": int(self.config.get("per_page", 30))},
                min_interval_seconds=self.min_request_interval_seconds,
            )
            data = resp.json()
            for repo in data.get("items", []):
                item = self.normalize(repo)
                if not self.validate(item) or item.source_external_id in seen:
                    continue
                seen.add(item.source_external_id)
                if item.published_at and item.published_at > latest:
                    latest = item.published_at
                if item.published_at and item.published_at <= since:
                    continue
                items.append(item)
        return FetchResult(items, latest_timestamp=latest)

    def normalize(self, raw: dict) -> NormalizedArticle:
        created = None
        if raw.get("created_at"):
            created = datetime.fromisoformat(raw["created_at"].replace("Z", "+00:00"))
        return NormalizedArticle(
            url=raw.get("html_url", ""),
            title=raw.get("full_name", raw.get("name", "")),
            summary=(raw.get("description") or "")[:2000],
            author=(raw.get("owner") or {}).get("login", ""),
            published_at=created,
            language="en",
            tags=(raw.get("topics") or [])[:20],
            source_external_id=str(raw.get("id", "")),
            content_kind="repo",
            raw_reference={"stars": raw.get("stargazers_count", 0),
                           "language": raw.get("language"),
                           "repo_url": raw.get("html_url", "")},
        )