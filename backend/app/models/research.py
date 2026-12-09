"""Research domain: jobs, runs (resumable steps), reports, claims, evidence."""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import Float, ForeignKey, Integer, String, Text, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from ..db import JSONType, UTCDateTime
from .common import Base, TimestampMixin, UUIDMixin

RESEARCH_STEPS = (
    "define_question", "plan", "gather_internal", "identify_primary",
    "gather_evidence", "find_contradictions", "extract_claims", "link_evidence",
    "analyze", "generate_report", "validate_references", "done",
)

EVIDENCE_TYPES = (
    "original_claim", "source_reported", "independent", "contradictory",
    "sensing_analysis", "unverified_hypothesis",
)


class ResearchJob(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "research_jobs"

    owner_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id"), nullable=True, index=True)
    question: Mapped[str] = mapped_column(Text, nullable=False)
    mode: Mapped[str] = mapped_column(String(20), default="quick")  # quick|deep|event|scheduled
    event_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey("events.id"), nullable=True)
    topic_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey("topics.id"), nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="pending", index=True)  # pending|running|completed|failed|paused
    current_step: Mapped[str] = mapped_column(String(50), default="define_question")
    plan: Mapped[dict] = mapped_column(JSONType, default=dict)
    budget_usd: Mapped[float] = mapped_column(Float, default=1.0)
    spent_usd: Mapped[float] = mapped_column(Float, default=0.0)
    error: Mapped[dict | None] = mapped_column(JSONType, nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)


class ResearchRun(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "research_runs"

    job_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("research_jobs.id"), nullable=False, index=True)
    step: Mapped[str] = mapped_column(String(50), nullable=False)
    attempt: Mapped[int] = mapped_column(Integer, default=1)
    status: Mapped[str] = mapped_column(String(20), default="running")  # running|completed|failed
    output: Mapped[dict] = mapped_column(JSONType, default=dict)
    error: Mapped[dict | None] = mapped_column(JSONType, nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)

    __table_args__ = (UniqueConstraint("job_id", "step", "attempt", name="uq_research_runs_step_attempt"),)


class ResearchReport(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "research_reports"

    job_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("research_jobs.id"), nullable=False, index=True)
    owner_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id"), nullable=True, index=True)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    sections: Mapped[dict] = mapped_column(JSONType, default=dict)  # section_name -> markdown
    markdown: Mapped[str] = mapped_column(Text, default="")
    references: Mapped[list] = mapped_column(JSONType, default=list)  # validated article ids + urls
    generation_method: Mapped[str] = mapped_column(String(30), default="extractive")  # extractive|llm
    validation: Mapped[dict] = mapped_column(JSONType, default=dict)


class ResearchClaim(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "research_claims"

    job_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("research_jobs.id"), nullable=False, index=True)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    claim_type: Mapped[str] = mapped_column(String(40), nullable=False)  # EVIDENCE_TYPES
    confidence: Mapped[float] = mapped_column(Float, default=0.5)
    detail: Mapped[dict] = mapped_column(JSONType, default=dict)


class Evidence(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "evidence"

    job_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("research_jobs.id"), nullable=False, index=True)
    article_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey("articles.id"), nullable=True)
    url: Mapped[str] = mapped_column(Text, default="")
    title: Mapped[str] = mapped_column(Text, default="")
    excerpt: Mapped[str] = mapped_column(Text, default="")
    evidence_type: Mapped[str] = mapped_column(String(40), default="source_reported")
    independence: Mapped[str] = mapped_column(String(30), default="unknown")  # primary|independent|unknown
    reliability: Mapped[float] = mapped_column(Float, default=0.5)
    detail: Mapped[dict] = mapped_column(JSONType, default=dict)


class ClaimEvidence(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "claim_evidence"

    claim_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("research_claims.id"), nullable=False, index=True)
    evidence_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("evidence.id"), nullable=False)
    support: Mapped[str] = mapped_column(String(20), default="supports")  # supports|contradicts|context

    __table_args__ = (UniqueConstraint("claim_id", "evidence_id", name="uq_claim_evidence_pair"),)