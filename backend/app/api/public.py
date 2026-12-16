"""Public read-only intelligence endpoints.

These routes intentionally require no authentication and expose only
published intelligence outputs. No user, notification, admin or write
surface is reachable from this router.
"""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models.content import Article
from ..models.event import Entity, Event, EventArticle, EventEntity
from ..models.intelligence import Opportunity, StartupSignal, TrendSnapshot
from ..models.notification import Briefing
from ..models.research import ResearchJob, ResearchReport
from ..models.source import Source
from .serialize import row_dict

router = APIRouter(prefix="/api/public", tags=["public"])


@router.get("/overview")
def overview(db: Session = Depends(get_db)):
    counts = {
        "articles": db.scalar(select(func.count()).select_from(Article)) or 0,
        "events": db.scalar(select(func.count()).select_from(Event).where(Event.merged_into_id.is_(None))) or 0,
        "sources": db.scalar(select(func.count()).select_from(Source)) or 0,
        "briefings": db.scalar(select(func.count()).select_from(Briefing).where(Briefing.owner_id.is_(None))) or 0,
        "trends": db.scalar(select(func.count()).select_from(TrendSnapshot)) or 0,
        "startups": db.scalar(select(func.count()).select_from(StartupSignal)) or 0,
        "opportunities": db.scalar(select(func.count()).select_from(Opportunity)) or 0,
        "research_reports": db.scalar(select(func.count()).select_from(ResearchReport)) or 0,
    }
    latest_article = db.scalar(select(func.max(Article.collected_at)))
    latest_event = db.scalar(select(func.max(Event.last_updated_at)))
    latest_briefing = db.scalar(select(func.max(Briefing.created_at)))
    return {
        "counts": counts,
        "latest": {
            "article_collected_at": latest_article,
            "event_updated_at": latest_event,
            "briefing_created_at": latest_briefing,
        },
    }


# ---- briefings
@router.get("/briefings")
def list_briefings(
    db: Session = Depends(get_db),
    kind: str | None = None,
    limit: int = Query(default=20, ge=1, le=50),
):
    query = select(Briefing).where(Briefing.owner_id.is_(None)).order_by(
        Briefing.created_at.desc()).limit(limit)
    if kind:
        query = query.where(Briefing.kind == kind)
    return [row_dict(b, ["id", "kind", "period_start", "period_end", "data_cutoff_at",
                         "title", "generation_method", "created_at"])
            for b in db.execute(query).scalars()]


@router.get("/briefings/{briefing_id}")
def briefing_detail(briefing_id: uuid.UUID, db: Session = Depends(get_db)):
    b = db.get(Briefing, briefing_id)
    if b is None or b.owner_id is not None:
        raise HTTPException(404, "Briefing not found")
    return row_dict(b, ["id", "kind", "period_start", "period_end", "data_cutoff_at", "title",
                        "markdown", "sections", "item_refs", "generation_method", "created_at"])


# ---- events
@router.get("/events")
def list_events(
    db: Session = Depends(get_db),
    category: str | None = None,
    event_type: str | None = None,
    min_importance: float = 0.0,
    q: str | None = None,
    limit: int = Query(default=30, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
):
    query = select(Event).where(Event.merged_into_id.is_(None)).order_by(
        Event.importance_score.desc(), Event.last_updated_at.desc())
    if category:
        query = query.where(Event.category == category)
    if event_type:
        query = query.where(Event.event_type == event_type)
    if min_importance:
        query = query.where(Event.importance_score >= min_importance)
    if q:
        query = query.where(or_(Event.title.ilike(f"%{q}%"), Event.summary.ilike(f"%{q}%")))
    rows = db.execute(query.limit(limit).offset(offset)).scalars().all()
    return [row_dict(e, ["id", "title", "summary", "event_type", "category", "topics",
                         "first_detected_at", "last_updated_at", "importance_score",
                         "confidence", "verification_status"])
            for e in rows]


@router.get("/events/{event_id}")
def event_detail(event_id: uuid.UUID, db: Session = Depends(get_db)):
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
    return {
        "event": row_dict(event, ["id", "title", "summary", "event_type", "category", "topics",
                                  "first_detected_at", "last_updated_at", "importance_score",
                                  "confidence", "verification_status"]),
        "articles": [{"role": l.role, "confidence": l.confidence,
                      **row_dict(a, ["id", "title", "canonical_url", "summary", "published_at",
                                     "content_kind", "importance_score"]),
                      "source": row_dict(s, ["id", "name", "domain"])}
                     for l, a, s in links],
        "entities": [row_dict(e, ["id", "canonical_name", "entity_type", "aliases", "mention_count"])
                     for e in entities],
    }


# ---- intelligence outputs
@router.get("/trends")
def list_trends(
    db: Session = Depends(get_db),
    classification: str | None = None,
    limit: int = Query(default=30, ge=1, le=100),
):
    query = select(TrendSnapshot).order_by(TrendSnapshot.created_at.desc(),
                                           TrendSnapshot.z_score.desc()).limit(limit)
    if classification:
        query = query.where(TrendSnapshot.classification == classification)
    return [row_dict(t, ["id", "topic", "window_days", "article_count", "event_count",
                         "source_diversity", "new_entity_count", "baseline_mean", "baseline_std",
                         "z_score", "classification", "rationale", "snapshot_date"])
            for t in db.execute(query).scalars()]


@router.get("/startups")
def list_startup_signals(
    db: Session = Depends(get_db),
    signal_type: str | None = None,
    limit: int = Query(default=30, ge=1, le=100),
):
    query = select(StartupSignal).order_by(StartupSignal.created_at.desc()).limit(limit)
    if signal_type:
        query = query.where(StartupSignal.signal_type == signal_type)
    return [row_dict(s, ["id", "signal_type", "company", "product", "market", "founders",
                         "funding_amount_usd", "funding_is_estimate", "investors", "announced_at",
                         "article_id", "confidence", "extraction_method", "detail"])
            for s in db.execute(query).scalars()]


@router.get("/opportunities")
def list_opportunities(
    db: Session = Depends(get_db),
    limit: int = Query(default=30, ge=1, le=100),
):
    query = select(Opportunity).order_by(Opportunity.created_at.desc()).limit(limit)
    return [row_dict(o, ["id", "title", "opportunity_type", "description", "supporting_signals",
                         "evidence_article_ids", "competitors", "market_assumptions",
                         "technical_feasibility", "commercial_uncertainty", "risks",
                         "validation_experiments", "status", "generation_method",
                         "period_start", "period_end"])
            for o in db.execute(query).scalars()]


# ---- research reports
@router.get("/research")
def list_research_reports(
    db: Session = Depends(get_db),
    limit: int = Query(default=20, ge=1, le=50),
):
    rows = db.execute(
        select(ResearchReport, ResearchJob)
        .join(ResearchJob, ResearchJob.id == ResearchReport.job_id)
        .where(ResearchJob.status == "completed")
        .order_by(ResearchReport.created_at.desc())
        .limit(limit)
    ).all()
    return [{
        **row_dict(r, ["id", "title", "generation_method", "created_at"]),
        "question": j.question,
        "mode": j.mode,
        "finished_at": j.finished_at,
        "reference_count": len(r.references or []),
    } for r, j in rows]


@router.get("/research/{report_id}")
def research_report_detail(report_id: uuid.UUID, db: Session = Depends(get_db)):
    report = db.get(ResearchReport, report_id)
    if report is None:
        raise HTTPException(404, "Report not found")
    job = db.get(ResearchJob, report.job_id)
    if job is None or job.status != "completed":
        raise HTTPException(404, "Report not found")
    return {
        **row_dict(report, ["id", "title", "markdown", "references", "generation_method",
                            "validation", "created_at"]),
        "question": job.question,
        "mode": job.mode,
        "finished_at": job.finished_at,
    }
