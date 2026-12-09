"""Briefing Agent (PART 13): daily/weekly briefings from real stored data.

Balanced category coverage; data cutoff recorded; idempotent per period.
LLM summarization is used only when a provider is configured and budget allows.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import ensure_utc, utcnow
from ..models.content import Article
from ..models.event import Event, EventArticle
from ..models.intelligence import TrendSnapshot
from ..models.notification import Briefing
from ..models.source import Source

CATEGORY_SECTIONS = [
    ("ai", "AI & Machine Learning"),
    ("research", "Research & Papers"),
    ("software", "Software & Open Source"),
    ("emerging", "Emerging Technology"),
    ("business", "Startups & Business"),
]


def _period_start(now: datetime, hours: int) -> datetime:
    return now - timedelta(hours=hours)


def _event_line(db: Session, event: Event) -> str:
    links = db.execute(
        select(Article, Source).join(EventArticle, EventArticle.article_id == Article.id)
        .join(Source, Source.id == Article.source_id)
        .where(EventArticle.event_id == event.id).limit(3)
    ).all()
    refs = "; ".join(f"[{a.title[:80]}]({a.canonical_url})" for a, _ in links)
    verify = {"independently_confirmed": "independently confirmed",
              "source_reported": "source-reported", "unverified": "unverified"}[event.verification_status]
    return (f"- **{event.title}** (importance {event.importance_score:.0f}, {verify})\n"
            f"  {event.summary[:200]}\n  Sources: {refs}")


def generate_briefing(db: Session, kind: str = "daily_global", *,
                      hours: int = 24, owner_id=None) -> Briefing | None:
    now = utcnow()
    start = _period_start(now, hours)
    day_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    existing = db.execute(select(Briefing).where(
        Briefing.kind == kind, Briefing.period_start == day_start,
        Briefing.owner_id == owner_id)).scalar_one_or_none()
    if existing is not None:
        return existing

    events = db.execute(
        select(Event).where(Event.last_updated_at >= start, Event.merged_into_id.is_(None))
        .order_by(Event.importance_score.desc()).limit(60)
    ).scalars().all()

    sections: dict[str, str] = {}
    item_refs: list[str] = []
    if kind in ("daily_global", "daily_ai", "daily_startup"):
        wanted = {"daily_ai": {"ai", "research"}, "daily_startup": {"business"}}.get(
            kind, {c for c, _ in CATEGORY_SECTIONS})
        for cat, label in CATEGORY_SECTIONS:
            if cat not in wanted:
                continue
            cat_events = [e for e in events if e.category == cat][:5]
            if cat_events:
                sections[label] = "\n".join(_event_line(db, e) for e in cat_events)
                item_refs.extend(str(e.id) for e in cat_events)
    elif kind == "weekly_trends":
        snaps = db.execute(
            select(TrendSnapshot).order_by(TrendSnapshot.created_at.desc()).limit(100)
        ).scalars().all()
        by_class: dict[str, list[TrendSnapshot]] = {}
        for s in snaps:
            by_class.setdefault(s.classification, []).append(s)
        for label in ("emerging", "growing", "established", "declining", "spike"):
            group = by_class.get(label, [])[:8]
            if group:
                sections[label.title()] = "\n".join(
                    f"- **{s.topic}**: {s.article_count} articles / {s.event_count} events, "
                    f"{s.source_diversity} sources, z={s.z_score:.1f} — {s.rationale.get('reason', '')}"
                    for s in group)
    if not sections:
        sections["Summary"] = "_No qualifying developments in this period._"

    titles = {
        "daily_global": "Daily Global Technology Briefing",
        "daily_ai": "Daily AI Research Briefing",
        "daily_startup": "Daily Startup Intelligence Briefing",
        "weekly_trends": "Weekly Emerging Technology Report",
    }
    title = f"{titles.get(kind, kind)} — {now.strftime('%Y-%m-%d')}"
    markdown = (f"# {title}\n\n_Data cutoff: {now.isoformat()} (UTC). "
                f"Period: {start.isoformat()} → {now.isoformat()}._\n\n"
                + "\n\n".join(f"## {name}\n\n{body}" for name, body in sections.items()))
    briefing = Briefing(kind=kind, period_start=day_start, period_end=now,
                        data_cutoff_at=now, title=title, markdown=markdown,
                        sections=sections, item_refs=item_refs,
                        generation_method="template", owner_id=owner_id)
    db.add(briefing)
    db.commit()
    return briefing