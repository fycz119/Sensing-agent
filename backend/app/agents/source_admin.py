"""Source administration: approval workflow (PART 2.2), policies, seeding."""
from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import utcnow
from ..models.agent import AgentAuditLog
from ..models.source import Source, SourceCandidate, SourceCursor, SourcePolicy
from ..models.user import User
from ..sources.registry import INITIAL_SOURCE_SEEDS

VALID_TRANSITIONS = {
    "DISCOVERED": {"PENDING_REVIEW", "REJECTED"},
    "PENDING_REVIEW": {"APPROVED", "REJECTED"},
    "APPROVED": {"ACTIVE", "PAUSED", "DISABLED"},
    "ACTIVE": {"PAUSED", "DISABLED", "ERROR"},
    "PAUSED": {"ACTIVE", "DISABLED"},
    "ERROR": {"ACTIVE", "PAUSED", "DISABLED"},
    "REJECTED": {"PENDING_REVIEW"},
    "DISABLED": {"PENDING_REVIEW"},
}


def transition_source(db: Session, source: Source, new_state: str, admin: User) -> Source:
    if admin.role != "admin":
        raise PermissionError("Only administrators may change source state")
    allowed = VALID_TRANSITIONS.get(source.state, set())
    if new_state not in allowed:
        raise ValueError(f"Invalid transition {source.state} -> {new_state}")
    old = source.state
    source.state = new_state
    if new_state in ("APPROVED", "ACTIVE") and source.approved_by is None:
        source.approved_by = admin.id
        source.approved_at = utcnow()
    if new_state == "ACTIVE":
        source.failure_count = 0
    db.add(AgentAuditLog(agent_name="source_admin", action=f"source_state:{old}->{new_state}",
                         actor=admin.email, target=str(source.id)))
    db.flush()
    return source


def approve_candidate(db: Session, candidate: SourceCandidate, admin: User,
                      *, adapter_type: str | None = None,
                      config: dict | None = None) -> Source:
    if admin.role != "admin":
        raise PermissionError("Only administrators may approve sources")
    if candidate.state != "PENDING_REVIEW":
        raise ValueError(f"Candidate is {candidate.state}, expected PENDING_REVIEW")
    existing = db.execute(select(Source).where(Source.url == candidate.url)).scalar_one_or_none()
    if existing is not None:
        candidate.state = "APPROVED"
        candidate.promoted_source_id = existing.id
        db.flush()
        return existing
    source = Source(
        name=candidate.name, domain=candidate.domain, url=candidate.url,
        adapter_type=adapter_type or candidate.proposed_method or "rss",
        category=candidate.category, language=candidate.language,
        state="APPROVED", config=config or {"feed_url": candidate.url},
        collection_interval_minutes=candidate.estimated_interval_minutes,
        approved_by=admin.id, approved_at=utcnow(),
    )
    db.add(source)
    db.flush()
    db.add(SourcePolicy(source_id=source.id, access_method="official_api" if source.adapter_type != "rss" else "rss",
                        supported_languages=[candidate.language],
                        terms_status="permitted",
                        authorization_notes=candidate.terms_info))
    db.add(SourceCursor(source_id=source.id, state={}))
    candidate.state = "APPROVED"
    candidate.reviewed_by = admin.id
    candidate.promoted_source_id = source.id
    db.add(AgentAuditLog(agent_name="source_admin", action="candidate_approved",
                         actor=admin.email, target=str(candidate.id),
                         detail={"source_id": str(source.id)}))
    db.flush()
    return source


def reject_candidate(db: Session, candidate: SourceCandidate, admin: User, reason: str = "") -> None:
    if admin.role != "admin":
        raise PermissionError("Only administrators may reject sources")
    candidate.state = "REJECTED"
    candidate.reviewed_by = admin.id
    db.add(AgentAuditLog(agent_name="source_admin", action="candidate_rejected",
                         actor=admin.email, target=str(candidate.id), detail={"reason": reason}))
    db.flush()


def seed_initial_sources(db: Session, admin: User | None = None) -> int:
    """Administrator bootstrap of Tier-1 official sources. Idempotent."""
    created = 0
    for seed in INITIAL_SOURCE_SEEDS:
        exists = db.execute(select(Source).where(Source.url == seed["url"])).scalar_one_or_none()
        if exists is not None:
            continue
        source = Source(
            name=seed["name"], domain=seed["domain"], url=seed["url"],
            adapter_type=seed["adapter_type"], category=seed["category"],
            state="ACTIVE", config=seed.get("config", {}),
            collection_interval_minutes=seed["interval"],
            reliability_weight=seed["reliability"],
            approved_by=admin.id if admin else None,
            approved_at=utcnow() if admin else None,
        )
        db.add(source)
        db.flush()
        db.add(SourcePolicy(
            source_id=source.id,
            access_method="official_api" if seed["adapter_type"] in ("arxiv", "github", "hackernews") else "rss",
            rate_limit_per_minute=20 if seed["adapter_type"] == "arxiv" else 30,
            supported_languages=["en"], terms_status="permitted",
            authorization_notes="Official public API/feed; excerpts only, no full-text redistribution.",
        ))
        db.add(SourceCursor(source_id=source.id, state={}))
        created += 1
    db.flush()
    return created