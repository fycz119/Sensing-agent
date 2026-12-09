"""Trend / startup / opportunity / briefing / notification / discovery tests."""
from __future__ import annotations

from datetime import timedelta

import httpx

from app.agents import briefing, discovery, notifications, opportunities, startups, trends
from app.db import utcnow
from app.models.content import Article
from app.models.event import Event
from app.models.intelligence import Opportunity, StartupSignal, TrendSnapshot
from app.models.notification import Briefing, DeliveryAttempt, Notification, NotificationPreference
from app.models.source import Source, SourceCandidate
from app.sources import HttpClient


def make_source(db, domain="x.example", reliability=0.7):
    s = Source(name=domain, domain=domain, url=f"https://{domain}/feed",
               adapter_type="rss", state="ACTIVE", reliability_weight=reliability)
    db.add(s)
    db.flush()
    return s


def make_article(db, source, title, summary="", topics=None, category="ai",
                 days_ago=0.0, score=50.0):
    ts = utcnow() - timedelta(days=days_ago)
    a = Article(source_id=source.id, canonical_url=f"https://{source.domain}/{abs(hash(title + str(days_ago)))}",
                content_hash=str(abs(hash(title + summary + str(days_ago)))),
                title=title, summary=summary, published_at=ts, collected_at=ts,
                topics=topics or ["technology/ai/llm"], category=category,
                importance_score=score, raw_reference={"entity_names": ["vLLM"]})
    db.add(a)
    db.flush()
    return a


class TestTrends:
    def test_single_source_spike_not_major_trend(self):
        label, rationale = trends.classify_trend(10.0, 1.0, 0.5, source_diversity=1,
                                                 total_baseline=30, new_entities=3)
        assert label == "spike"
        assert "single-source" in rationale["reason"]

    def test_multi_source_growth_emerging(self):
        label, _ = trends.classify_trend(5.0, 1.0, 0.5, source_diversity=3,
                                         total_baseline=30, new_entities=2)
        assert label == "emerging"

    def test_insufficient_history(self):
        label, _ = trends.classify_trend(5.0, 0.1, 0.1, source_diversity=3,
                                         total_baseline=2, new_entities=1)
        assert label == "insufficient_data"

    def test_declining(self):
        label, _ = trends.classify_trend(0.2, 2.0, 0.3, source_diversity=2,
                                         total_baseline=60, new_entities=0)
        assert label == "declining"

    def test_snapshots_persisted_idempotent(self, db):
        s1, s2 = make_source(db, "a.example"), make_source(db, "b.example")
        for d in range(20, 27):  # baseline week
            make_article(db, s1, f"baseline llm news {d}", days_ago=d)
        for i in range(6):  # current window burst across 2 sources
            make_article(db, s1 if i % 2 else s2, f"llm inference breakthrough {i}", days_ago=i / 3)
        snaps1 = trends.compute_trend_snapshots(db)
        assert snaps1
        snap = next(s for s in snaps1 if s.topic == "technology/ai/llm")
        assert snap.classification in ("emerging", "growing", "spike", "established", "stable")
        assert snap.rationale
        count1 = db.query(TrendSnapshot).count()
        trends.compute_trend_snapshots(db)
        assert db.query(TrendSnapshot).count() == count1


class TestStartups:
    def test_funding_amount_extracted_only_when_explicit(self, db):
        s = make_source(db, "techcrunch.example")
        make_article(db, s, "Acme AI raises $50 million Series B",
                     "Round led by Sequoia Capital, with participation from a16z.",
                     category="business", topics=["business/venture_capital"])
        make_article(db, s, "Stealth startup emerges from stealth", "No amount disclosed.",
                     category="business", topics=["business/startups"])
        signals = startups.detect_startup_signals(db)
        funding = [x for x in signals if x.signal_type == "funding"]
        assert funding
        acme = next(x for x in funding if "Acme" in x.company)
        assert acme.funding_amount_usd == 50_000_000
        assert acme.funding_is_estimate is False
        assert any("Sequoia" in i for i in acme.investors)
        # no fabricated figures for the stealth article
        stealth = [x for x in signals if x.company == "" or "Stealth" in x.company]
        assert all(x.funding_amount_usd is None for x in stealth)

    def test_acquisition_detected(self, db):
        s = make_source(db)
        make_article(db, s, "BigCorp acquires SmallAI", "The acquisition strengthens AI capabilities.",
                     category="business", topics=["business/acquisitions"])
        signals = startups.detect_startup_signals(db)
        assert any(x.signal_type == "acquisition" and x.company == "BigCorp" for x in signals)

    def test_idempotent_detection(self, db):
        s = make_source(db)
        make_article(db, s, "Acme raises $10M seed round", "", category="business",
                     topics=["business/venture_capital"])
        startups.detect_startup_signals(db)
        n1 = db.query(StartupSignal).count()
        startups.detect_startup_signals(db)
        assert db.query(StartupSignal).count() == n1


class TestOpportunities:
    def test_opportunity_requires_real_evidence_and_unvalidated(self, db):
        s = make_source(db)
        a = make_article(db, s, "edge ai tooling gap", "developers need better edge deployment")
        snap = TrendSnapshot(topic="technology/ai/llm", window_days=7,
                             snapshot_date=utcnow().strftime("%Y-%m-%d"),
                             article_count=5, event_count=2, source_diversity=2,
                             z_score=2.5, classification="emerging", rationale={})
        db.add(snap)
        db.commit()
        created = opportunities.generate_opportunities(db)
        assert created
        opp = created[0]
        assert opp.status == "unvalidated"
        assert opp.evidence_article_ids
        assert opp.validation_experiments
        assert opp.risks
        # idempotent within period
        opportunities.generate_opportunities(db)
        assert db.query(Opportunity).filter_by(title=opp.title).count() == 1


class TestBriefings:
    def seed_events(self, db):
        s = make_source(db)
        for cat, title in [("ai", "New LLM inference engine"), ("business", "Acme raises $20M"),
                           ("research", "Novel quantization paper"), ("emerging", "Humanoid robot demo"),
                           ("software", "Rust framework release")]:
            e = Event(title=title, summary=f"{title} summary", category=cat,
                      first_detected_at=utcnow(), last_updated_at=utcnow(),
                      importance_score=70, verification_status="source_reported")
            db.add(e)
            db.flush()
            a = make_article(db, s, title, category=cat)
            from app.models.event import EventArticle

            db.add(EventArticle(event_id=e.id, article_id=a.id))
        db.commit()

    def test_daily_briefing_balanced_sections(self, db):
        self.seed_events(db)
        b = briefing.generate_briefing(db, "daily_global")
        assert b is not None
        assert len(b.sections) == 5  # balanced coverage, AI does not overwhelm
        assert b.data_cutoff_at is not None
        assert b.item_refs

    def test_briefing_idempotent_per_day(self, db):
        self.seed_events(db)
        b1 = briefing.generate_briefing(db, "daily_global")
        b2 = briefing.generate_briefing(db, "daily_global")
        assert b1.id == b2.id
        assert db.query(Briefing).count() == 1

    def test_weekly_trends_briefing(self, db):
        snap = TrendSnapshot(topic="technology/robotics", window_days=7,
                             snapshot_date=utcnow().strftime("%Y-%m-%d"),
                             article_count=8, event_count=3, source_diversity=3,
                             z_score=2.2, classification="emerging",
                             rationale={"reason": "multi-source growth"})
        db.add(snap)
        db.commit()
        b = briefing.generate_briefing(db, "weekly_trends", hours=24 * 7)
        assert "Emerging" in b.sections
        assert "technology/robotics" in b.markdown


class TestNotifications:
    def test_no_email_without_optin(self, db, user):
        b = Briefing(kind="daily_global", period_start=utcnow(), period_end=utcnow(),
                     data_cutoff_at=utcnow(), title="Test Briefing", markdown="content")
        db.add(b)
        db.commit()
        result = notifications.notify_briefing(db, b)
        assert result["created"] == 1
        assert result["emailed"] == 0
        assert db.query(DeliveryAttempt).count() == 0  # no email attempt without opt-in

    def test_dedup_prevents_duplicate_alerts(self, db, user):
        b = Briefing(kind="daily_global", period_start=utcnow(), period_end=utcnow(),
                     data_cutoff_at=utcnow(), title="T", markdown="m")
        db.add(b)
        db.commit()
        notifications.notify_briefing(db, b)
        notifications.notify_briefing(db, b)
        assert db.query(Notification).count() == 1

    def test_optin_email_without_smtp_is_skipped_honestly(self, db, user):
        db.add(NotificationPreference(user_id=user.id, email_enabled=True,
                                      email_address="user@example.com"))
        b = Briefing(kind="daily_global", period_start=utcnow(), period_end=utcnow(),
                     data_cutoff_at=utcnow(), title="T", markdown="m")
        db.add(b)
        db.commit()
        result = notifications.notify_briefing(db, b)
        assert result["emailed"] == 0
        attempt = db.query(DeliveryAttempt).one()
        assert attempt.status == "skipped"
        assert "SMTP not configured" in attempt.error

    def test_event_alert_threshold_and_optin(self, db, user):
        db.add(NotificationPreference(user_id=user.id, event_alerts=True,
                                      event_alert_min_score=80))
        high = Event(title="Major event", category="ai", first_detected_at=utcnow(),
                     last_updated_at=utcnow(), importance_score=90)
        low = Event(title="Minor event", category="ai", first_detected_at=utcnow(),
                    last_updated_at=utcnow(), importance_score=50)
        db.add_all([high, low])
        db.commit()
        result = notifications.alert_important_events(db)
        assert result["alerts_created"] == 1
        assert db.query(Notification).one().ref_id == high.id


class TestDiscovery:
    def test_candidates_verified_and_pending(self, db, monkeypatch):
        feed = b"<?xml version='1.0'?><rss version='2.0'><channel><title>New Blog</title><item><title>Post</title><link>https://new.example/p</link></item></channel></rss>"

        def handler(request):
            return httpx.Response(200, content=feed, headers={"Content-Type": "application/xml"})

        http = HttpClient(transport=httpx.MockTransport(handler))
        monkeypatch.setattr(discovery, "CURATED_CANDIDATES", [
            {"name": "New Blog", "url": "https://new.example/feed", "category": "ai"}])
        candidates = discovery.discover_sources(db, http=http)
        assert len(candidates) == 1
        cand = candidates[0]
        assert cand.state == "PENDING_REVIEW"
        assert cand.last_verified_at is not None
        assert cand.quality_assessment["verified"] is True
        assert cand.discovery_reason
        # never auto-activated
        assert db.query(Source).count() == 0

    def test_unreachable_feed_not_proposed(self, db, monkeypatch):
        def handler(request):
            return httpx.Response(404)

        http = HttpClient(transport=httpx.MockTransport(handler))
        monkeypatch.setattr(discovery, "CURATED_CANDIDATES", [
            {"name": "Dead Blog", "url": "https://dead.example/feed", "category": "ai"}])
        candidates = discovery.discover_sources(db, http=http)
        assert candidates == []