"""Trend Agent (PART 8.1): historical baselines, z-scores, spike discrimination."""
from __future__ import annotations

import math
from collections import defaultdict
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import ensure_utc, utcnow
from ..models.content import Article
from ..models.event import Event
from ..models.intelligence import TrendSnapshot
from ..models.source import Source


def _daily_counts(articles: list[Article], days: int) -> dict[str, int]:
    counts: dict[str, int] = defaultdict(int)
    now = utcnow()
    for a in articles:
        ts = ensure_utc(a.published_at) or ensure_utc(a.collected_at)
        age = (now - ts).total_seconds() / 86400
        if 0 <= age <= days:
            counts[ts.strftime("%Y-%m-%d")] += 1
    return counts


def classify_trend(current_daily: float, mean: float, std: float, *,
                   source_diversity: int, total_baseline: int,
                   new_entities: int) -> tuple[str, dict]:
    """Distinguish emerging / growing / established / declining / spike.

    A single viral source can never make a 'major trend': low source diversity
    caps the classification at 'spike'.
    """
    rationale = {"current_daily": round(current_daily, 3), "baseline_mean": round(mean, 3),
                 "baseline_std": round(std, 3), "source_diversity": source_diversity,
                 "baseline_total": total_baseline}
    if total_baseline < 5:
        return "insufficient_data", {**rationale, "reason": "fewer than 5 baseline articles; not enough history"}
    z = (current_daily - mean) / std if std > 0 else (2.0 if current_daily > mean else 0.0)
    rationale["z_score"] = round(z, 3)
    if z >= 3 and source_diversity <= 1:
        return "spike", {**rationale, "reason": "high activity but single-source attention spike"}
    if z >= 2 and source_diversity >= 2:
        label = "emerging" if new_entities > 0 else "growing"
        return label, {**rationale, "reason": f"z={z:.1f} across {source_diversity} sources"}
    if z >= 1 and source_diversity >= 2:
        return "growing", {**rationale, "reason": "sustained above-baseline multi-source activity"}
    if mean >= 1 and current_daily < 0.5 * mean:
        return "declining", {**rationale, "reason": "activity fell below half of baseline"}
    if mean >= 1 and abs(z) < 1:
        return "established", {**rationale, "reason": "consistently high activity near baseline"}
    return "stable", {**rationale, "reason": "activity within normal variation"}


def compute_trend_snapshots(db: Session, *, window_days: int = 7,
                            baseline_days: int = 28) -> list[TrendSnapshot]:
    now = utcnow()
    window_start = now - timedelta(days=window_days)
    baseline_start = now - timedelta(days=baseline_days + window_days)
    articles = db.execute(
        select(Article).where(Article.collected_at >= baseline_start,
                              Article.duplicate_of_id.is_(None))
    ).scalars().all()
    events = db.execute(select(Event).where(Event.first_detected_at >= window_start,
                                            Event.merged_into_id.is_(None))).scalars().all()

    by_topic: dict[str, list[Article]] = defaultdict(list)
    for a in articles:
        for topic in a.topics or ["technology"]:
            by_topic[topic].append(a)

    today = now.strftime("%Y-%m-%d")
    snapshots: list[TrendSnapshot] = []
    for topic, topic_articles in by_topic.items():
        current = [a for a in topic_articles
                   if (ensure_utc(a.published_at) or ensure_utc(a.collected_at)) >= window_start]
        baseline = [a for a in topic_articles if a not in current]
        if not current:
            continue
        daily = _daily_counts(baseline, baseline_days)
        values = [daily.get((now - timedelta(days=window_days + d)).strftime("%Y-%m-%d"), 0)
                  for d in range(baseline_days)]
        mean = sum(values) / len(values)
        std = math.sqrt(sum((v - mean) ** 2 for v in values) / len(values))
        current_daily = len(current) / window_days
        domains = {db.get(Source, a.source_id).domain for a in current if db.get(Source, a.source_id)}
        topic_events = [e for e in events if topic in (e.topics or [])]
        new_entities = len({n for a in current for n in a.raw_reference.get("entity_names", [])})
        label, rationale = classify_trend(current_daily, mean, std,
                                          source_diversity=len(domains),
                                          total_baseline=len(baseline),
                                          new_entities=new_entities)
        existing = db.execute(select(TrendSnapshot).where(
            TrendSnapshot.topic == topic, TrendSnapshot.window_days == window_days,
            TrendSnapshot.snapshot_date == today)).scalar_one_or_none()
        snap = existing or TrendSnapshot(topic=topic, window_days=window_days, snapshot_date=today)
        snap.article_count = len(current)
        snap.event_count = len(topic_events)
        snap.source_diversity = len(domains)
        snap.new_entity_count = new_entities
        snap.baseline_mean = round(mean, 4)
        snap.baseline_std = round(std, 4)
        snap.z_score = rationale.get("z_score", 0.0)
        snap.classification = label
        snap.rationale = rationale
        if existing is None:
            db.add(snap)
        snapshots.append(snap)
    db.commit()
    return snapshots