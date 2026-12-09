"""Source domain: registry, candidates, credentials, cursors, runs, policies."""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import Boolean, Float, ForeignKey, Integer, String, Text, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from ..db import JSONType, UTCDateTime
from .common import Base, TimestampMixin, UUIDMixin

# Source lifecycle states (PART 2.2)
SOURCE_STATES = (
    "DISCOVERED", "PENDING_REVIEW", "APPROVED", "ACTIVE",
    "REJECTED", "PAUSED", "DISABLED", "ERROR",
)


class Source(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "sources"

    name: Mapped[str] = mapped_column(String(255), nullable=False)
    domain: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    url: Mapped[str] = mapped_column(Text, nullable=False)
    adapter_type: Mapped[str] = mapped_column(String(50), nullable=False)  # rss|arxiv|github|hackernews
    category: Mapped[str] = mapped_column(String(100), nullable=False, default="technology")
    language: Mapped[str] = mapped_column(String(16), nullable=False, default="en")
    state: Mapped[str] = mapped_column(String(20), nullable=False, default="PENDING_REVIEW", index=True)
    config: Mapped[dict] = mapped_column(JSONType, default=dict)
    collection_interval_minutes: Mapped[int] = mapped_column(Integer, default=60)
    reliability_weight: Mapped[float] = mapped_column(Float, default=0.7)
    approved_by: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id"), nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    last_success_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    failure_count: Mapped[int] = mapped_column(Integer, default=0)
    health_status: Mapped[str] = mapped_column(String(20), default="unknown")

    __table_args__ = (UniqueConstraint("url", name="uq_sources_url"),)


class SourceCandidate(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "source_candidates"

    name: Mapped[str] = mapped_column(String(255), nullable=False)
    domain: Mapped[str] = mapped_column(String(255), nullable=False)
    url: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[str] = mapped_column(String(100), default="technology")
    language: Mapped[str] = mapped_column(String(16), default="en")
    source_type: Mapped[str] = mapped_column(String(50), default="rss")
    discovery_reason: Mapped[str] = mapped_column(Text, default="")
    proposed_method: Mapped[str] = mapped_column(String(100), default="rss")
    terms_info: Mapped[str] = mapped_column(Text, default="unknown — administrator must verify")
    estimated_interval_minutes: Mapped[int] = mapped_column(Integer, default=60)
    quality_assessment: Mapped[dict] = mapped_column(JSONType, default=dict)
    last_verified_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    state: Mapped[str] = mapped_column(String(20), default="PENDING_REVIEW", index=True)
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id"), nullable=True)
    promoted_source_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)

    __table_args__ = (UniqueConstraint("url", name="uq_source_candidates_url"),)


class SourceCredential(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "source_credentials"

    source_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("sources.id"), nullable=False)
    credential_type: Mapped[str] = mapped_column(String(50), nullable=False)
    # Reference to an environment variable NAME, never the secret value itself.
    env_var_name: Mapped[str] = mapped_column(String(255), nullable=False)
    notes: Mapped[str] = mapped_column(Text, default="")


class SourceCursor(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "source_cursors"

    source_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("sources.id"), nullable=False, unique=True)
    last_success_ts: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    pagination_cursor: Mapped[str | None] = mapped_column(Text, nullable=True)
    etag: Mapped[str | None] = mapped_column(String(255), nullable=True)
    last_modified: Mapped[str | None] = mapped_column(String(255), nullable=True)
    last_run_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    failure_count: Mapped[int] = mapped_column(Integer, default=0)
    state: Mapped[dict] = mapped_column(JSONType, default=dict)


class SourceRun(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "source_runs"

    source_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("sources.id"), nullable=False, index=True)
    started_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="running")  # running|success|partial|failed
    fetched_count: Mapped[int] = mapped_column(Integer, default=0)
    new_article_count: Mapped[int] = mapped_column(Integer, default=0)
    duplicate_count: Mapped[int] = mapped_column(Integer, default=0)
    error: Mapped[dict | None] = mapped_column(JSONType, nullable=True)


class SourcePolicy(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "source_policies"

    source_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("sources.id"), nullable=False, unique=True)
    access_method: Mapped[str] = mapped_column(String(50), default="official_api")
    rate_limit_per_minute: Mapped[int] = mapped_column(Integer, default=10)
    auth_required: Mapped[bool] = mapped_column(Boolean, default=False)
    supported_languages: Mapped[list] = mapped_column(JSONType, default=list)
    retention_days: Mapped[int] = mapped_column(Integer, default=365)
    store_full_text: Mapped[bool] = mapped_column(Boolean, default=False)
    terms_status: Mapped[str] = mapped_column(String(50), default="permitted")  # permitted|restricted|licensed
    authorization_notes: Mapped[str] = mapped_column(Text, default="")