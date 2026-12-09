"""SourceAdapter abstraction (PART 4.2) + resilient HTTP client."""
from __future__ import annotations

import hashlib
import re
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime, timezone
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import httpx

from ..config import get_settings
from ..core.logging import get_logger

log = get_logger(__name__)

_TRACKING_PARAMS = re.compile(r"^utm_|^fbclid$|^gclid$|^ref$|^source$|^mc_cid$|^mc_eid$", re.I)


def canonicalize_url(url: str) -> str:
    """Strip tracking params/fragments, normalize scheme/host casing and trailing slash."""
    if not url:
        return ""
    parts = urlsplit(url.strip())
    scheme = (parts.scheme or "https").lower()
    netloc = parts.netloc.lower()
    if netloc.endswith(":80") and scheme == "http":
        netloc = netloc[:-3]
    if netloc.endswith(":443") and scheme == "https":
        netloc = netloc[:-4]
    query = urlencode([(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True)
                       if not _TRACKING_PARAMS.match(k)])
    path = parts.path or "/"
    if path != "/" and path.endswith("/"):
        path = path.rstrip("/")
    return urlunsplit((scheme, netloc, path, query, ""))


def content_hash(title: str, summary: str) -> str:
    normalized = re.sub(r"\s+", " ", f"{title}\n{summary}".strip().lower())
    return hashlib.sha256(normalized.encode()).hexdigest()


@dataclass
class NormalizedArticle:
    url: str
    title: str
    summary: str = ""
    author: str = ""
    published_at: datetime | None = None
    language: str = "en"
    tags: list[str] = field(default_factory=list)
    source_external_id: str | None = None
    content_kind: str = "article"
    raw_reference: dict = field(default_factory=dict)

    @property
    def canonical_url(self) -> str:
        return canonicalize_url(self.url)

    @property
    def hash(self) -> str:
        return content_hash(self.title, self.summary)


class FetchResult:
    def __init__(self, items: list[NormalizedArticle], *, etag: str | None = None,
                 last_modified: str | None = None, not_modified: bool = False,
                 next_cursor: str | None = None, latest_timestamp: datetime | None = None):
        self.items = items
        self.etag = etag
        self.last_modified = last_modified
        self.not_modified = not_modified
        self.next_cursor = next_cursor
        self.latest_timestamp = latest_timestamp


class SourceFetchError(RuntimeError):
    def __init__(self, message: str, *, retryable: bool = True, status_code: int | None = None):
        super().__init__(message)
        self.retryable = retryable
        self.status_code = status_code


class HttpClient:
    """HTTP with timeouts, bounded retries, exponential backoff and conditional GET."""

    def __init__(self, transport: httpx.BaseTransport | None = None):
        self._transport = transport
        self._last_request_at: dict[str, float] = {}

    def get(self, url: str, *, headers: dict | None = None, params: dict | None = None,
            etag: str | None = None, last_modified: str | None = None,
            min_interval_seconds: float = 0.0, timeout: float | None = None) -> httpx.Response:
        settings = get_settings()
        hdrs = {"User-Agent": settings.user_agent, **(headers or {})}
        if etag:
            hdrs["If-None-Match"] = etag
        if last_modified:
            hdrs["If-Modified-Since"] = last_modified
        host = urlsplit(url).netloc
        if min_interval_seconds > 0:
            wait = self._last_request_at.get(host, 0) + min_interval_seconds - time.monotonic()
            if wait > 0:
                time.sleep(wait)
        last_exc: Exception | None = None
        for attempt in range(settings.http_max_retries + 1):
            try:
                with httpx.Client(transport=self._transport, follow_redirects=True,
                                  timeout=timeout or settings.http_timeout_seconds) as client:
                    resp = client.get(url, headers=hdrs, params=params)
                self._last_request_at[host] = time.monotonic()
                if resp.status_code == 304:
                    return resp
                if resp.status_code in (429, 500, 502, 503, 504):
                    raise SourceFetchError(f"HTTP {resp.status_code}", status_code=resp.status_code)
                if resp.status_code >= 400:
                    raise SourceFetchError(f"HTTP {resp.status_code}", retryable=False, status_code=resp.status_code)
                return resp
            except (httpx.TimeoutException, httpx.TransportError, SourceFetchError) as exc:
                last_exc = exc
                if isinstance(exc, SourceFetchError) and not exc.retryable:
                    raise
                if attempt < settings.http_max_retries:
                    time.sleep(min(2 ** attempt, 10))
        raise SourceFetchError(f"Request failed after retries: {last_exc}")


class SourceAdapter(ABC):
    """Every adapter implements the PART 4.2 contract."""

    adapter_type: str = "base"
    default_interval_minutes: int = 60
    min_request_interval_seconds: float = 1.0
    supported_languages: list[str] = ["en"]
    auth_required: bool = False

    def __init__(self, config: dict | None = None, http: HttpClient | None = None):
        self.config = config or {}
        self.http = http or HttpClient()

    @abstractmethod
    def fetch(self, cursor: dict | None = None) -> FetchResult: ...

    def discover(self) -> list[dict]:
        """Optional: propose related candidate sources (never auto-activated)."""
        return []

    def normalize(self, raw: dict) -> NormalizedArticle:
        raise NotImplementedError

    def validate(self, item: NormalizedArticle) -> bool:
        return bool(item.url and item.title and item.canonical_url.startswith(("http://", "https://")))

    def health_check(self) -> dict:
        try:
            result = self.fetch(cursor={})
            return {"healthy": True, "sample_count": len(result.items)}
        except Exception as exc:
            return {"healthy": False, "error": str(exc)}

    def get_cursor(self, state: dict | None) -> dict:
        return state or {}

    def update_cursor(self, state: dict, result: FetchResult) -> dict:
        state = dict(state or {})
        if result.etag:
            state["etag"] = result.etag
        if result.last_modified:
            state["last_modified"] = result.last_modified
        if result.next_cursor:
            state["pagination_cursor"] = result.next_cursor
        if result.latest_timestamp:
            prev = state.get("last_success_ts")
            ts = result.latest_timestamp.astimezone(timezone.utc).isoformat()
            if not prev or ts > prev:
                state["last_success_ts"] = ts
        return state