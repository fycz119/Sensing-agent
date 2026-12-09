"""Celery application + Beat schedule (PART 9). Durable state lives in Postgres,
never solely in Redis. Two queues keep research from blocking ingestion."""
from __future__ import annotations

from celery import Celery
from celery.schedules import crontab

from ..config import get_settings


def make_celery() -> Celery:
    settings = get_settings()
    app = Celery("sensing", broker=settings.redis_url, backend=settings.redis_url)
    app.conf.update(
        imports=("app.workers.tasks",),
        task_always_eager=settings.celery_task_always_eager,
        task_eager_propagates=False,
        task_acks_late=True,
        worker_prefetch_multiplier=1,
        task_default_queue="ingestion",
        task_routes={
            "sensing.research.*": {"queue": "research"},
            "sensing.opportunities.*": {"queue": "research"},
        },
        task_serializer="json",
        accept_content=["json"],
        timezone="UTC",
        enable_utc=True,
        beat_schedule={
            "collect-rss": {"task": "sensing.collect_all", "schedule": 1800.0,
                            "args": ("rss",)},
            "collect-github": {"task": "sensing.collect_all", "schedule": 900.0,
                               "args": ("github",)},
            "collect-hackernews": {"task": "sensing.collect_all", "schedule": 1800.0,
                                   "args": ("hackernews",)},
            "collect-arxiv": {"task": "sensing.collect_all", "schedule": 3600.0,
                              "args": ("arxiv",)},
            "rescore-events": {"task": "sensing.rescore_events", "schedule": 900.0},
            "source-health": {"task": "sensing.source_health", "schedule": 21600.0},
            "important-event-research": {"task": "sensing.important_event_research",
                                         "schedule": 7200.0},
            "daily-startup-intel": {"task": "sensing.startup_intelligence",
                                    "schedule": crontab(hour=5, minute=0)},
            "weekly-opportunities": {"task": "sensing.opportunity_analysis",
                                     "schedule": crontab(day_of_week=1, hour=4, minute=0)},
            "compute-trends": {"task": "sensing.compute_trends",
                               "schedule": crontab(hour=3, minute=30)},
            "daily-global-briefing": {"task": "sensing.generate_briefing",
                                      "schedule": crontab(hour=6, minute=0),
                                      "args": ("daily_global",)},
            "daily-ai-briefing": {"task": "sensing.generate_briefing",
                                  "schedule": crontab(hour=6, minute=10),
                                  "args": ("daily_ai",)},
            "daily-startup-briefing": {"task": "sensing.generate_briefing",
                                       "schedule": crontab(hour=6, minute=20),
                                       "args": ("daily_startup",)},
            "weekly-trend-report": {"task": "sensing.generate_briefing",
                                    "schedule": crontab(day_of_week=1, hour=7, minute=0),
                                    "args": ("weekly_trends",)},
            "discover-sources": {"task": "sensing.discover_sources",
                                 "schedule": crontab(hour=2, minute=0)},
            "publish-outbox": {"task": "sensing.publish_outbox", "schedule": 60.0},
            "retry-deliveries": {"task": "sensing.retry_deliveries", "schedule": 1800.0},
        },
    )
    return app


celery_app = make_celery()