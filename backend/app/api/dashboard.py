"""Dashboard aggregation + health/readiness checks."""
from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..core.security import get_current_user
from ..db import get_db, utcnow
from ..models.content import Article
from ..models.event import Event
from ..models.intelligence import TrendSnapshot
from ..models.notification import Briefing
from ..models.research import ResearchJob
from ..models.scheduling import TaskRun
from ..models.source import Source
from ..models.user import User
from .serialize import row_dict

router = APIRouter(prefix="/api", tags=["dashboard"])


@router.get("/dashboard")
def dashboard(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    day_ago = utcnow() - timedelta(hours=24)
    events = db.execute(select(Event).where(Event.merged_into_id.is_(None),
                                            Event.last_updated_at >= day_ago)
                        .order_by(Event.importance_score.desc()).limit(8)).scalars().all()
    papers = db.execute(select(Article).where(Article.content_kind == "paper",
                                              Article.duplicate_of_id.is_(None))
                        .order_by(Article.collected_at.desc()).limit(5)).scalars().all()
    repos = db.execute(select(Article).where(Article.content_kind == "repo",
                                             Article.duplicate_of_id.is_(None))
                       .order_by(Article.collected_at.desc()).limit(5)).scalars().all()
    business = db.execute(select(Event).where(Event.category == "business",
                                              Event.merged_into_id.is_(None))
                          .order_by(Event.last_updated_at.desc()).limit(5)).scalars().all()
    trends = db.execute(select(TrendSnapshot).where(
        TrendSnapshot.classification.in_(["emerging", "growing"]))
        .order_by(TrendSnapshot.z_score.desc()).limit(6)).scalars().all()
    briefings = db.execute(select(Briefing).where(Briefing.owner_id.is_(None))
                           .order_by(Briefing.created_at.desc()).limit(3)).scalars().all()
    recent_tasks = db.execute(select(TaskRun).order_by(TaskRun.created_at.desc()).limit(8)).scalars().all()
    return {
        "important_events": [row_dict(e, ["id", "title", "summary", "category", "importance_score",
                                          "verification_status", "last_updated_at", "event_type"]) for e in events],
        "ai_research": [row_dict(a, ["id", "title", "canonical_url", "published_at", "importance_score"]) for a in papers],
        "open_source": [row_dict(a, ["id", "title", "canonical_url", "published_at", "raw_reference"]) for a in repos],
        "startup_events": [row_dict(e, ["id", "title", "summary", "importance_score", "event_type",
                                        "last_updated_at"]) for e in business],
        "trending": [row_dict(t, ["id", "topic", "classification", "z_score", "article_count",
                                  "source_diversity"]) for t in trends],
        "recent_briefings": [row_dict(b, ["id", "kind", "title", "created_at"]) for b in briefings],
        "agent_status": [row_dict(t, ["id", "task_name", "status", "created_at", "finished_at"]) for t in recent_tasks],
        "counts": {
            "articles_24h": db.execute(select(func.count(Article.id)).where(
                Article.collected_at >= day_ago)).scalar_one(),
            "events_24h": db.execute(select(func.count(Event.id)).where(
                Event.first_detected_at >= day_ago)).scalar_one(),
            "active_sources": db.execute(select(func.count(Source.id)).where(
                Source.state == "ACTIVE")).scalar_one(),
            "research_running": db.execute(select(func.count(ResearchJob.id)).where(
                ResearchJob.status.in_(["pending", "running"]))).scalar_one(),
        },
    }