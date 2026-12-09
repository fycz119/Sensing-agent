"""Continuous ingestion pipeline (PART 5.1).

FETCH -> PARSE -> NORMALIZE -> VALIDATE -> EXACT DEDUP -> CLASSIFY
      -> ENTITY EXTRACTION -> EMBEDDING -> EVENT MATCHING -> PERSIST

Idempotent, fault-tolerant, per-source failure isolation, persistent cursors.
"""
from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.logging import get_logger
from ..db import utcnow
from ..llm.embeddings import EmbeddingService
from ..models.agent import AgentAuditLog
from ..models.content import Article, ArticleEmbedding
from ..models.source import Source, SourceCursor, SourceRun
from ..sources import HttpClient, SourceFetchError, get_adapter
from . import clustering, dedup, intelligence, scoring
from .entities import extract_entities, resolve_entity

log = get_logger(__name__)

MAX_CONSECUTIVE_FAILURES = 5


def run_source(db: Session, source_id: uuid.UUID, *, http: HttpClient | None = None) -> SourceRun:
    source = db.get(Source, source_id)
    if source is None:
        raise ValueError(f"Source {source_id} not found")
    if source.state not in ("APPROVED", "ACTIVE"):
        raise PermissionError(f"Source {source.name} is {source.state}; only APPROVED/ACTIVE sources may be monitored")

    run = SourceRun(source_id=source.id, started_at=utcnow())
    db.add(run)
    db.flush()

    cursor = db.execute(select(SourceCursor).where(SourceCursor.source_id == source.id)).scalar_one_or_none()
    if cursor is None:
        cursor = SourceCursor(source_id=source.id, state={})
        db.add(cursor)
        db.flush()

    try:
        adapter = get_adapter(source.adapter_type, config=source.config, http=http)
        result = adapter.fetch(cursor=cursor.state)
        run.fetched_count = len(result.items)
        if result.not_modified:
            run.status = "success"
        else:
            new_count, dup_count = _process_items(db, source, adapter, result.items)
            run.new_article_count = new_count
            run.duplicate_count = dup_count
            run.status = "success"
            cursor.state = adapter.update_cursor(cursor.state, result)
        cursor.last_run_at = utcnow()
        cursor.last_success_ts = _parse_ts(cursor.state.get("last_success_ts")) or cursor.last_success_ts
        cursor.failure_count = 0
        source.last_success_at = utcnow()
        source.failure_count = 0
        source.health_status = "healthy"
        if source.state == "APPROVED":
            source.state = "ACTIVE"
    except (SourceFetchError, Exception) as exc:
        run.status = "failed"
        run.error = {"type": type(exc).__name__, "message": str(exc)[:500]}
        cursor.failure_count += 1
        cursor.last_run_at = utcnow()
        source.failure_count += 1
        source.health_status = "degraded" if source.failure_count < MAX_CONSECUTIVE_FAILURES else "error"
        if source.failure_count >= MAX_CONSECUTIVE_FAILURES:
            source.state = "ERROR"
        log.warning("source fetch failed", extra={"source_id": str(source.id),
                                                  "extra_data": run.error})
    finally:
        run.finished_at = utcnow()
        db.commit()
    return run


def _parse_ts(value):
    from datetime import datetime

    if not value:
        return None
    try:
        return datetime.fromisoformat(value)
    except (ValueError, TypeError):
        return None


def _process_items(db: Session, source: Source, adapter, items) -> tuple[int, int]:
    from ..config import get_settings

    settings = get_settings()
    embedder = EmbeddingService()
    new_count = dup_count = 0
    for item in items[: settings.max_articles_per_run]:
        if not adapter.validate(item):
            continue
        canonical = item.canonical_url
        chash = item.hash
        existing = dedup.exact_duplicate(db, source.id, item.source_external_id, canonical, chash)
        if existing is not None:
            dup_count += 1
            continue
        topics, category, method = intelligence.classify(
            db, item.title, item.summary, item.tags, item.content_kind)
        extracted = extract_entities(item.title, item.summary, item.content_kind)
        entity_names = [e.name for e in extracted]
        text_for_embedding = f"{item.title}\n{item.summary}"
        embedding = embedder.embed_one(text_for_embedding)

        article = Article(
            source_id=source.id, canonical_url=canonical,
            source_external_id=item.source_external_id, content_hash=chash,
            title=item.title[:2000], summary=item.summary, author=item.author[:500],
            published_at=item.published_at, collected_at=utcnow(),
            language=item.language, category=category, topics=topics,
            classification_method=method, tags=item.tags, content_kind=item.content_kind,
            raw_reference={**item.raw_reference, "entity_names": entity_names},
        )
        db.add(article)
        db.flush()

        entity_ids = {resolve_entity(db, e).id for e in extracted}
        semantic_dup, decision = dedup.semantic_duplicate(db, article, embedding, set(entity_names))
        dedup.record_dedup_decision(db, article, semantic_dup, decision)
        novelty = 1.0 if semantic_dup is None else max(0.1, 1.0 - decision.get("combined", 0.9))

        db.add(ArticleEmbedding(article_id=article.id, provider=embedder.provider_name,
                                model=embedder.model, dim=len(embedding), embedding=embedding))
        score, components = scoring.score_article(db, article, source, novelty=novelty)
        article.importance_score = score
        article.importance_components = components

        if semantic_dup is None:
            event = clustering.match_or_create_event(db, article, embedding, entity_ids)
            event_score, event_components = scoring.score_event(db, event)
            event.importance_score = event_score
            event.importance_components = event_components
        else:
            dup_count += 1
        new_count += 1
        db.commit()  # per-article transaction: one bad item cannot lose the batch
    return new_count, dup_count


def run_all_active_sources(db: Session, *, adapter_type: str | None = None,
                           http: HttpClient | None = None) -> dict:
    """Failure isolation: one failing source never stops the others."""
    query = select(Source).where(Source.state.in_(["APPROVED", "ACTIVE"]))
    if adapter_type:
        query = query.where(Source.adapter_type == adapter_type)
    sources = db.execute(query).scalars().all()
    results = {"total": len(sources), "success": 0, "failed": 0, "new_articles": 0}
    for source in sources:
        try:
            run = run_source(db, source.id, http=http)
            if run.status == "success":
                results["success"] += 1
                results["new_articles"] += run.new_article_count
            else:
                results["failed"] += 1
        except Exception as exc:
            results["failed"] += 1
            log.error("source run crashed", extra={"source_id": str(source.id),
                                                   "extra_data": {"error": str(exc)[:300]}})
    return results