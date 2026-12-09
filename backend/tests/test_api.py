"""API integration tests: auth, RBAC, tenant isolation, workflow endpoints."""
from __future__ import annotations

import uuid
from datetime import timedelta

from tests.conftest import auth_headers

from app.db import utcnow
from app.models.content import Article
from app.models.event import Event, EventArticle
from app.models.source import Source, SourceCandidate


def seed_event(db):
    s = Source(name="S", domain="s.example", url="https://s.example/feed", adapter_type="rss", state="ACTIVE")
    db.add(s)
    db.flush()
    a = Article(source_id=s.id, canonical_url="https://s.example/1", content_hash="h",
                title="Test event article", summary="summary", collected_at=utcnow(),
                category="ai", topics=["technology/ai"], importance_score=60)
    db.add(a)
    db.flush()
    e = Event(title="Test event", category="ai", first_detected_at=utcnow(),
              last_updated_at=utcnow(), importance_score=60)
    db.add(e)
    db.flush()
    db.add(EventArticle(event_id=e.id, article_id=a.id))
    db.commit()
    return s, a, e


class TestHealth:
    def test_healthz(self, api_client):
        resp = api_client.get("/healthz")
        assert resp.status_code == 200

    def test_readyz(self, api_client):
        resp = api_client.get("/readyz")
        assert resp.status_code == 200
        assert resp.json()["checks"]["database"] == "ok"


class TestAuth:
    def test_register_login_me(self, api_client):
        resp = api_client.post("/api/auth/register", json={
            "email": "new@example.com", "password": "longenough123", "display_name": "New"})
        assert resp.status_code == 200
        token = resp.json()["access_token"]
        resp = api_client.post("/api/auth/login", json={
            "email": "new@example.com", "password": "longenough123"})
        assert resp.status_code == 200
        resp = api_client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
        assert resp.json()["email"] == "new@example.com"

    def test_wrong_password_rejected(self, api_client, user):
        resp = api_client.post("/api/auth/login", json={
            "email": "user@example.com", "password": "wrong-password"})
        assert resp.status_code == 401

    def test_unauthenticated_rejected(self, api_client):
        assert api_client.get("/api/articles").status_code == 401
        assert api_client.get("/api/events").status_code == 401
        assert api_client.get("/api/admin/overview").status_code == 401

    def test_invalid_token_rejected(self, api_client):
        resp = api_client.get("/api/auth/me", headers={"Authorization": "Bearer not.a.jwt"})
        assert resp.status_code == 401


class TestRBAC:
    def test_user_cannot_approve_sources(self, api_client, db, user):
        cand = SourceCandidate(name="C", domain="c.example", url="https://c.example/feed",
                               state="PENDING_REVIEW")
        db.add(cand)
        db.commit()
        resp = api_client.post(f"/api/sources/candidates/{cand.id}/approve", json={},
                               headers=auth_headers(user))
        assert resp.status_code == 403

    def test_admin_can_approve_sources(self, api_client, db, admin):
        cand = SourceCandidate(name="C", domain="c.example", url="https://c.example/feed",
                               state="PENDING_REVIEW")
        db.add(cand)
        db.commit()
        resp = api_client.post(f"/api/sources/candidates/{cand.id}/approve", json={},
                               headers=auth_headers(admin))
        assert resp.status_code == 200
        assert resp.json()["state"] == "APPROVED"

    def test_user_cannot_merge_events(self, api_client, db, user):
        _, _, e = seed_event(db)
        resp = api_client.post(f"/api/events/{e.id}/merge",
                               json={"source_event_id": str(uuid.uuid4())},
                               headers=auth_headers(user))
        assert resp.status_code == 403

    def test_user_cannot_access_admin(self, api_client, user):
        assert api_client.get("/api/admin/overview", headers=auth_headers(user)).status_code == 403


class TestTenantIsolation:
    def test_research_jobs_isolated(self, api_client, db, user, admin):
        resp = api_client.post("/api/research/jobs", json={"question": "private question one", "mode": "quick"},
                               headers=auth_headers(user))
        job_id = resp.json()["id"]
        # admin (other user) creates own job
        resp2 = api_client.post("/api/research/jobs", json={"question": "admin question two", "mode": "quick"},
                                headers=auth_headers(admin))
        # user lists only own jobs
        resp = api_client.get("/api/research/jobs", headers=auth_headers(user))
        ids = [j["id"] for j in resp.json()]
        assert job_id in ids
        assert resp2.json()["id"] not in ids
        # direct access to another user's job is forbidden
        resp = api_client.get(f"/api/research/jobs/{resp2.json()['id']}", headers=auth_headers(user))
        assert resp.status_code == 403

    def test_saved_items_isolated(self, api_client, db, user, admin):
        _, a, _ = seed_event(db)
        api_client.post("/api/saved", json={"item_type": "article", "item_id": str(a.id)},
                        headers=auth_headers(user))
        resp = api_client.get("/api/saved", headers=auth_headers(admin))
        assert resp.json() == []


class TestContentAPI:
    def test_articles_filters(self, api_client, db, user):
        seed_event(db)
        headers = auth_headers(user)
        assert len(api_client.get("/api/articles", headers=headers).json()) == 1
        assert len(api_client.get("/api/articles?category=business", headers=headers).json()) == 0
        assert len(api_client.get("/api/articles?q=test", headers=headers).json()) == 1
        assert len(api_client.get("/api/articles?min_importance=90", headers=headers).json()) == 0

    def test_event_detail(self, api_client, db, user):
        _, a, e = seed_event(db)
        resp = api_client.get(f"/api/events/{e.id}", headers=auth_headers(user))
        assert resp.status_code == 200
        data = resp.json()
        assert data["event"]["title"] == "Test event"
        assert len(data["articles"]) == 1
        assert "timeline" in data and "entities" in data

    def test_dashboard_uses_real_data(self, api_client, db, user):
        seed_event(db)
        resp = api_client.get("/api/dashboard", headers=auth_headers(user))
        data = resp.json()
        assert data["counts"]["active_sources"] == 1
        assert len(data["important_events"]) == 1


class TestResearchAPI:
    def test_job_run_and_export(self, api_client, db, user):
        seed_event(db)
        headers = auth_headers(user)
        resp = api_client.post("/api/research/jobs",
                               json={"question": "What is the test event article about?", "mode": "quick"},
                               headers=headers)
        job_id = resp.json()["id"]
        resp = api_client.post(f"/api/research/jobs/{job_id}/run", headers=headers)
        assert resp.json()["status"] == "completed"
        resp = api_client.get(f"/api/research/jobs/{job_id}", headers=headers)
        detail = resp.json()
        assert detail["report"] is not None
        assert detail["report"]["validation"]["all_references_resolve"]
        resp = api_client.get(f"/api/research/jobs/{job_id}/report.md", headers=headers)
        assert resp.status_code == 200
        assert "# Research Report" in resp.text


class TestAdminAPI:
    def test_overview_and_trigger(self, api_client, db, admin):
        headers = auth_headers(admin)
        resp = api_client.get("/api/admin/overview", headers=headers)
        assert resp.status_code == 200
        resp = api_client.post("/api/admin/trigger/sensing.rescore_events", headers=headers)
        assert resp.status_code == 200
        resp = api_client.post("/api/admin/trigger/sensing.evil_task", headers=headers)
        assert resp.status_code == 422

    def test_seed_sources_endpoint(self, api_client, db, admin):
        resp = api_client.post("/api/admin/seed-sources", headers=auth_headers(admin))
        assert resp.json()["created"] >= 4