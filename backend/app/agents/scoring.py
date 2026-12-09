"""Explainable importance scoring (PART 6.4). Components + reasons are stored."""
from __future__ import annotations

from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import ensure_utc, utcnow
from ..models.content import Article
from ..models.event import Event, EventArticle
from ..models.source import Source


def score_article(db: Session, article: Article, source: Source, *,
                  novelty: float = 1.0) -> tuple[float, dict]:
    now = utcnow()
    published = ensure_utc(article.published_at) or ensure_utc(article.collected_at)
    age_hours = max(0.0, (now - published).total_seconds() / 3600)
    recency = max(0.0, 1.0 - age_hours / (24 * 7))

    components = {
        "source_reliability": {"value": round(source.reliability_weight, 3),
                               "reason": f"configured reliability for {source.domain}"},
        "novelty": {"value": round(novelty, 3),
                    "reason": "1.0 for unique content; reduced for near-duplicates"},
        "recency": {"value": round(recency, 3),
                    "reason": f"{age_hours:.0f}h since publication"},
        "technical_impact": {"value": 0.0, "reason": "no strong impact keywords"},
        "commercial_impact": {"value": 0.0, "reason": "no commercial signal"},
    }
    text = f"{article.title} {article.summary}".lower()
    if any(k in text for k in ("state-of-the-art", "sota", "breakthrough", "outperforms", "benchmark", "faster", "speedup")):
        components["technical_impact"] = {"value": 0.7, "reason": "performance/benchmark claims present (author-reported)"}
    if any(k in text for k in ("raises", "funding", "acquisition", "acquires", "launch", "valuation")):
        components["commercial_impact"] = {"value": 0.7, "reason": "funding/launch/acquisition signal"}

    weights = {"source_reliability": 0.30, "novelty": 0.20, "recency": 0.20,
               "technical_impact": 0.15, "commercial_impact": 0.15}
    score = sum(components[k]["value"] * w for k, w in weights.items()) * 100
    return round(min(100.0, score), 2), {"components": components, "weights": weights}


def score_event(db: Session, event: Event) -> tuple[float, dict]:
    links = db.execute(
        select(Article, Source)
        .join(EventArticle, EventArticle.article_id == Article.id)
        .join(Source, Source.id == Article.source_id)
        .where(EventArticle.event_id == event.id)
    ).all()
    if not links:
        return event.importance_score, event.importance_components
    domains = {s.domain for _, s in links}
    max_article = max(a.importance_score for a, _ in links)
    mean_reliability = sum(s.reliability_weight for _, s in links) / len(links)
    cross_source = min(1.0, (len(domains) - 1) / 3)
    independent = 1.0 if event.verification_status == "independently_confirmed" else 0.0
    age_hours = max(0.0, (utcnow() - ensure_utc(event.last_updated_at)).total_seconds() / 3600)
    recency = max(0.0, 1.0 - age_hours / (24 * 7))

    components = {
        "peak_article_score": {"value": round(max_article / 100, 3), "reason": "strongest constituent article"},
        "source_reliability": {"value": round(mean_reliability, 3), "reason": f"mean over {len(links)} articles"},
        "cross_source_coverage": {"value": round(cross_source, 3), "reason": f"{len(domains)} distinct domains"},
        "independent_confirmation": {"value": independent, "reason": event.verification_status},
        "recency": {"value": round(recency, 3), "reason": f"{age_hours:.0f}h since last update"},
    }
    weights = {"peak_article_score": 0.35, "source_reliability": 0.15,
               "cross_source_coverage": 0.20, "independent_confirmation": 0.15, "recency": 0.15}
    score = sum(components[k]["value"] * w for k, w in weights.items()) * 100
    return round(min(100.0, score), 2), {"components": components, "weights": weights}


def rescore_recent_events(db: Session, hours: int = 48) -> int:
    cutoff = utcnow() - timedelta(hours=hours)
    events = db.execute(select(Event).where(Event.last_updated_at >= cutoff,
                                            Event.merged_into_id.is_(None))).scalars().all()
    for event in events:
        score, components = score_event(db, event)
        event.importance_score = score
        event.importance_components = components
    db.flush()
    return len(events)