"""Intelligence engine tests: classification, entities, dedup, clustering, scoring."""
from __future__ import annotations

from datetime import timedelta

import pytest

from app.agents import clustering, dedup, intelligence, scoring
from app.agents.entities import extract_entities, resolve_entity
from app.db import utcnow
from app.llm.embeddings import EmbeddingService, cosine
from app.models.content import Article, ArticleEmbedding
from app.models.event import Event, EventArticle
from app.models.source import Source


def make_article(db, source, title, summary="LLM inference speedup", kind="article", hours_ago=1):
    a = Article(source_id=source.id, canonical_url=f"https://x.example/{abs(hash(title))}",
                content_hash=str(abs(hash(title + summary))), title=title, summary=summary,
                published_at=utcnow() - timedelta(hours=hours_ago), collected_at=utcnow(),
                content_kind=kind, category="ai", topics=["technology/ai/llm/inference"])
    db.add(a)
    db.flush()
    return a


def make_source(db):
    s = Source(name="S", domain="x.example", url="https://x.example/feed", adapter_type="rss", state="ACTIVE")
    db.add(s)
    db.flush()
    return s


def test_cosine_handles_numpy_arrays():
    """pgvector returns numpy arrays on Postgres; cosine must normalize them
    instead of raising 'truth value of an array is ambiguous'."""
    np = pytest.importorskip("numpy")
    a = np.array([1.0, 0.0, 0.0])
    assert cosine(a, np.array([1.0, 0.0, 0.0])) == 1.0
    assert cosine(a, np.array([0.0, 1.0, 0.0])) == 0.0
    assert cosine(None, a) == 0.0
    assert cosine(np.array([]), a) == 0.0


class TestClassification:
    def test_llm_inference_topic(self):
        topics, category = intelligence.classify_rules(
            "vLLM adds speculative decoding", "Improved inference throughput and KV cache reuse")
        assert "technology/ai/llm/inference" in topics
        assert category == "ai"

    def test_business_funding(self):
        topics, category = intelligence.classify_rules(
            "Startup raises $50M Series B", "Venture capital funding round led by investors")
        assert any(t.startswith("business") for t in topics)
        assert category == "business"

    def test_paper_defaults_research(self):
        topics, category = intelligence.classify_rules("Some novel method", "unrelated words", content_kind="paper")
        assert "research/ml" in topics

    def test_balanced_taxonomy_exists(self):
        roots = {t.split("/")[0] for t in intelligence.TAXONOMY}
        assert roots == {"technology", "business", "research"}


class TestEntities:
    def test_alias_resolution_no_duplicates(self, db):
        e1 = resolve_entity(db, extract_entities("OpenAI announces GPT-5", "")[0])
        extracted = [e for e in extract_entities("open ai ships new model", "") if e.entity_type == "company"]
        e2 = resolve_entity(db, extracted[0])
        assert e1.id == e2.id
        assert e1.canonical_name == "OpenAI"

    def test_repo_entity(self):
        found = extract_entities("org/fast-infer", "fast inference", content_kind="repo")
        assert any(e.entity_type == "repository" for e in found)

    def test_funding_round_entity(self):
        found = extract_entities("Acme raises Series A", "")
        assert any(e.entity_type == "funding_round" for e in found)


class TestDedup:
    def test_exact_duplicate_by_external_id(self, db):
        s = make_source(db)
        a = make_article(db, s, "Title")
        a.source_external_id = "ext-1"
        db.flush()
        dup = dedup.exact_duplicate(db, s.id, "ext-1", "https://other", "otherhash")
        assert dup is not None and dup.id == a.id

    def test_semantic_duplicate_detected(self, db):
        s = make_source(db)
        embedder = EmbeddingService()
        a1 = make_article(db, s, "vLLM releases speculative decoding engine",
                          "vLLM releases a speculative decoding engine for faster LLM inference")
        emb1 = embedder.embed_one(f"{a1.title}\n{a1.summary}")
        a1.raw_reference = {"entity_names": ["vLLM", "Speculative Decoding"]}
        db.add(ArticleEmbedding(article_id=a1.id, provider="local", model="feature-hashing-v1",
                                dim=len(emb1), embedding=emb1))
        a2 = make_article(db, s, "vLLM releases speculative decoding engine!",
                          "vLLM releases a speculative decoding engine for faster LLM inference.")
        a2.raw_reference = {"entity_names": ["vLLM", "Speculative Decoding"]}
        emb2 = embedder.embed_one(f"{a2.title}\n{a2.summary}")
        db.flush()
        dup, decision = dedup.semantic_duplicate(db, a2, emb2, {"vLLM", "Speculative Decoding"})
        assert dup is not None and dup.id == a1.id
        assert decision["decision"] == "duplicate"
        dedup.record_dedup_decision(db, a2, dup, decision)
        assert a2.duplicate_of_id == a1.id


class TestClustering:
    def test_related_articles_join_event(self, db):
        s = make_source(db)
        embedder = EmbeddingService()
        a1 = make_article(db, s, "New speculative decoding technique for LLM inference",
                          "vLLM speculative decoding improves inference throughput")
        e1 = extract_entities(a1.title, a1.summary)
        ids1 = {resolve_entity(db, e).id for e in e1}
        emb1 = embedder.embed_one(f"{a1.title}\n{a1.summary}")
        event1 = clustering.match_or_create_event(db, a1, emb1, ids1)
        a2 = make_article(db, s, "vLLM speculative decoding benchmark results",
                          "Independent benchmark of vLLM speculative decoding inference")
        e2 = extract_entities(a2.title, a2.summary)
        ids2 = {resolve_entity(db, e).id for e in e2}
        emb2 = embedder.embed_one(f"{a2.title}\n{a2.summary}")
        event2 = clustering.match_or_create_event(db, a2, emb2, ids2)
        assert event2.id == event1.id
        links = db.query(EventArticle).filter_by(event_id=event1.id).count()
        assert links == 2

    def test_cluster_after_centroid_db_roundtrip(self, db):
        """Regression: pgvector returns numpy arrays on Postgres. A centroid
        reloaded from the DB (not the identity map) must not break truth-value
        checks — `if event.centroid` / `if not a` raised "truth value of an
        array is ambiguous". commit + expire_all forces a real DB re-fetch."""
        s = make_source(db)
        embedder = EmbeddingService()
        a1 = make_article(db, s, "New speculative decoding technique for LLM inference",
                          "vLLM speculative decoding improves inference throughput")
        ids1 = {resolve_entity(db, e).id for e in extract_entities(a1.title, a1.summary)}
        emb1 = embedder.embed_one(f"{a1.title}\n{a1.summary}")
        event1 = clustering.match_or_create_event(db, a1, emb1, ids1)
        db.commit()
        db.expire_all()  # centroid now reloaded from DB (numpy array on Postgres)
        a2 = make_article(db, s, "vLLM speculative decoding benchmark results",
                          "Independent benchmark of vLLM speculative decoding inference")
        ids2 = {resolve_entity(db, e).id for e in extract_entities(a2.title, a2.summary)}
        emb2 = embedder.embed_one(f"{a2.title}\n{a2.summary}")
        event2 = clustering.match_or_create_event(db, a2, emb2, ids2)
        assert event2.id == event1.id
        db.commit()  # force JSON flush of match rationale: numpy float32 must not leak

    def test_unrelated_articles_separate_events(self, db):
        s = make_source(db)
        embedder = EmbeddingService()
        a1 = make_article(db, s, "TSMC 2nm wafer production milestone", "semiconductor fab lithography")
        emb1 = embedder.embed_one(a1.title + a1.summary)
        ev1 = clustering.match_or_create_event(db, a1, emb1, set())
        a2 = make_article(db, s, "Seed round for gardening startup", "a startup raises seed funding for gardening")
        emb2 = embedder.embed_one(a2.title + a2.summary)
        ev2 = clustering.match_or_create_event(db, a2, emb2, set())
        assert ev1.id != ev2.id

    def test_manual_merge_and_split(self, db):
        s = make_source(db)
        embedder = EmbeddingService()
        a1 = make_article(db, s, "Event one article", "alpha")
        a2 = make_article(db, s, "Event two article", "beta")
        ev1 = clustering.match_or_create_event(db, a1, embedder.embed_one(a1.title), set())
        ev2 = clustering.match_or_create_event(db, a2, embedder.embed_one(a2.title), set())
        merged = clustering.merge_events(db, ev1.id, ev2.id, actor="admin@test")
        assert db.get(Event, ev2.id).merged_into_id == ev1.id
        assert db.query(EventArticle).filter_by(event_id=merged.id).count() == 2
        new_event = clustering.split_articles(db, ev1.id, [a2.id], actor="admin@test")
        assert new_event.id != ev1.id
        assert db.query(EventArticle).filter_by(event_id=new_event.id).count() == 1


class TestScoring:
    def test_components_stored_and_explainable(self, db):
        s = make_source(db)
        s.reliability_weight = 0.9
        a = make_article(db, s, "Breakthrough SOTA benchmark results", "outperforms prior work")
        score, detail = scoring.score_article(db, a, s)
        assert 0 < score <= 100
        assert "components" in detail and "weights" in detail
        assert detail["components"]["technical_impact"]["value"] > 0
        assert all("reason" in c for c in detail["components"].values())

    def test_cross_source_coverage_raises_event_score(self, db):
        s1 = make_source(db)
        s2 = Source(name="S2", domain="y.example", url="https://y.example/feed", adapter_type="rss", state="ACTIVE")
        db.add(s2)
        db.flush()
        embedder = EmbeddingService()
        a1 = make_article(db, s1, "Shared event coverage one", "shared topic words")
        ev = clustering.match_or_create_event(db, a1, embedder.embed_one(a1.title), set())
        score1, _ = scoring.score_event(db, ev)
        a2 = make_article(db, s2, "Shared event coverage two", "shared topic words")
        clustering.match_or_create_event(db, a2, embedder.embed_one(a1.title), set())
        ev.verification_status = "independently_confirmed"
        score2, detail = scoring.score_event(db, ev)
        assert score2 >= score1
        assert detail["components"]["cross_source_coverage"]["value"] > 0