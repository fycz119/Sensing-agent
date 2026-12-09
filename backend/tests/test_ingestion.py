"""Ingestion pipeline: idempotency, approval gating, failure isolation, cursors."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from app.agents import ingestion, source_admin
from app.db import utcnow
from app.models.content import Article
from app.models.event import Event, EventArticle
from app.models.source import Source, SourceCursor, SourcePolicy
from app.sources.base import FetchResult, NormalizedArticle, SourceAdapter


class StubAdapter(SourceAdapter):
    adapter_type = "rss"
    items: list[NormalizedArticle] = []
    fail = False

    def fetch(self, cursor=None):
        if self.fail:
            from app.sources.base import SourceFetchError

            raise SourceFetchError("simulated outage")
        return FetchResult(list(self.items), latest_timestamp=utcnow())


def make_source(db, name="Test Feed", state="ACTIVE", url="https://feed.example.com/rss"):
    src = Source(name=name, domain="feed.example.com", url=url, adapter_type="rss",
                 state=state, config={"feed_url": url})
    db.add(src)
    db.flush()
    db.add(SourcePolicy(source_id=src.id))
    db.add(SourceCursor(source_id=src.id, state={}))
    db.commit()
    return src


def make_items(n=2, base_title="vLLM releases fast speculative decoding engine"):
    now = utcnow()
    variants = [
        (base_title, "A new open-source inference engine improves LLM throughput with speculative decoding."),
        ("Benchmarks show vLLM speculative decoding speedups",
         "Independent tests measure throughput gains from the vLLM speculative decoding implementation."),
    ]
    return [NormalizedArticle(
        url=f"https://feed.example.com/post-{i}",
        title=variants[i % 2][0] if n > 1 else f"{base_title} {i}",
        summary=variants[i % 2][1],
        published_at=now - timedelta(hours=i),
        source_external_id=f"post-{i}",
    ) for i in range(n)]


class TestIngestion:
    def test_full_pipeline_persists_article_event_embedding(self, db, monkeypatch):
        src = make_source(db)
        stub = StubAdapter(config={})
        stub.items = make_items(2)
        monkeypatch.setattr(ingestion, "get_adapter", lambda *a, **k: stub)
        run = ingestion.run_source(db, src.id)
        assert run.status == "success"
        assert run.new_article_count == 2
        articles = db.query(Article).all()
        assert len(articles) == 2
        assert all(a.topics for a in articles)
        assert all(a.importance_score > 0 for a in articles)
        assert db.query(Event).count() >= 1
        # similar articles should cluster into one event
        event = db.query(Event).first()
        links = db.query(EventArticle).filter_by(event_id=event.id).count()
        assert links == 2
        assert event.centroid is not None

    def test_idempotent_second_run(self, db, monkeypatch):
        src = make_source(db)
        stub = StubAdapter(config={})
        stub.items = make_items(2)
        monkeypatch.setattr(ingestion, "get_adapter", lambda *a, **k: stub)
        run1 = ingestion.run_source(db, src.id)
        run2 = ingestion.run_source(db, src.id)
        assert run1.new_article_count == 2
        assert run2.new_article_count == 0
        assert run2.duplicate_count == 2
        assert db.query(Article).count() == 2

    def test_pending_source_cannot_be_monitored(self, db, monkeypatch):
        src = make_source(db, state="PENDING_REVIEW")
        monkeypatch.setattr(ingestion, "get_adapter", lambda *a, **k: StubAdapter(config={}))
        with pytest.raises(PermissionError):
            ingestion.run_source(db, src.id)

    def test_failure_isolation(self, db, monkeypatch):
        good = make_source(db, name="Good", url="https://good.example.com/rss")
        bad = make_source(db, name="Bad", url="https://bad.example.com/rss")

        def adapter_for(adapter_type, config=None, http=None):
            stub = StubAdapter(config=config)
            if config and "bad" in config.get("feed_url", ""):
                stub.fail = True
            else:
                stub.items = make_items(1)
            return stub

        monkeypatch.setattr(ingestion, "get_adapter", adapter_for)
        results = ingestion.run_all_active_sources(db)
        assert results["total"] == 2
        assert results["success"] == 1
        assert results["failed"] == 1
        assert results["new_articles"] == 1
        db.refresh(bad)
        assert bad.failure_count == 1
        assert bad.state == "ACTIVE"  # not disabled on first failure

    def test_cursor_persisted_across_runs(self, db, monkeypatch):
        src = make_source(db)
        stub = StubAdapter(config={})
        stub.items = make_items(1)
        monkeypatch.setattr(ingestion, "get_adapter", lambda *a, **k: stub)
        ingestion.run_source(db, src.id)
        cursor = db.query(SourceCursor).filter_by(source_id=src.id).one()
        assert cursor.state.get("last_success_ts") is not None
        assert cursor.last_run_at is not None

    def test_repeated_failures_mark_error_state(self, db, monkeypatch):
        src = make_source(db)
        stub = StubAdapter(config={})
        stub.fail = True
        monkeypatch.setattr(ingestion, "get_adapter", lambda *a, **k: stub)
        for _ in range(ingestion.MAX_CONSECUTIVE_FAILURES):
            ingestion.run_source(db, src.id)
        db.refresh(src)
        assert src.state == "ERROR"


class TestApprovalWorkflow:
    def test_seed_initial_sources_idempotent(self, db, admin):
        n1 = source_admin.seed_initial_sources(db, admin)
        n2 = source_admin.seed_initial_sources(db, admin)
        assert n1 >= 4  # at least four source categories
        assert n2 == 0
        cats = {s.adapter_type for s in db.query(Source).all()}
        assert {"rss", "arxiv", "github", "hackernews"} <= cats

    def test_candidate_requires_admin(self, db, user, admin):
        from app.models.source import SourceCandidate

        cand = SourceCandidate(name="New Blog", domain="new.example.com",
                               url="https://new.example.com/feed", state="PENDING_REVIEW")
        db.add(cand)
        db.commit()
        with pytest.raises(PermissionError):
            source_admin.approve_candidate(db, cand, user)
        src = source_admin.approve_candidate(db, cand, admin)
        assert src.state == "APPROVED"
        assert cand.promoted_source_id == src.id
        assert db.query(SourcePolicy).filter_by(source_id=src.id).count() == 1

    def test_invalid_transition_rejected(self, db, admin):
        src = make_source(db, state="PENDING_REVIEW")
        with pytest.raises(ValueError):
            source_admin.transition_source(db, src, "ACTIVE", admin)
        source_admin.transition_source(db, src, "APPROVED", admin)
        source_admin.transition_source(db, src, "ACTIVE", admin)
        assert src.state == "ACTIVE"