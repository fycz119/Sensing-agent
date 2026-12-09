"""Liveness / readiness probes."""
from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import JSONResponse
from sqlalchemy import text

from ..db import get_engine

router = APIRouter(tags=["health"])


@router.get("/healthz")
def healthz():
    return {"status": "ok"}


@router.get("/readyz")
def readyz():
    checks = {}
    try:
        with get_engine().connect() as conn:
            conn.execute(text("SELECT 1"))
        checks["database"] = "ok"
    except Exception as exc:
        checks["database"] = f"error: {str(exc)[:200]}"
    from ..config import get_settings

    settings = get_settings()
    if settings.celery_task_always_eager:
        checks["redis"] = "skipped (eager mode)"
    else:
        try:
            import redis

            client = redis.Redis.from_url(settings.redis_url, socket_timeout=3)
            client.ping()
            checks["redis"] = "ok"
        except Exception as exc:
            checks["redis"] = f"error: {str(exc)[:200]}"
    ready = all(v.startswith(("ok", "skipped")) for v in checks.values())
    return JSONResponse({"ready": ready, "checks": checks}, status_code=200 if ready else 503)