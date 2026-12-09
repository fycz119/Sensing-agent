"""Admin dashboard: agent/task history, queues, usage, costs, budgets, health."""
from __future__ import annotations

import uuid
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..core.security import require_admin
from ..db import get_db, utcnow
from ..llm.budget import spent_today, today_utc
from ..models.agent import AgentAuditLog, AgentBudget, AgentRun
from ..models.llm import LLMCostRecord, LLMUsage
from ..models.scheduling import DeadLetterTask, OutboxEvent, TaskRun
from ..models.source import Source, SourceCandidate
from ..models.user import User
from ..schemas.api import BudgetUpdateRequest
from .serialize import row_dict

router = APIRouter(prefix="/api/admin", tags=["admin"])


@router.get("/overview")
def overview(db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    day_ago = utcnow() - timedelta(hours=24)
    return {
        "sources": {
            "active": db.execute(select(func.count(Source.id)).where(Source.state == "ACTIVE")).scalar_one(),
            "pending_candidates": db.execute(select(func.count(SourceCandidate.id)).where(
                SourceCandidate.state == "PENDING_REVIEW")).scalar_one(),
            "error": db.execute(select(func.count(Source.id)).where(Source.state == "ERROR")).scalar_one(),
        },
        "tasks_24h": {
            "success": db.execute(select(func.count(TaskRun.id)).where(
                TaskRun.status == "success", TaskRun.created_at >= day_ago)).scalar_one(),
            "failed": db.execute(select(func.count(TaskRun.id)).where(
                TaskRun.status.in_(["failed", "dead"]), TaskRun.created_at >= day_ago)).scalar_one(),
        },
        "dead_letters": db.execute(select(func.count(DeadLetterTask.id)).where(
            DeadLetterTask.replayed_at.is_(None))).scalar_one(),
        "outbox_pending": db.execute(select(func.count(OutboxEvent.id)).where(
            OutboxEvent.published_at.is_(None))).scalar_one(),
        "llm": {
            "spent_today_usd": round(spent_today(db), 4),
            "calls_today": db.execute(select(func.count(LLMUsage.id)).where(
                LLMUsage.usage_date == today_utc())).scalar_one(),
        },
    }


@router.get("/agent-runs")
def agent_runs(db: Session = Depends(get_db), admin: User = Depends(require_admin),
               limit: int = 50):
    runs = db.execute(select(AgentRun).order_by(AgentRun.started_at.desc()).limit(limit)).scalars().all()
    return [row_dict(r, ["id", "agent_name", "trigger", "status", "input", "output",
                         "started_at", "finished_at", "error"]) for r in runs]


@router.get("/task-runs")
def task_runs(db: Session = Depends(get_db), admin: User = Depends(require_admin),
              status: str | None = None, limit: int = 50):
    query = select(TaskRun).order_by(TaskRun.created_at.desc()).limit(limit)
    if status:
        query = query.where(TaskRun.status == status)
    return [row_dict(r, ["id", "task_name", "idempotency_key", "status", "attempt", "args",
                         "result", "error", "data_cutoff_at", "created_at", "finished_at"])
            for r in db.execute(query).scalars()]


@router.get("/dead-letters")
def dead_letters(db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    return [row_dict(d, ["id", "task_name", "args", "error", "attempts", "replayed_at", "created_at"])
            for d in db.execute(select(DeadLetterTask).order_by(
                DeadLetterTask.created_at.desc()).limit(100)).scalars()]


@router.post("/dead-letters/{dead_letter_id}/replay")
def replay(dead_letter_id: uuid.UUID, db: Session = Depends(get_db),
           admin: User = Depends(require_admin)):
    from ..workers.tasks import replay_dead_letter

    try:
        return replay_dead_letter(str(dead_letter_id))
    except ValueError as exc:
        raise HTTPException(404, str(exc))


@router.get("/llm-usage")
def llm_usage(db: Session = Depends(get_db), admin: User = Depends(require_admin),
              days: int = 7):
    since = (utcnow() - timedelta(days=days)).strftime("%Y-%m-%d")
    usage = db.execute(select(LLMUsage).where(LLMUsage.usage_date >= since)
                       .order_by(LLMUsage.created_at.desc()).limit(200)).scalars().all()
    costs = db.execute(select(LLMCostRecord).where(LLMCostRecord.usage_date >= since)
                       .order_by(LLMCostRecord.usage_date.desc())).scalars().all()
    return {
        "usage": [row_dict(u, ["id", "provider", "model", "purpose", "agent_name", "input_tokens",
                               "output_tokens", "cost_usd", "usage_date", "latency_ms", "status"])
                  for u in usage],
        "daily_costs": [row_dict(c, ["usage_date", "provider", "total_cost_usd", "total_calls"])
                        for c in costs],
    }


@router.get("/budgets")
def get_budgets(db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    from ..config import get_settings

    settings = get_settings()
    agents = db.execute(select(AgentBudget)).scalars().all()
    return {
        "global_daily_usd": settings.daily_llm_budget_usd,
        "global_per_task_usd": settings.per_task_budget_usd,
        "spent_today_usd": round(spent_today(db), 4),
        "agents": [row_dict(a, ["agent_name", "daily_usd_limit", "per_run_usd_limit",
                                "spent_today_usd", "budget_date"]) for a in agents],
    }


@router.put("/budgets")
def update_budgets(body: BudgetUpdateRequest, db: Session = Depends(get_db),
                   admin: User = Depends(require_admin)):
    """Per-agent budgets are durable; global limits come from env config."""
    if body.agent_name:
        budget = db.execute(select(AgentBudget).where(
            AgentBudget.agent_name == body.agent_name)).scalar_one_or_none()
        if budget is None:
            budget = AgentBudget(agent_name=body.agent_name)
            db.add(budget)
        if body.daily_usd_limit is not None:
            budget.daily_usd_limit = body.daily_usd_limit
        if body.per_run_usd_limit is not None:
            budget.per_run_usd_limit = body.per_run_usd_limit
        db.add(AgentAuditLog(agent_name="admin", action="budget_updated", actor=admin.email,
                             target=body.agent_name, detail=body.model_dump()))
        db.commit()
        return {"updated": body.agent_name}
    raise HTTPException(422, "Global budgets are set via environment configuration (SENSING_DAILY_LLM_BUDGET_USD)")


@router.get("/audit-logs")
def audit_logs(db: Session = Depends(get_db), admin: User = Depends(require_admin),
               limit: int = 100):
    return [row_dict(a, ["id", "agent_name", "action", "actor", "target", "detail", "created_at"])
            for a in db.execute(select(AgentAuditLog).order_by(
                AgentAuditLog.created_at.desc()).limit(limit)).scalars()]


@router.post("/seed-sources")
def seed_sources(db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    from ..agents.source_admin import seed_initial_sources

    created = seed_initial_sources(db, admin)
    db.commit()
    return {"created": created}


@router.post("/trigger/{task_name}")
def trigger_task(task_name: str, db: Session = Depends(get_db),
                 admin: User = Depends(require_admin)):
    from ..workers.celery_app import celery_app

    allowed = {"sensing.collect_all", "sensing.rescore_events", "sensing.compute_trends",
               "sensing.startup_intelligence", "sensing.opportunity_analysis",
               "sensing.discover_sources", "sensing.publish_outbox", "sensing.source_health",
               "sensing.important_event_research", "sensing.retry_deliveries"}
    if task_name not in allowed:
        raise HTTPException(422, f"Task not triggerable: {task_name}")
    task = celery_app.tasks[task_name]
    result = task.apply() if celery_app.conf.task_always_eager else task.delay()
    return {"triggered": task_name, "result": result.get() if result.ready() else "queued"}