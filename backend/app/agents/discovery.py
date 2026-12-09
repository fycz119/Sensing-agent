"""Discovery Agent (PART 4.3): propose candidate sources, never activate them.

Candidates are verified (feed reachable & parseable) before being recorded,
with discovery reason and quality assessment. Approval is admin-only.
"""
from __future__ import annotations

import re
from urllib.parse import urlsplit

import feedparser
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.logging import get_logger
from ..db import utcnow
from ..models.agent import AgentAuditLog
from ..models.content import Article
from ..models.source import Source, SourceCandidate
from ..sources import HttpClient

log = get_logger(__name__)

# Real official feeds that Discovery may propose when topic gaps exist.
CURATED_CANDIDATES = [
    {"name": "Microsoft Research Blog", "url": "https://www.microsoft.com/en-us/research/feed/", "category": "research"},
    {"name": "Meta Engineering Blog", "url": "https://engineering.fb.com/feed/", "category": "software"},
    {"name": "Netflix Tech Blog", "url": "https://netflixtechblog.com/feed", "category": "software"},
    {"name": "Berkeley AI Research Blog", "url": "https://bair.berkeley.edu/blog/feed.xml", "category": "research"},
    {"name": "NVIDIA Developer Blog", "url": "https://developer.nvidia.com/blog/feed/", "category": "emerging"},
    {"name": "The Robot Report", "url": "https://www.therobotreport.com/feed/", "category": "emerging"},
    {"name": "VentureBeat AI", "url": "https://venturebeat.com/category/ai/feed/", "category": "ai"},
    {"name": "SaaStr", "url": "https://www.saastr.com/feed/", "category": "business"},
]

_COMMON_FEED_PATHS = ["/feed", "/feed/", "/rss", "/blog/feed.xml", "/index.xml", "/atom.xml"]


def _verify_feed(http: HttpClient, url: str) -> dict | None:
    try:
        resp = http.get(url)
        content_type = resp.headers.get("Content-Type", "")
        if "html" in content_type and not resp.content.lstrip().startswith((b"<?xml", b"<rss", b"<feed")):
            return None
        parsed = feedparser.parse(resp.content)
        if parsed.entries:
            return {"entry_count_sample": len(parsed.entries),
                    "feed_title": parsed.feed.get("title", ""),
                    "verified": True}
    except Exception:
        return None
    return None


def discover_sources(db: Session, *, max_candidates: int = 10,
                     http: HttpClient | None = None) -> list[SourceCandidate]:
    http = http or HttpClient()
    known_urls = {s.url for s in db.execute(select(Source)).scalars()}
    known_domains = {s.domain for s in db.execute(select(Source)).scalars()}
    candidate_urls = {c.url for c in db.execute(select(SourceCandidate)).scalars()}
    created: list[SourceCandidate] = []

    def propose(name: str, url: str, category: str, reason: str):
        if len(created) >= max_candidates:
            return
        if url in known_urls or url in candidate_urls:
            return
        quality = _verify_feed(http, url)
        if quality is None:
            return
        domain = urlsplit(url).netloc.lower()
        candidate = SourceCandidate(
            name=name, domain=domain, url=url, category=category,
            source_type="rss", proposed_method="rss", discovery_reason=reason,
            terms_info="Public feed; administrator must verify terms before approval",
            estimated_interval_minutes=60, quality_assessment=quality,
            last_verified_at=utcnow(), state="PENDING_REVIEW",
        )
        db.add(candidate)
        db.add(AgentAuditLog(agent_name="discovery", action="candidate_proposed",
                             target=url, detail={"reason": reason}))
        created.append(candidate)
        candidate_urls.add(url)

    # 1) curated official feeds not yet registered
    for item in CURATED_CANDIDATES:
        domain = urlsplit(item["url"]).netloc.lower()
        if domain in known_domains:
            continue
        propose(item["name"], item["url"], item["category"],
                "curated official source covering an unregistered domain")

    # 2) domains referenced by recent high-importance articles
    recent = db.execute(select(Article).where(Article.importance_score >= 50)
                        .order_by(Article.collected_at.desc()).limit(100)).scalars().all()
    seen_domains: set[str] = set()
    for article in recent:
        domain = urlsplit(article.canonical_url).netloc.lower()
        if not domain or domain in known_domains or domain in seen_domains:
            continue
        seen_domains.add(domain)
        for path in _COMMON_FEED_PATHS:
            url = f"https://{domain}{path}"
            if url in candidate_urls or url in known_urls:
                continue
            quality = _verify_feed(http, url)
            if quality:
                propose(quality.get("feed_title") or domain, url, article.category,
                        f"referenced by high-importance article: {article.title[:120]}")
                break
        if len(created) >= max_candidates:
            break
    db.commit()
    return created