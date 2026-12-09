"""Notification domain: briefings, notifications, preferences, delivery attempts."""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import Boolean, ForeignKey, Integer, String, Text, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from ..db import JSONType, UTCDateTime
from .common import Base, TimestampMixin, UUIDMixin


class Briefing(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "briefings"

    kind: Mapped[str] = mapped_column(String(50), nullable=False, index=True)  # daily_global|daily_ai|daily_startup|weekly_trends|weekly_opportunities
    period_start: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    period_end: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    data_cutoff_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    markdown: Mapped[str] = mapped_column(Text, default="")
    sections: Mapped[dict] = mapped_column(JSONType, default=dict)
    item_refs: Mapped[list] = mapped_column(JSONType, default=list)  # event/article ids
    generation_method: Mapped[str] = mapped_column(String(30), default="template")
    owner_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id"), nullable=True, index=True)

    __table_args__ = (UniqueConstraint("kind", "period_start", "owner_id", name="uq_briefings_kind_period_owner"),)


class Notification(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "notifications"

    user_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id"), nullable=False, index=True)
    kind: Mapped[str] = mapped_column(String(50), nullable=False)  # briefing|event_alert|system
    title: Mapped[str] = mapped_column(Text, nullable=False)
    body: Mapped[str] = mapped_column(Text, default="")
    ref_type: Mapped[str] = mapped_column(String(30), default="")
    ref_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    dedup_key: Mapped[str] = mapped_column(String(255), nullable=False, unique=True)
    read_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)


class NotificationPreference(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "notification_preferences"

    user_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id"), nullable=False, unique=True)
    email_enabled: Mapped[bool] = mapped_column(Boolean, default=False)  # explicit opt-in required
    email_address: Mapped[str] = mapped_column(String(255), default="")
    daily_briefing: Mapped[bool] = mapped_column(Boolean, default=True)
    weekly_report: Mapped[bool] = mapped_column(Boolean, default=True)
    event_alerts: Mapped[bool] = mapped_column(Boolean, default=False)
    event_alert_min_score: Mapped[int] = mapped_column(Integer, default=80)
    timezone: Mapped[str] = mapped_column(String(64), default="UTC")


class DeliveryAttempt(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "delivery_attempts"

    notification_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("notifications.id"), nullable=False, index=True)
    channel: Mapped[str] = mapped_column(String(30), default="email")
    attempt: Mapped[int] = mapped_column(Integer, default=1)
    status: Mapped[str] = mapped_column(String(20), default="pending")  # pending|sent|failed|skipped
    error: Mapped[str] = mapped_column(Text, default="")
    delivered_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)