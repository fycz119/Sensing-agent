"""Adapter registry + curated initial source seeds (official/permitted interfaces)."""
from __future__ import annotations

from .arxiv import ArxivAdapter
from .base import HttpClient, NormalizedArticle, SourceAdapter, SourceFetchError, canonicalize_url, content_hash
from .github import GitHubAdapter
from .hackernews import HackerNewsAdapter
from .rss import RSSAdapter

ADAPTERS: dict[str, type[SourceAdapter]] = {
    "rss": RSSAdapter,
    "arxiv": ArxivAdapter,
    "github": GitHubAdapter,
    "hackernews": HackerNewsAdapter,
}


def get_adapter(adapter_type: str, config: dict | None = None,
                http: HttpClient | None = None) -> SourceAdapter:
    if adapter_type not in ADAPTERS:
        raise ValueError(f"Unknown adapter type: {adapter_type}")
    return ADAPTERS[adapter_type](config=config, http=http)


# Tier-1 initial sources: official APIs and official engineering-blog feeds.
# Seeded as APPROVED/ACTIVE by the administrator bootstrap (an explicit admin
# action, not agent discovery). Agent-discovered sources always require review.
INITIAL_SOURCE_SEEDS = [
    {"name": "arXiv CS (AI/CL/LG/CV/DC/SE/RO)", "domain": "arxiv.org",
     "url": "http://export.arxiv.org/api/query", "adapter_type": "arxiv",
     "category": "research", "interval": 60, "reliability": 0.9,
     "config": {"categories": ["cs.AI", "cs.CL", "cs.LG", "cs.CV", "cs.DC", "cs.SE", "cs.RO"], "max_results": 50}},
    {"name": "GitHub Trending Repositories (AI/Dev)", "domain": "github.com",
     "url": "https://api.github.com/search/repositories", "adapter_type": "github",
     "category": "software", "interval": 15, "reliability": 0.7, "config": {}},
    {"name": "Hacker News Top Stories", "domain": "news.ycombinator.com",
     "url": "https://hacker-news.firebaseio.com/v0/topstories.json", "adapter_type": "hackernews",
     "category": "technology", "interval": 30, "reliability": 0.6,
     "config": {"feed": "topstories", "limit": 60, "min_score": 50}},
    {"name": "Hugging Face Blog", "domain": "huggingface.co",
     "url": "https://huggingface.co/blog/feed.xml", "adapter_type": "rss",
     "category": "ai", "interval": 60, "reliability": 0.85, "config": {"feed_url": "https://huggingface.co/blog/feed.xml"}},
    {"name": "OpenAI Blog", "domain": "openai.com",
     "url": "https://openai.com/blog/rss.xml", "adapter_type": "rss",
     "category": "ai", "interval": 60, "reliability": 0.85, "config": {"feed_url": "https://openai.com/blog/rss.xml"}},
    {"name": "Google Research Blog", "domain": "research.google",
     "url": "https://research.google/blog/rss/", "adapter_type": "rss",
     "category": "research", "interval": 60, "reliability": 0.85, "config": {"feed_url": "https://research.google/blog/rss/"}},
    {"name": "AWS News Blog", "domain": "aws.amazon.com",
     "url": "https://aws.amazon.com/blogs/aws/feed/", "adapter_type": "rss",
     "category": "software", "interval": 60, "reliability": 0.8, "config": {"feed_url": "https://aws.amazon.com/blogs/aws/feed/"}},
    {"name": "Cloudflare Blog", "domain": "blog.cloudflare.com",
     "url": "https://blog.cloudflare.com/rss/", "adapter_type": "rss",
     "category": "software", "interval": 60, "reliability": 0.8, "config": {"feed_url": "https://blog.cloudflare.com/rss/"}},
    {"name": "TechCrunch Startups", "domain": "techcrunch.com",
     "url": "https://techcrunch.com/category/startups/feed/", "adapter_type": "rss",
     "category": "business", "interval": 30, "reliability": 0.7,
     "config": {"feed_url": "https://techcrunch.com/category/startups/feed/"}},
    {"name": "TechCrunch Venture", "domain": "techcrunch.com",
     "url": "https://techcrunch.com/category/venture/feed/", "adapter_type": "rss",
     "category": "business", "interval": 30, "reliability": 0.7,
     "config": {"feed_url": "https://techcrunch.com/category/venture/feed/"}},
    {"name": "IEEE Spectrum Robotics", "domain": "spectrum.ieee.org",
     "url": "https://spectrum.ieee.org/feeds/topic/robotics.rss", "adapter_type": "rss",
     "category": "emerging", "interval": 60, "reliability": 0.8,
     "config": {"feed_url": "https://spectrum.ieee.org/feeds/topic/robotics.rss"}},
    {"name": "Semiconductor Engineering", "domain": "semiengineering.com",
     "url": "https://semiengineering.com/feed/", "adapter_type": "rss",
     "category": "emerging", "interval": 60, "reliability": 0.75,
     "config": {"feed_url": "https://semiengineering.com/feed/"}},
]

__all__ = ["ADAPTERS", "get_adapter", "INITIAL_SOURCE_SEEDS", "HttpClient",
           "NormalizedArticle", "SourceAdapter", "SourceFetchError",
           "canonicalize_url", "content_hash"]