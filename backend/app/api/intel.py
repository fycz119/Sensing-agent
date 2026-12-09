"""Topics, intelligence outputs (trends/startups/opportunities), briefings."""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.security import get_current_user
from ..db import get_db
from ..models.intelligence import Opportunity, StartupSignal, TrendSnapshot
from ..models.notification import Briefing
from ..models.user import Topic, TopicKeyword, User
from ..schemas.api import TopicOut, TopicRequest
from .serialize import row_dict

router = APIRouter(prefix="/api", tags=["intel"])


# ---- topics
@router.get("/topics", response_model=list[TopicOut])
def list_topics(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return db.execute(select(Topic).where(
        (Topic.owner_id == user.id) | (Topic.owner_id.is_(None)))).scalars().all()


@router.post("/topics", response_model=TopicOut)
def create_topic(body: TopicRequest, db: Session = Depends(get_db),
                 user: User = Depends(get_current_user)):
    exists = db.execute(select(Topic).where(Topic.owner_id == user.id,
                                            Topic.name == body.name)).scalar_one_or_none()
    if exists:
        raise HTTPException(409, "Topic already exists")
    topic = Topic(owner_id=user.id, name=body.name, taxonomy_path=body.taxonomy_path,
                  description=body.description, is_custom=True)
    db.add(topic)
    db.flush()
    for kw in body.keywords[:20]:
        db.add(TopicKeyword(topic_id=topic.id, keyword=kw))
    db.commit()
    return topic


@router.delete("/topics/{topic_id}")
def delete_topic(topic_id: uuid.UUID, db: Session = Depends(get_db),
                 user: User = Depends(get_current_user)):
    topic = db.get(Topic, topic_id)
    if topic is None:
        raise HTTPException(404, "Topic not found")
    if topic.owner_id != user.id and user.role != "admin":
        raise HTTPException(403, "Not your topic")
    db.query(TopicKeyword).filter_by(topic_id=topic_id).delete()
    db.delete(topic)
    db.commit()
    return {"deleted": True}


# ---- trends / startups / opportunities
@router.get("/trends")
def list_trends(db: Session = Depends(get_db), user: User = Depends(get_current_user),
                classification: str | None = None, limit: int = 50):
    query = select(TrendSnapshot).order_by(TrendSnapshot.created_at.desc(),
                                           TrendSnapshot.z_score.desc()).limit(limit)
    if classification:
        query = query.where(TrendSnapshot.classification == classification)
    return [row_dict(t, ["id", "topic", "window_days", "article_count", "event_count",
                         "source_diversity", "new_entity_count", "baseline_mean", "baseline_std",
                         "z_score", "classification", "rationale", "snapshot_date"])
            for t in db.execute(query).scalars()]


@router.get("/startups")
def list_startup_signals(db: Session = Depends(get_db), user: User = Depends(get_current_user),
                         signal_type: str | None = None, limit: int = 50):
    query = select(StartupSignal).order_by(StartupSignal.created_at.desc()).limit(limit)
    if signal_type:
        query = query.where(StartupSignal.signal_type == signal_type)
    return [row_dict(s, ["id", "signal_type", "company", "product", "market", "founders",
                         "funding_amount_usd", "funding_is_estimate", "investors", "announced_at",
                         "article_id", "confidence", "extraction_method", "detail"])
            for s in db.execute(query).scalars()]


@router.get("/opportunities")
def list_opportunities(db: Session = Depends(get_db), user: User = Depends(get_current_user),
                       limit: int = 50):
    query = select(Opportunity).order_by(Opportunity.created_at.desc()).limit(limit)
    return [row_dict(o, ["id", "title", "opportunity_type", "description", "supporting_signals",
                         "evidence_article_ids", "competitors", "market_assumptions",
                         "technical_feasibility", "commercial_uncertainty", "risks",
                         "validation_experiments", "status", "generation_method",
                         "period_start", "period_end"])
            for o in db.execute(query).scalars()]


# ---- briefings
@router.get("/briefings")
def list_briefings(db: Session = Depends(get_db), user: User = Depends(get_current_user),
                   kind: str | None = None, limit: int = 30):
    query = select(Briefing).where(Briefing.owner_id.is_(None)).order_by(
        Briefing.created_at.desc()).limit(limit)
    if kind:
        query = query.where(Briefing.kind == kind)
    return [row_dict(b, ["id", "kind", "period_start", "period_end", "data_cutoff_at",
                         "title", "generation_method", "created_at"])
            for b in db.execute(query).scalars()]


@router.get("/briefings/{briefing_id}")
def briefing_detail(briefing_id: uuid.UUID, db: Session = Depends(get_db),
                    user: User = Depends(get_current_user)):
    b = db.get(Briefing, briefing_id)
    if b is None:
        raise HTTPException(404, "Briefing not found")
    return row_dict(b, ["id", "kind", "period_start", "period_end", "data_cutoff_at", "title",
                        "markdown", "sections", "item_refs", "generation_method"])