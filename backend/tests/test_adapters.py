"""Source adapter tests with deterministic HTTP fixtures (no live network)."""
from __future__ import annotations

from datetime import datetime, timezone

import httpx
import pytest

from app.sources import HttpClient, canonicalize_url, content_hash, get_adapter
from app.sources.base import SourceFetchError

RSS_XML = b"""<?xml version="1.0"?>
<rss version="2.0"><channel><title>Test Blog</title>
<item><title>New LLM Inference Engine Released</title>
<link>https://blog.example.com/post-1?utm_source=rss</link>
<guid>post-1</guid>
<pubDate>Tue, 08 Dec 2026 10:00:00 GMT</pubDate>
<description>&lt;p&gt;A fast inference engine.&lt;/p&gt;</description>
<author>alice@example.com</author></item>
<item><title>Old post</title>
<link>https://blog.example.com/post-0</link><guid>post-0</guid>
<pubDate>Mon, 01 Dec 2026 10:00:00 GMT</pubDate>
<description>old</description></item>
</channel></rss>"""

ARXIV_ATOM = b"""<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom" xmlns:arxiv="http://arxiv.org/schemas/atom">
<entry>
<id>http://arxiv.org/abs/2612.01234v1</id>
<title>Speculative Decoding with Adaptive Drafts</title>
<summary>We propose a method that speeds up LLM inference 2.5x.</summary>
<published>2026-12-08T09:00:00Z</published>
<author><name>Wei Zhang</name></author><author><name>Li Na</name></author>
<arxiv:primary_category term="cs.CL"/>
<category term="cs.CL"/><category term="cs.LG"/>
</entry></feed>"""


def make_transport(handler):
    return HttpClient(transport=httpx.MockTransport(handler))


class TestCanonicalization:
    def test_strips_tracking_and_fragment(self):
        assert canonicalize_url("https://Example.com/post/?utm_source=x&id=5#frag") == "https://example.com/post?id=5"

    def test_hash_stable(self):
        assert content_hash("Title  A", "x  y") == content_hash("title a", "x y")


class TestRSSAdapter:
    def test_fetch_and_normalize(self):
        def handler(request):
            return httpx.Response(200, content=RSS_XML, headers={"ETag": '"abc"'})

        adapter = get_adapter("rss", {"feed_url": "https://blog.example.com/feed"}, http=make_transport(handler))
        result = adapter.fetch({})
        assert len(result.items) == 2
        item = result.items[0]
        assert item.title == "New LLM Inference Engine Released"
        assert item.canonical_url == "https://blog.example.com/post-1"
        assert "<p>" not in item.summary
        assert item.published_at == datetime(2026, 12, 8, 10, tzinfo=timezone.utc)
        assert result.etag == '"abc"'

    def test_incremental_by_timestamp(self):
        def handler(request):
            assert request.headers.get("If-None-Match") == '"abc"'
            return httpx.Response(200, content=RSS_XML)

        adapter = get_adapter("rss", {"feed_url": "https://blog.example.com/feed"}, http=make_transport(handler))
        cursor = {"etag": '"abc"', "last_success_ts": "2026-12-05T00:00:00+00:00"}
        result = adapter.fetch(cursor)
        assert len(result.items) == 1  # old post filtered

    def test_304_not_modified(self):
        adapter = get_adapter("rss", {"feed_url": "https://x.example/feed"},
                              http=make_transport(lambda r: httpx.Response(304)))
        result = adapter.fetch({"etag": '"e"'})
        assert result.not_modified and result.items == []

    def test_cursor_update_persistable(self):
        adapter = get_adapter("rss", {"feed_url": "https://x.example/feed"},
                              http=make_transport(lambda r: httpx.Response(200, content=RSS_XML, headers={"ETag": '"n"'})))
        result = adapter.fetch({})
        state = adapter.update_cursor({}, result)
        assert state["etag"] == '"n"'
        assert state["last_success_ts"].startswith("2026-12-08")


class TestArxivAdapter:
    def test_fetch_and_normalize(self):
        def handler(request):
            assert "search_query" in request.url.params
            return httpx.Response(200, content=ARXIV_ATOM)

        adapter = get_adapter("arxiv", {}, http=make_transport(handler))
        result = adapter.fetch({})
        assert len(result.items) == 1
        item = result.items[0]
        assert item.content_kind == "paper"
        assert item.source_external_id == "2612.01234v1"
        assert item.url.startswith("https://arxiv.org/abs/")
        assert "cs.CL" in item.tags


class TestGitHubAdapter:
    def test_fetch_and_normalize(self):
        payload = {"items": [{
            "id": 42, "full_name": "org/fast-infer", "name": "fast-infer",
            "html_url": "https://github.com/org/fast-infer",
            "description": "Fast LLM inference", "created_at": "2026-12-08T12:00:00Z",
            "owner": {"login": "org"}, "topics": ["llm", "inference"],
            "stargazers_count": 120, "language": "Python",
        }]}

        def handler(request):
            assert "created:>" in request.url.params["q"]
            return httpx.Response(200, json=payload)

        adapter = get_adapter("github", {"queries": ["topic:llm stars:>50"]}, http=make_transport(handler))
        result = adapter.fetch({})
        assert len(result.items) == 1
        item = result.items[0]
        assert item.content_kind == "repo"
        assert item.title == "org/fast-infer"
        assert item.raw_reference["stars"] == 120

    def test_incremental_filters_old(self):
        payload = {"items": [{"id": 1, "full_name": "a/b", "html_url": "https://github.com/a/b",
                              "created_at": "2026-12-01T00:00:00Z", "owner": {"login": "a"}}]}
        adapter = get_adapter("github", {"queries": ["topic:llm"]},
                              http=make_transport(lambda r: httpx.Response(200, json=payload)))
        result = adapter.fetch({"last_success_ts": "2026-12-05T00:00:00+00:00"})
        assert result.items == []


class TestHackerNewsAdapter:
    def test_fetch_incremental_and_score_filter(self):
        def handler(request):
            if request.url.path.endswith("topstories.json"):
                return httpx.Response(200, json=[300, 200, 100])
            item_id = int(request.url.path.rsplit("/", 1)[-1].split(".")[0])
            stories = {
                300: {"id": 300, "type": "story", "title": "Show HN: New AI tool",
                      "url": "https://tool.example.com", "score": 150, "by": "pg", "time": 1796000000},
                200: {"id": 200, "type": "story", "title": "Low score", "score": 10, "by": "x", "time": 1795000000},
                100: {"id": 100, "type": "story", "title": "Already seen", "score": 99, "by": "y", "time": 1794000000},
            }
            return httpx.Response(200, json=stories[item_id])

        adapter = get_adapter("hackernews", {"min_score": 50}, http=make_transport(handler))
        result = adapter.fetch({"max_item_id": 100})
        assert len(result.items) == 1
        assert result.items[0].title == "Show HN: New AI tool"
        state = adapter.update_cursor({"max_item_id": 100}, result)
        assert state["max_item_id"] == 300


class TestRetry:
    def test_non_retryable_4xx_raises_immediately(self):
        calls = []

        def handler(request):
            calls.append(1)
            return httpx.Response(404)

        http = make_transport(handler)
        with pytest.raises(SourceFetchError) as exc:
            http.get("https://x.example/missing")
        assert not exc.value.retryable
        assert len(calls) == 1