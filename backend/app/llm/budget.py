"""Token usage tracking, cost records and budget enforcement (PART 11)."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..models.llm import LLMCostRecord, LLMUsage
from .provider import BudgetExceededError, LLMResponse


def today_utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def spent_today(db: Session) -> float:
    total = db.execute(
        select(func.coalesce(func.sum(LLMUsage.cost_usd), 0.0)).where(LLMUsage.usage_date == today_utc())
    ).scalar_one()
    return float(total)


def spent_for_job(db: Session, job_id: uuid.UUID) -> float:
    total = db.execute(
        select(func.coalesce(func.sum(LLMUsage.cost_usd), 0.0)).where(LLMUsage.job_id == job_id)
    ).scalar_one()
    return float(total)


def check_budget(db: Session, *, job_id: uuid.UUID | None = None,
                 per_task_limit: float | None = None) -> None:
    settings = get_settings()
    if spent_today(db) >= settings.daily_llm_budget_usd:
        raise BudgetExceededError(
            f"Daily LLM budget exhausted (${settings.daily_llm_budget_usd:.2f})")
    if job_id is not None:
        limit = per_task_limit if per_task_limit is not None else settings.per_task_budget_usd
        if spent_for_job(db, job_id) >= limit:
            raise BudgetExceededError(f"Per-task budget exhausted (${limit:.2f})")


def record_usage(db: Session, response: LLMResponse, *, purpose: str,
                 agent_name: str = "", job_id: uuid.UUID | None = None,
                 status: str = "ok") -> LLMUsage:
    usage = LLMUsage(
        provider=response.provider, model=response.model, purpose=purpose,
        job_id=job_id, agent_name=agent_name,
        input_tokens=response.input_tokens, output_tokens=response.output_tokens,
        cost_usd=response.cost_usd, usage_date=today_utc(),
        latency_ms=response.latency_ms, status=status,
    )
    db.add(usage)
    _update_cost_record(db, response)
    db.flush()
    return usage


def record_failure(db: Session, *, provider: str, model: str, purpose: str,
                   agent_name: str = "", job_id: uuid.UUID | None = None) -> None:
    db.add(LLMUsage(provider=provider, model=model, purpose=purpose, job_id=job_id,
                    agent_name=agent_name, usage_date=today_utc(), status="failed"))
    db.flush()


def _update_cost_record(db: Session, response: LLMResponse) -> None:
    date = today_utc()
    record = db.execute(
        select(LLMCostRecord).where(LLMCostRecord.usage_date == date, LLMCostRecord.provider == response.provider)
    ).scalar_one_or_none()
    if record is None:
        record = LLMCostRecord(usage_date=date, provider=response.provider,
                               total_cost_usd=0.0, total_calls=0)
        db.add(record)
        db.flush()
    record.total_cost_usd = round(record.total_cost_usd + response.cost_usd, 6)
    record.total_calls += 1


def tracked_complete(db: Session, provider, messages: list[dict], *, purpose: str,
                     agent_name: str = "", job_id: uuid.UUID | None = None,
                     max_tokens: int = 1024, temperature: float = 0.2,
                     json_mode: bool = False, per_task_limit: float | None = None) -> LLMResponse:
    """Budget-checked, usage-tracked completion. Raises BudgetExceededError/LLMError."""
    check_budget(db, job_id=job_id, per_task_limit=per_task_limit)
    try:
        response = provider.complete(messages, max_tokens=max_tokens,
                                     temperature=temperature, json_mode=json_mode)
    except Exception:
        record_failure(db, provider=provider.name, model=getattr(provider, "model", ""),
                       purpose=purpose, agent_name=agent_name, job_id=job_id)
        raise
    record_usage(db, response, purpose=purpose, agent_name=agent_name, job_id=job_id)
    return response