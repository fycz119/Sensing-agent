"""Discover: article listing with filters/search; event listing & detail."""
from __future__ import annotations

import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from ..agents import clustering
from ..core.security import get_current_user, require_admin
from ..db import get_db
from ..models.content import Article, ArticleEmbedding
from ..models.event import Entity, Event, EventArticle, EventEntity, EventHistory
from ..models.research import ResearchJob, ResearchReport
from ..models.source import Source
from ..models.user import User
from ..schemas.api import ArticleOut, EventOut, MergeEventsRequest, SplitEventRequest
from .serialize import row_dict

router = APIRouter(prefix="/api", tags=["content"])


@router.get("/articles", response_model=list[ArticleOut])
def list_articles(
    db: Session = Depends(get_db), user: User = Depends(get_current_user),
    category: str | None = None, topic: str | None = None,
    source_id: uuid.UUID | None = None, content_kind: str | None = None,
    min_importance: float = 0.0, q: str | None = None,
    since: datetime | None = None, until: datetime | None = None,
    include_duplicates: bool = False,
    limit: int = Query(default=50, le=200), offset: int = 0,
):
    query = select(Article).order_by(Article.collected_at.desc())
    if not include_duplicates:
        query = query.where(Article.duplicate_of_id.is_(None))
    if category:
        query = query.where(Article.category == category)
    if source_id:
        query = query.where(Article.source_id == source_id)
    if content_kind:
        query = query.where(Article.content_kind == content_kind)
    if min_importance:
        query = query.where(Article.importance_score >= min_importance)
    if since:
        query = query.where(Article.collected_at >= since)
    if until:
        query = query.where(Article.collected_at <= until)
    if q:
        pattern = f"%{q}%"
        query = query.where(or_(Article.title.ilike(pattern), Article.summary.ilike(pattern)))
    rows = db.execute(query.limit(limit).offset(offset)).scalars().all()
    if topic:  # JSON list membership filtered in Python (portable across dialects)
        rows = [a for a in rows if topic in (a.topics or [])]
    return rows


@router.get("/articles/{article_id}")
def article_detail(article_id: uuid.UUID, db: Session = Depends(get_db),
                   user: User = Depends(get_current_user)):
    article = db.get(Article, article_id)
    if article is None:
        raise HTTPException(404, "Article not found")
    source = db.get(Source, article.source_id)
    links = db.execute(select(EventArticle).where(EventArticle.article_id == article_id)).scalars().all()
    return {
        "article": row_dict(article, ["id", "canonical_url", "title", "summary", "author",
                                      "published_at", "collected_at", "language", "category",
                                      "topics", "classification_method", "tags", "content_kind",
                                      "importance_score", "importance_components", "duplicate_of_id",
                                      "raw_reference"]),
        "source": row_dict(source, ["id", "name", "domain", "reliability_weight"]) if source else None,
        "events": [row_dict(db.get(Event, l.event_id), ["id", "title", "importance_score"])
                   for l in links if db.get(Event, l.event_id)],
    }


@router.get("/events", response_model=list[EventOut])
def list_events(db: Session = Depends(get_db), user: User = Depends(get_current_user),
                category: str | None = None, event_type: str | None = None,
                min_importance: float = 0.0, q: str | None = None,
                limit: int = Query(default=50, le=200), offset: int = 0):
    query = select(Event).where(Event.merged_into_id.is_(None)).order_by(Event.importance_score.desc(),
                                                                        Event.last_updated_at.desc())
    if category:
        query = query.where(Event.category == category)
    if event_type:
        query = query.where(Event.event_type == event_type)
    if min_importance:
        query = query.where(Event.importance_score >= min_importance)
    if q:
        query = query.where(Event.title.ilike(f"%{q}%"))
    return db.execute(query.limit(limit).offset(offset)).scalars().all()


@router.get("/events/{event_id}")
def event_detail(event_id: uuid.UUID, db: Session = Depends(get_db),
                 user: User = Depends(get_current_user)):
    event = db.get(Event, event_id)
    if event is None:
        raise HTTPException(404, "Event not found")
    links = db.execute(
        select(EventArticle, Article, Source)
        .join(Article, Article.id == EventArticle.article_id)
        .join(Source, Source.id == Article.source_id)
        .where(EventArticle.event_id == event_id)
        .order_by(Article.published_at)
    ).all()
    entities = db.execute(
        select(Entity).join(EventEntity, EventEntity.entity_id == Entity.id)
        .where(EventEntity.event_id == event_id)
    ).scalars().all()
    history = db.execute(select(EventHistory).where(EventHistory.event_id == event_id)
                         .order_by(EventHistory.created_at)).scalars().all()
    reports = db.execute(
        select(ResearchReport).join(ResearchJob, ResearchJob.id == ResearchReport.job_id)
        .where(ResearchJob.event_id == event_id)
    ).scalars().all()
    return {
        "event": row_dict(event, ["id", "title", "summary", "event_type", "category", "topics",
                                  "first_detected_at", "last_updated_at", "importance_score",
                                  "importance_components", "confidence", "verification_status"]),
        "articles": [{"role": l.role, "confidence": l.confidence, "rationale": l.rationale,
                      **row_dict(a, ["id", "title", "canonical_url", "summary", "published_at",
                                     "content_kind", "importance_score", "topics"]),
                      "source": row_dict(s, ["id", "name", "domain", "reliability_weight"])}
                     for l, a, s in links],
        "entities": [row_dict(e, ["id", "canonical_name", "entity_type", "aliases", "mention_count"])
                     for e in entities],
        "timeline": [row_dict(h, ["id", "action", "detail", "actor", "created_at"]) for h in history],
        "reports": [row_dict(r, ["id", "title", "generation_method", "created_at"]) for r in reports],
    }


@router.post("/events/{event_id}/merge", response_model=EventOut)
def merge_event(event_id: uuid.UUID, body: MergeEventsRequest,
                db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    try:
        event = clustering.merge_events(db, event_id, body.source_event_id, actor=admin.email)
        db.commit()
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    return event


@router.post("/events/{event_id}/split", response_model=EventOut)
def split_event(event_id: uuid.UUID, body: SplitEventRequest,
                db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    try:
        event = clustering.split_articles(db, event_id, body.article_ids, actor=admin.email)
        db.commit()
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    return event