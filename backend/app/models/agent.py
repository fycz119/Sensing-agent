"""Agent domain: runs, steps, permissions, budgets, audit logs."""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import Float, ForeignKey, Integer, String, Text, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from ..db import JSONType, UTCDateTime
from .common import Base, TimestampMixin, UUIDMixin


class AgentRun(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "agent_runs"

    agent_name: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    trigger: Mapped[str] = mapped_column(String(50), default="schedule")  # schedule|manual|event
    status: Mapped[str] = mapped_column(String(20), default="running", index=True)
    input: Mapped[dict] = mapped_column(JSONType, default=dict)
    output: Mapped[dict] = mapped_column(JSONType, default=dict)
    started_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    error: Mapped[dict | None] = mapped_column(JSONType, nullable=True)


class AgentStep(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "agent_steps"

    run_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("agent_runs.id"), nullable=False, index=True)
    step_name: Mapped[str] = mapped_column(String(100), nullable=False)
    sequence: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(20), default="completed")
    detail: Mapped[dict] = mapped_column(JSONType, default=dict)


class AgentPermission(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "agent_permissions"

    agent_name: Mapped[str] = mapped_column(String(50), nullable=False)
    tool_name: Mapped[str] = mapped_column(String(100), nullable=False)
    allowed: Mapped[bool] = mapped_column(default=True)
    constraints: Mapped[dict] = mapped_column(JSONType, default=dict)

    __table_args__ = (UniqueConstraint("agent_name", "tool_name", name="uq_agent_permissions_pair"),)


class AgentBudget(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "agent_budgets"

    agent_name: Mapped[str] = mapped_column(String(50), nullable=False, unique=True)
    daily_usd_limit: Mapped[float] = mapped_column(Float, default=1.0)
    per_run_usd_limit: Mapped[float] = mapped_column(Float, default=0.5)
    spent_today_usd: Mapped[float] = mapped_column(Float, default=0.0)
    budget_date: Mapped[str] = mapped_column(String(10), default="")


class AgentAuditLog(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "agent_audit_logs"

    agent_name: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    action: Mapped[str] = mapped_column(String(100), nullable=False)
    actor: Mapped[str] = mapped_column(String(100), default="system")
    target: Mapped[str] = mapped_column(Text, default="")
    detail: Mapped[dict] = mapped_column(JSONType, default=dict)