"""Source management + admin-only approval workflow."""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..agents import source_admin
from ..core.security import get_current_user, require_admin
from ..db import get_db
from ..models.source import Source, SourceCandidate, SourceCursor, SourcePolicy, SourceRun
from ..models.user import User
from ..schemas.api import (ApproveCandidateRequest, CandidateOut, RejectRequest,
                           SourceOut, StateTransitionRequest)
from .serialize import row_dict

router = APIRouter(prefix="/api/sources", tags=["sources"])


@router.get("", response_model=list[SourceOut])
def list_sources(state: str | None = None, db: Session = Depends(get_db),
                 user: User = Depends(get_current_user)):
    query = select(Source).order_by(Source.name)
    if state:
        query = query.where(Source.state == state)
    return db.execute(query).scalars().all()


@router.get("/candidates", response_model=list[CandidateOut])
def list_candidates(state: str | None = "PENDING_REVIEW", db: Session = Depends(get_db),
                    admin: User = Depends(require_admin)):
    query = select(SourceCandidate).order_by(SourceCandidate.created_at.desc())
    if state:
        query = query.where(SourceCandidate.state == state)
    return db.execute(query).scalars().all()


@router.post("/candidates/{candidate_id}/approve", response_model=SourceOut)
def approve_candidate(candidate_id: uuid.UUID, body: ApproveCandidateRequest,
                      db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    candidate = db.get(SourceCandidate, candidate_id)
    if candidate is None:
        raise HTTPException(404, "Candidate not found")
    try:
        source = source_admin.approve_candidate(db, candidate, admin,
                                                adapter_type=body.adapter_type, config=body.config)
        db.commit()
    except (ValueError, PermissionError) as exc:
        raise HTTPException(422, str(exc))
    return source


@router.post("/candidates/{candidate_id}/reject")
def reject_candidate(candidate_id: uuid.UUID, body: RejectRequest,
                      db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    candidate = db.get(SourceCandidate, candidate_id)
    if candidate is None:
        raise HTTPException(404, "Candidate not found")
    source_admin.reject_candidate(db, candidate, admin, body.reason)
    db.commit()
    return {"state": candidate.state}


@router.post("/{source_id}/state", response_model=SourceOut)
def transition(source_id: uuid.UUID, body: StateTransitionRequest,
               db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    source = db.get(Source, source_id)
    if source is None:
        raise HTTPException(404, "Source not found")
    try:
        source_admin.transition_source(db, source, body.state, admin)
        db.commit()
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    return source


@router.post("/{source_id}/collect")
def collect_now(source_id: uuid.UUID, db: Session = Depends(get_db),
                admin: User = Depends(require_admin)):
    from ..workers.tasks import collect_source

    result = collect_source.delay(str(source_id))
    return {"queued": True, "result": result.get() if result.ready() else None}


@router.get("/{source_id}/detail")
def source_detail(source_id: uuid.UUID, db: Session = Depends(get_db),
                  user: User = Depends(get_current_user)):
    source = db.get(Source, source_id)
    if source is None:
        raise HTTPException(404, "Source not found")
    policy = db.execute(select(SourcePolicy).where(SourcePolicy.source_id == source_id)).scalar_one_or_none()
    cursor = db.execute(select(SourceCursor).where(SourceCursor.source_id == source_id)).scalar_one_or_none()
    runs = db.execute(select(SourceRun).where(SourceRun.source_id == source_id)
                      .order_by(SourceRun.started_at.desc()).limit(10)).scalars().all()
    return {
        "source": row_dict(source, ["id", "name", "domain", "url", "adapter_type", "category",
                                    "state", "collection_interval_minutes", "reliability_weight",
                                    "last_success_at", "failure_count", "health_status", "config"]),
        "policy": row_dict(policy, ["access_method", "rate_limit_per_minute", "auth_required",
                                    "supported_languages", "retention_days", "store_full_text",
                                    "terms_status", "authorization_notes"]) if policy else None,
        "cursor": row_dict(cursor, ["last_success_ts", "etag", "last_modified", "last_run_at",
                                    "failure_count", "state"]) if cursor else None,
        "runs": [row_dict(r, ["id", "started_at", "finished_at", "status", "fetched_count",
                              "new_article_count", "duplicate_count", "error"]) for r in runs],
    }