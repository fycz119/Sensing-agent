"""Scheduling domain: durable job state, task runs, dead letters, outbox."""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import ForeignKey, Integer, String, Text, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from ..db import JSONType, UTCDateTime
from .common import Base, TimestampMixin, UUIDMixin


class ScheduledJob(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "scheduled_jobs"

    name: Mapped[str] = mapped_column(String(100), nullable=False, unique=True)
    task_path: Mapped[str] = mapped_column(String(255), nullable=False)
    interval_seconds: Mapped[int] = mapped_column(Integer, default=3600)
    enabled: Mapped[bool] = mapped_column(default=True)
    last_run_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    last_status: Mapped[str] = mapped_column(String(20), default="never")
    config: Mapped[dict] = mapped_column(JSONType, default=dict)


class TaskRun(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "task_runs"

    task_name: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    idempotency_key: Mapped[str | None] = mapped_column(String(255), nullable=True, unique=True)
    status: Mapped[str] = mapped_column(String(20), default="running", index=True)  # running|success|failed|dead
    attempt: Mapped[int] = mapped_column(Integer, default=1)
    args: Mapped[dict] = mapped_column(JSONType, default=dict)
    result: Mapped[dict] = mapped_column(JSONType, default=dict)
    error: Mapped[dict | None] = mapped_column(JSONType, nullable=True)
    data_cutoff_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)


class TaskEvent(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "task_events"

    task_run_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("task_runs.id"), nullable=False, index=True)
    event: Mapped[str] = mapped_column(String(50), nullable=False)
    detail: Mapped[dict] = mapped_column(JSONType, default=dict)


class DeadLetterTask(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "dead_letter_tasks"

    task_name: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    args: Mapped[dict] = mapped_column(JSONType, default=dict)
    error: Mapped[dict] = mapped_column(JSONType, default=dict)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    replayed_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)


class OutboxEvent(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "outbox_events"

    topic: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    payload: Mapped[dict] = mapped_column(JSONType, default=dict)
    published_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True, index=True)
    dedup_key: Mapped[str | None] = mapped_column(String(255), nullable=True, unique=True)