"""Two-level deduplication (PART 5.3). Decisions are stored, never destructive."""
from __future__ import annotations

import difflib
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import ensure_utc, utcnow
from ..llm.embeddings import cosine
from ..models.content import Article, ArticleRelation
from ..models.source import Source


def exact_duplicate(db: Session, source_id, external_id: str | None,
                    canonical_url: str, chash: str) -> Article | None:
    if external_id:
        existing = db.execute(
            select(Article).where(Article.source_id == source_id,
                                  Article.source_external_id == external_id)
        ).scalar_one_or_none()
        if existing:
            return existing
    return db.execute(
        select(Article).where(Article.canonical_url == canonical_url, Article.content_hash == chash)
    ).scalar_one_or_none()


def title_similarity(a: str, b: str) -> float:
    return difflib.SequenceMatcher(None, a.lower(), b.lower()).ratio()


def semantic_duplicate(db: Session, article: Article, embedding: list[float],
                       entity_names: set[str]) -> tuple[Article | None, dict]:
    """Search recent articles for near-duplicates using combined signals.

    Signals: embedding cosine, title similarity, entity overlap, time proximity.
    Returns (duplicate_of, decision). The decision is always recorded.
    """
    from ..models.content import ArticleEmbedding

    window_start = utcnow() - timedelta(hours=72)
    candidates = db.execute(
        select(Article, ArticleEmbedding)
        .join(ArticleEmbedding, ArticleEmbedding.article_id == Article.id)
        .where(Article.collected_at >= window_start, Article.id != article.id,
               Article.duplicate_of_id.is_(None))
        .order_by(Article.collected_at.desc()).limit(200)
    ).all()
    best: Article | None = None
    best_decision: dict = {}
    best_score = 0.0
    for cand, cand_emb in candidates:
        cos = cosine(embedding, list(cand_emb.embedding))
        tsim = title_similarity(article.title, cand.title)
        cand_entities = set(article_entities_names(db, cand))
        overlap = len(entity_names & cand_entities) / max(1, len(entity_names | cand_entities)) if entity_names or cand_entities else 0.0
        dt_hours = abs((ensure_utc(article.collected_at) - ensure_utc(cand.collected_at)).total_seconds()) / 3600
        time_prox = max(0.0, 1.0 - dt_hours / 72)
        score = 0.45 * cos + 0.30 * tsim + 0.15 * overlap + 0.10 * time_prox
        is_dup = cos >= 0.90 and tsim >= 0.80
        if is_dup and score > best_score:
            best, best_score = cand, score
            best_decision = {"cosine": round(cos, 4), "title_similarity": round(tsim, 4),
                             "entity_overlap": round(overlap, 4), "time_proximity": round(time_prox, 4),
                             "combined": round(score, 4), "decision": "duplicate"}
    return best, best_decision


def article_entities_names(db: Session, article: Article) -> list[str]:
    meta = article.raw_reference.get("entity_names")
    return meta or []


def record_dedup_decision(db: Session, article: Article, duplicate_of: Article | None,
                          decision: dict) -> None:
    if duplicate_of is not None:
        article.duplicate_of_id = duplicate_of.id
        rel = ArticleRelation(article_id=article.id, related_article_id=duplicate_of.id,
                              relation_type="duplicate", confidence=decision.get("combined", 1.0),
                              rationale=decision)
        db.add(rel)
    # decisions for non-duplicates are kept in raw_reference to avoid table bloat
    article.raw_reference = {**article.raw_reference, "dedup_decision": decision or {"decision": "unique"}}