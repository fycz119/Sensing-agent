"""Research workspace endpoints."""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import PlainTextResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.security import get_current_user
from ..db import get_db
from ..models.research import (ClaimEvidence, Evidence, ResearchClaim, ResearchJob,
                               ResearchReport, ResearchRun)
from ..models.user import User
from ..schemas.api import ResearchJobOut, ResearchJobRequest
from .serialize import row_dict

router = APIRouter(prefix="/api/research", tags=["research"])


def _own_job(db: Session, job_id: uuid.UUID, user: User) -> ResearchJob:
    job = db.get(ResearchJob, job_id)
    if job is None:
        raise HTTPException(404, "Job not found")
    if job.owner_id is not None and job.owner_id != user.id and user.role != "admin":
        raise HTTPException(403, "Not your research job")
    return job


@router.post("/jobs", response_model=ResearchJobOut)
def create_job(body: ResearchJobRequest, db: Session = Depends(get_db),
               user: User = Depends(get_current_user)):
    job = ResearchJob(owner_id=user.id, question=body.question, mode=body.mode,
                      event_id=body.event_id, topic_id=body.topic_id,
                      budget_usd=body.budget_usd)
    db.add(job)
    db.commit()
    return job


@router.get("/jobs", response_model=list[ResearchJobOut])
def list_jobs(db: Session = Depends(get_db), user: User = Depends(get_current_user),
            limit: int = 50):
    query = select(ResearchJob).order_by(ResearchJob.created_at.desc()).limit(limit)
    if user.role != "admin":
        query = query.where(ResearchJob.owner_id == user.id)
    return db.execute(query).scalars().all()


@router.get("/jobs/{job_id}")
def job_detail(job_id: uuid.UUID, db: Session = Depends(get_db),
               user: User = Depends(get_current_user)):
    job = _own_job(db, job_id, user)
    runs = db.execute(select(ResearchRun).where(ResearchRun.job_id == job_id)
                      .order_by(ResearchRun.created_at)).scalars().all()
    claims = db.execute(select(ResearchClaim).where(ResearchClaim.job_id == job_id)).scalars().all()
    evidence = db.execute(select(Evidence).where(Evidence.job_id == job_id)).scalars().all()
    report = db.execute(select(ResearchReport).where(ResearchReport.job_id == job_id)
                        .order_by(ResearchReport.created_at.desc())).scalars().first()
    claim_links = []
    for claim in claims:
        links = db.execute(select(ClaimEvidence).where(ClaimEvidence.claim_id == claim.id)).scalars().all()
        claim_links.append({
            "claim": row_dict(claim, ["id", "text", "claim_type", "confidence", "detail"]),
            "evidence_ids": [str(l.evidence_id) for l in links],
            "support": {str(l.evidence_id): l.support for l in links},
        })
    return {
        "job": row_dict(job, ["id", "question", "mode", "event_id", "status", "current_step",
                              "plan", "budget_usd", "spent_usd", "error", "created_at", "finished_at"]),
        "steps": [row_dict(r, ["id", "step", "attempt", "status", "output", "error", "finished_at"])
                  for r in runs],
        "claims": claim_links,
        "evidence": [row_dict(e, ["id", "article_id", "url", "title", "excerpt", "evidence_type",
                                  "independence", "reliability", "detail"]) for e in evidence],
        "report": row_dict(report, ["id", "title", "sections", "markdown", "references",
                                    "generation_method", "validation"]) if report else None,
    }


@router.post("/jobs/{job_id}/run", response_model=ResearchJobOut)
def run_job(job_id: uuid.UUID, db: Session = Depends(get_db),
            user: User = Depends(get_current_user)):
    job = _own_job(db, job_id, user)
    if job.status == "completed":
        return job
    from ..config import get_settings
    from ..workers.tasks import run_research

    if get_settings().celery_task_always_eager:
        run_research.apply(kwargs={"job_id": str(job_id)})
        db.expire_all()
        return db.get(ResearchJob, job_id)
    job.status = "pending"
    db.commit()
    run_research.delay(str(job_id))
    return job


@router.get("/jobs/{job_id}/report.md", response_class=PlainTextResponse)
def export_markdown(job_id: uuid.UUID, db: Session = Depends(get_db),
                    user: User = Depends(get_current_user)):
    _own_job(db, job_id, user)
    report = db.execute(select(ResearchReport).where(ResearchReport.job_id == job_id)
                        .order_by(ResearchReport.created_at.desc())).scalars().first()
    if report is None:
        raise HTTPException(404, "No report yet")
    return PlainTextResponse(report.markdown, media_type="text/markdown",
                             headers={"Content-Disposition": f'attachment; filename="report-{job_id}.md"'})