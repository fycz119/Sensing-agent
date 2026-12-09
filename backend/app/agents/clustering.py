"""Event clustering (PART 6.3): multi-signal matching, manual merge/split."""
from __future__ import annotations

import uuid
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import ensure_utc, utcnow
from ..llm.embeddings import cosine
from ..models.content import Article
from ..models.event import Event, EventArticle, EventEntity, EventHistory
from ..models.source import Source

MATCH_THRESHOLD = 0.60
EVENT_WINDOW_DAYS = 14


def _entity_ids_for_article(db: Session, article: Article) -> set[uuid.UUID]:
    from .entities import extract_entities, resolve_entity

    ids: set[uuid.UUID] = set()
    for extracted in extract_entities(article.title, article.summary, article.content_kind):
        ids.add(resolve_entity(db, extracted).id)
    return ids


def _time_proximity(a, b) -> float:
    a, b = ensure_utc(a), ensure_utc(b)
    if a is None or b is None:
        return 0.5
    days = abs((a - b).total_seconds()) / 86400
    return max(0.0, 1.0 - days / EVENT_WINDOW_DAYS)


def match_or_create_event(db: Session, article: Article, embedding: list[float],
                          entity_ids: set[uuid.UUID]) -> Event:
    """Combine embedding similarity, entity overlap, temporal proximity and
    event type. Store confidence + rationale. Never a single fixed threshold
    on embeddings alone."""
    window_start = utcnow() - timedelta(days=EVENT_WINDOW_DAYS)
    candidates = db.execute(
        select(Event).where(Event.last_updated_at >= window_start, Event.merged_into_id.is_(None))
        .order_by(Event.last_updated_at.desc()).limit(100)
    ).scalars().all()

    best: Event | None = None
    best_score = 0.0
    best_rationale: dict = {}
    for event in candidates:
        cos = cosine(embedding, list(event.centroid)) if event.centroid is not None else 0.0
        event_entity_ids = set(db.execute(
            select(EventEntity.entity_id).where(EventEntity.event_id == event.id)
        ).scalars().all())
        union = entity_ids | event_entity_ids
        overlap = len(entity_ids & event_entity_ids) / len(union) if union else 0.0
        tprox = _time_proximity(article.published_at or article.collected_at, event.last_updated_at)
        type_bonus = 0.1 if event.category == article.category else 0.0
        score = 0.40 * cos + 0.30 * overlap + 0.20 * tprox + type_bonus
        # Require corroboration: embedding alone can never carry a match.
        corroborated = overlap > 0 or cos >= 0.85
        if score >= MATCH_THRESHOLD and corroborated and score > best_score:
            best, best_score = event, score
            best_rationale = {"cosine": round(cos, 4), "entity_overlap": round(overlap, 4),
                              "time_proximity": round(tprox, 4), "category_bonus": type_bonus,
                              "combined": round(score, 4)}

    now = utcnow()
    if best is None:
        event = Event(
            title=article.title, summary=article.summary[:500],
            event_type=_infer_event_type(article), category=article.category,
            topics=article.topics, first_detected_at=now, last_updated_at=now,
            confidence=0.5, centroid=embedding,
        )
        db.add(event)
        db.flush()
        db.add(EventHistory(event_id=event.id, action="created",
                            detail={"article_id": str(article.id)}))
        role = "primary"
        confidence = 0.5
        rationale = {"reason": "no matching event; created new"}
    else:
        event = best
        event.last_updated_at = now
        n = db.execute(select(EventArticle).where(EventArticle.event_id == event.id)).scalars().all()
        count = len(n) + 1
        if event.centroid is not None:
            event.centroid = [(float(old) * (count - 1) + new) / count
                              for old, new in zip(list(event.centroid), embedding)]
        else:
            event.centroid = embedding
        event.confidence = min(0.95, event.confidence + 0.05)
        db.add(EventHistory(event_id=event.id, action="article_added",
                            detail={"article_id": str(article.id), **best_rationale}))
        role = _article_role(article)
        confidence = best_score
        rationale = best_rationale

    existing_link = db.execute(
        select(EventArticle).where(EventArticle.event_id == event.id, EventArticle.article_id == article.id)
    ).scalar_one_or_none()
    if existing_link is None:
        db.add(EventArticle(event_id=event.id, article_id=article.id, role=role,
                            confidence=confidence, rationale=rationale))
    for eid in entity_ids:
        exists = db.execute(select(EventEntity).where(EventEntity.event_id == event.id,
                                                     EventEntity.entity_id == eid)).scalar_one_or_none()
        if exists is None:
            db.add(EventEntity(event_id=event.id, entity_id=eid))
    _update_verification(db, event)
    db.flush()
    return event


def _infer_event_type(article: Article) -> str:
    text = f"{article.title} {article.summary}".lower()
    if article.content_kind == "paper":
        return "research"
    if article.content_kind == "repo":
        return "open_source_release"
    if any(k in text for k in ("raises", "funding", "series a", "series b", "seed round")):
        return "funding"
    if any(k in text for k in ("acquires", "acquisition")):
        return "acquisition"
    if any(k in text for k in ("launch", "announces", "unveils", "releases")):
        return "launch"
    return "development"


def _article_role(article: Article) -> str:
    return {"paper": "primary", "repo": "implementation", "discussion": "discussion"}.get(
        article.content_kind, "coverage")


def _update_verification(db: Session, event: Event) -> None:
    """Independent confirmation = coverage from >=2 distinct source domains."""
    rows = db.execute(
        select(Source.domain)
        .join(Article, Article.source_id == Source.id)
        .join(EventArticle, EventArticle.article_id == Article.id)
        .where(EventArticle.event_id == event.id)
    ).scalars().all()
    domains = set(rows)
    if len(domains) >= 2:
        event.verification_status = "independently_confirmed"
    elif len(domains) == 1:
        event.verification_status = "source_reported"


def merge_events(db: Session, target_id: uuid.UUID, source_id: uuid.UUID, actor: str) -> Event:
    target = db.get(Event, target_id)
    source = db.get(Event, source_id)
    if target is None or source is None:
        raise ValueError("Event not found")
    if target_id == source_id:
        raise ValueError("Cannot merge event into itself")
    for link in db.execute(select(EventArticle).where(EventArticle.event_id == source_id)).scalars():
        exists = db.execute(select(EventArticle).where(EventArticle.event_id == target_id,
                                                       EventArticle.article_id == link.article_id)).scalar_one_or_none()
        if exists is None:
            link.event_id = target_id
    for ee in db.execute(select(EventEntity).where(EventEntity.event_id == source_id)).scalars():
        exists = db.execute(select(EventEntity).where(EventEntity.event_id == target_id,
                                                      EventEntity.entity_id == ee.entity_id)).scalar_one_or_none()
        if exists is None:
            ee.event_id = target_id
    source.merged_into_id = target_id
    target.last_updated_at = utcnow()
    _update_verification(db, target)
    db.add(EventHistory(event_id=target_id, action="merged",
                        detail={"merged_event_id": str(source_id)}, actor=actor))
    db.flush()
    return target


def split_articles(db: Session, event_id: uuid.UUID, article_ids: list[uuid.UUID], actor: str) -> Event:
    """Move selected articles into a new event (manual split)."""
    event = db.get(Event, event_id)
    if event is None:
        raise ValueError("Event not found")
    links = db.execute(
        select(EventArticle).where(EventArticle.event_id == event_id,
                                   EventArticle.article_id.in_(article_ids))
    ).scalars().all()
    if not links:
        raise ValueError("No matching articles in event")
    first_article = db.get(Article, links[0].article_id)
    now = utcnow()
    new_event = Event(title=first_article.title, summary=first_article.summary[:500],
                      event_type=event.event_type, category=event.category, topics=event.topics,
                      first_detected_at=now, last_updated_at=now, confidence=0.5)
    db.add(new_event)
    db.flush()
    for link in links:
        link.event_id = new_event.id
    db.add(EventHistory(event_id=event_id, action="split",
                        detail={"new_event_id": str(new_event.id),
                                "article_ids": [str(a) for a in article_ids]}, actor=actor))
    db.add(EventHistory(event_id=new_event.id, action="created",
                        detail={"split_from": str(event_id)}, actor=actor))
    _update_verification(db, new_event)
    _update_verification(db, event)
    db.flush()
    return new_event