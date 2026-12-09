"""Intelligence outputs: trend snapshots, startup signals, opportunities."""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import Float, ForeignKey, Integer, String, Text, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from ..db import JSONType, UTCDateTime
from .common import Base, TimestampMixin, UUIDMixin


class TrendSnapshot(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "trend_snapshots"

    topic: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    window_days: Mapped[int] = mapped_column(Integer, default=7)
    article_count: Mapped[int] = mapped_column(Integer, default=0)
    event_count: Mapped[int] = mapped_column(Integer, default=0)
    source_diversity: Mapped[int] = mapped_column(Integer, default=0)
    new_entity_count: Mapped[int] = mapped_column(Integer, default=0)
    baseline_mean: Mapped[float] = mapped_column(Float, default=0.0)
    baseline_std: Mapped[float] = mapped_column(Float, default=0.0)
    z_score: Mapped[float] = mapped_column(Float, default=0.0)
    classification: Mapped[str] = mapped_column(String(30), default="insufficient_data")
    # emerging|growing|established|declining|spike|stable|insufficient_data
    rationale: Mapped[dict] = mapped_column(JSONType, default=dict)
    snapshot_date: Mapped[str] = mapped_column(String(10), nullable=False, index=True)

    __table_args__ = (UniqueConstraint("topic", "window_days", "snapshot_date", name="uq_trend_snapshots_topic_window_date"),)


class StartupSignal(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "startup_signals"

    signal_type: Mapped[str] = mapped_column(String(50), nullable=False, index=True)  # launch|funding|acquisition|product|expansion
    company: Mapped[str] = mapped_column(String(255), default="")
    product: Mapped[str] = mapped_column(String(255), default="")
    market: Mapped[str] = mapped_column(String(255), default="")
    founders: Mapped[list] = mapped_column(JSONType, default=list)
    funding_amount_usd: Mapped[float | None] = mapped_column(Float, nullable=True)  # only if explicitly announced
    funding_is_estimate: Mapped[bool] = mapped_column(default=False)
    investors: Mapped[list] = mapped_column(JSONType, default=list)
    announced_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    article_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("articles.id"), nullable=False)
    confidence: Mapped[float] = mapped_column(Float, default=0.5)
    extraction_method: Mapped[str] = mapped_column(String(30), default="rules")
    detail: Mapped[dict] = mapped_column(JSONType, default=dict)

    __table_args__ = (UniqueConstraint("article_id", "signal_type", "company", name="uq_startup_signals_article_type_company"),)


class Opportunity(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "opportunities"

    title: Mapped[str] = mapped_column(Text, nullable=False)
    opportunity_type: Mapped[str] = mapped_column(String(50), default="technology_gap")
    description: Mapped[str] = mapped_column(Text, default="")
    supporting_signals: Mapped[list] = mapped_column(JSONType, default=list)
    evidence_article_ids: Mapped[list] = mapped_column(JSONType, default=list)
    competitors: Mapped[list] = mapped_column(JSONType, default=list)
    market_assumptions: Mapped[list] = mapped_column(JSONType, default=list)
    technical_feasibility: Mapped[str] = mapped_column(Text, default="")
    commercial_uncertainty: Mapped[str] = mapped_column(Text, default="")
    risks: Mapped[list] = mapped_column(JSONType, default=list)
    validation_experiments: Mapped[list] = mapped_column(JSONType, default=list)
    status: Mapped[str] = mapped_column(String(30), default="unvalidated")  # never "proven" without evidence
    generation_method: Mapped[str] = mapped_column(String(30), default="template")
    period_start: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    period_end: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)