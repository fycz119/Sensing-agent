"""Celery tasks with durable TaskRun state, idempotency, bounded retries,
dead-letter handling and transactional outbox publication (PART 14)."""
from __future__ import annotations

import uuid
from datetime import timedelta

from sqlalchemy import select

from ..core.logging import get_logger
from ..db import session_scope, utcnow
from ..models.scheduling import DeadLetterTask, OutboxEvent, TaskEvent, TaskRun
from .celery_app import celery_app

log = get_logger(__name__)

MAX_ATTEMPTS = 3


def _execute_tracked(task_name: str, fn, *, idempotency_key: str | None = None,
                     args: dict | None = None) -> dict:
    """Persist task state around execution. Idempotency enforced by unique key."""
    db = session_scope()
    try:
        if idempotency_key:
            existing = db.execute(select(TaskRun).where(
                TaskRun.idempotency_key == idempotency_key)).scalar_one_or_none()
            if existing is not None and existing.status == "success":
                return {"skipped": True, "reason": "already completed", "task_run_id": str(existing.id)}
            run = existing or TaskRun(task_name=task_name, idempotency_key=idempotency_key)
        else:
            run = TaskRun(task_name=task_name)
        is_new = run.id is None
        run.status = "running"
        run.attempt = 1 if is_new else (run.attempt or 0) + 1
        run.args = args or {}
        if is_new:
            db.add(run)
        db.flush()
        run_id = run.id
        db.commit()
        try:
            result = fn(db)
            run = db.get(TaskRun, run_id)
            run.status = "success"
            run.result = result if isinstance(result, dict) else {"value": str(result)}
            run.data_cutoff_at = utcnow()
            run.finished_at = utcnow()
            db.add(TaskEvent(task_run_id=run_id, event="completed"))
            db.commit()
            return {"skipped": False, "task_run_id": str(run_id), **run.result}
        except Exception as exc:
            db.rollback()
            run = db.get(TaskRun, run_id)
            error = {"type": type(exc).__name__, "message": str(exc)[:500]}
            run.error = error
            db.add(TaskEvent(task_run_id=run_id, event="failed", detail=error))
            if run.attempt >= MAX_ATTEMPTS:
                run.status = "dead"
                db.add(DeadLetterTask(task_name=task_name, args=args or {},
                                      error=error, attempts=run.attempt))
            else:
                run.status = "failed"
            run.finished_at = utcnow()
            db.commit()
            log.error("task failed", extra={"task_id": str(run_id),
                                            "extra_data": {"task": task_name, **error}})
            return {"skipped": False, "task_run_id": str(run_id), "error": error,
                    "dead": run.attempt >= MAX_ATTEMPTS}
    finally:
        db.close()


def enqueue_outbox(db, topic: str, payload: dict, dedup_key: str | None = None) -> None:
    """Transactional outbox: write intent in the same transaction as the data."""
    if dedup_key:
        exists = db.execute(select(OutboxEvent).where(OutboxEvent.dedup_key == dedup_key)).scalar_one_or_none()
        if exists:
            return
    db.add(OutboxEvent(topic=topic, payload=payload, dedup_key=dedup_key))


# ------------------------------------------------------------------ tasks

@celery_app.task(name="sensing.collect_source")
def collect_source(source_id: str) -> dict:
    from ..agents.ingestion import run_source

    def fn(db):
        run = run_source(db, uuid.UUID(source_id))
        return {"status": run.status, "new_articles": run.new_article_count}
    return _execute_tracked("collect_source", fn, args={"source_id": source_id})


@celery_app.task(name="sensing.collect_all")
def collect_all(adapter_type: str | None = None) -> dict:
    from ..agents.ingestion import run_all_active_sources

    return _execute_tracked("collect_all", lambda db: run_all_active_sources(db, adapter_type=adapter_type),
                            args={"adapter_type": adapter_type})


@celery_app.task(name="sensing.rescore_events")
def rescore_events() -> dict:
    from ..agents.scoring import rescore_recent_events

    return _execute_tracked("rescore_events",
                            lambda db: {"rescored": rescore_recent_events(db)})


@celery_app.task(name="sensing.source_health")
def source_health() -> dict:
    from ..models.source import Source
    from ..sources import get_adapter

    def fn(db):
        checked = unhealthy = 0
        for source in db.execute(select(Source).where(Source.state.in_(["ACTIVE", "ERROR"]))).scalars():
            try:
                adapter = get_adapter(source.adapter_type, source.config)
                result = adapter.health_check()
                source.health_status = "healthy" if result["healthy"] else "degraded"
                if not result["healthy"]:
                    unhealthy += 1
            except Exception:
                source.health_status = "error"
                unhealthy += 1
            checked += 1
        db.commit()
        return {"checked": checked, "unhealthy": unhealthy}
    return _execute_tracked("source_health", fn)


@celery_app.task(name="sensing.run_research")
def run_research(job_id: str) -> dict:
    from ..agents.research import run_research_job

    def fn(db):
        job = run_research_job(db, uuid.UUID(job_id))
        return {"status": job.status, "step": job.current_step}
    return _execute_tracked("run_research", fn, args={"job_id": job_id})


@celery_app.task(name="sensing.important_event_research")
def important_event_research() -> dict:
    """Trigger event research for high-importance events without a report."""
    from ..models.event import Event
    from ..models.research import ResearchJob

    def fn(db):
        cutoff = utcnow() - timedelta(hours=48)
        events = db.execute(select(Event).where(
            Event.importance_score >= 75, Event.last_updated_at >= cutoff,
            Event.merged_into_id.is_(None)).order_by(Event.importance_score.desc()).limit(3)).scalars().all()
        created = 0
        for event in events:
            exists = db.execute(select(ResearchJob).where(ResearchJob.event_id == event.id)).first()
            if exists:
                continue
            job = ResearchJob(question=f"What happened and why does it matter: {event.title}",
                              mode="event", event_id=event.id, status="pending")
            db.add(job)
            db.flush()
            enqueue_outbox(db, "research.requested", {"job_id": str(job.id)},
                           dedup_key=f"research:event:{event.id}")
            created += 1
        db.commit()
        return {"jobs_created": created}
    return _execute_tracked("important_event_research", fn)


@celery_app.task(name="sensing.startup_intelligence")
def startup_intelligence() -> dict:
    from ..agents.startups import detect_startup_signals

    return _execute_tracked("startup_intelligence",
                            lambda db: {"signals": len(detect_startup_signals(db))},
                            idempotency_key=f"startup_intel:{utcnow().strftime('%Y-%m-%d')}")


@celery_app.task(name="sensing.opportunity_analysis")
def opportunity_analysis() -> dict:
    from ..agents.opportunities import generate_opportunities

    return _execute_tracked("opportunity_analysis",
                            lambda db: {"opportunities": len(generate_opportunities(db))},
                            idempotency_key=f"opportunities:{utcnow().strftime('%G-W%V')}")


@celery_app.task(name="sensing.compute_trends")
def compute_trends_task() -> dict:
    from ..agents.trends import compute_trend_snapshots

    return _execute_tracked("compute_trends",
                            lambda db: {"snapshots": len(compute_trend_snapshots(db))},
                            idempotency_key=f"trends:{utcnow().strftime('%Y-%m-%d')}")


@celery_app.task(name="sensing.generate_briefing")
def generate_briefing_task(kind: str = "daily_global") -> dict:
    from ..agents.briefing import generate_briefing

    def fn(db):
        hours = 24 * 7 if kind.startswith("weekly") else 24
        b = generate_briefing(db, kind, hours=hours)
        if b is None:
            return {"briefing_id": None}
        enqueue_outbox(db, "briefing.generated", {"briefing_id": str(b.id), "kind": kind},
                       dedup_key=f"briefing_notify:{b.id}")
        db.commit()
        return {"briefing_id": str(b.id)}
    return _execute_tracked("generate_briefing", fn, args={"kind": kind},
                            idempotency_key=f"briefing:{kind}:{utcnow().strftime('%Y-%m-%d')}")


@celery_app.task(name="sensing.discover_sources")
def discover_sources_task() -> dict:
    from ..agents.discovery import discover_sources

    return _execute_tracked("discover_sources",
                            lambda db: {"candidates": len(discover_sources(db))},
                            idempotency_key=f"discovery:{utcnow().strftime('%Y-%m-%d')}")


@celery_app.task(name="sensing.publish_outbox")
def publish_outbox() -> dict:
    """Dispatch unpublished outbox events to their handlers."""
    def fn(db):
        pending = db.execute(select(OutboxEvent).where(OutboxEvent.published_at.is_(None))
                             .limit(50)).scalars().all()
        published = 0
        for event in pending:
            if event.topic == "briefing.generated":
                from ..agents.notifications import notify_briefing
                from ..models.notification import Briefing

                b = db.get(Briefing, uuid.UUID(event.payload["briefing_id"]))
                if b:
                    notify_briefing(db, b)
            elif event.topic == "research.requested":
                run_research.delay(event.payload["job_id"])
            event.published_at = utcnow()
            published += 1
        db.commit()
        return {"published": published}
    return _execute_tracked("publish_outbox", fn)


@celery_app.task(name="sensing.retry_deliveries")
def retry_deliveries() -> dict:
    from ..agents.notifications import retry_failed_deliveries

    return _execute_tracked("retry_deliveries",
                            lambda db: {"retried": retry_failed_deliveries(db)})


def replay_dead_letter(dead_letter_id: str) -> dict:
    """Manual task replay from the dead-letter store (admin action)."""
    db = session_scope()
    try:
        dl = db.get(DeadLetterTask, uuid.UUID(dead_letter_id))
        if dl is None:
            raise ValueError("Dead letter not found")
        task = celery_app.tasks.get(dl.task_name)
        if task is None:
            raise ValueError(f"Unknown task {dl.task_name}")
        result = task.delay(**dl.args) if not celery_app.conf.task_always_eager else task.apply(kwargs=dl.args).get()
        dl.replayed_at = utcnow()
        db.commit()
        return {"replayed": True, "result": result}
    finally:
        db.close()