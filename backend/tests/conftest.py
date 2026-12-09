"""Shared fixtures: fresh SQLite DB per test, admin/user, deterministic settings."""
from __future__ import annotations

import os

import pytest


@pytest.fixture()
def db(tmp_path, monkeypatch):
    # Optional: run the whole suite against a real Postgres+pgvector instance
    # by exporting SENSING_TEST_DATABASE_URL (schema is rebuilt per test).
    pg_url = os.environ.get("SENSING_TEST_DATABASE_URL")
    monkeypatch.setenv("SENSING_DATABASE_URL", pg_url or f"sqlite:///{tmp_path}/test.db")
    monkeypatch.setenv("SENSING_CELERY_TASK_ALWAYS_EAGER", "true")
    monkeypatch.setenv("SENSING_OPENAI_API_KEY", "")
    monkeypatch.setenv("SENSING_ANTHROPIC_API_KEY", "")
    monkeypatch.setenv("SENSING_EMBEDDING_PROVIDER", "local")
    monkeypatch.setenv("SENSING_HTTP_MAX_RETRIES", "0")
    monkeypatch.setenv("SENSING_DAILY_LLM_BUDGET_USD", "5.0")

    from app.config import get_settings

    get_settings.cache_clear()
    from app import db as appdb

    appdb.reset_engine()
    if pg_url:
        appdb.Base.metadata.drop_all(appdb.get_engine())
    appdb.init_db()
    session = appdb.session_scope()
    yield session
    session.close()
    appdb.reset_engine()
    get_settings.cache_clear()


@pytest.fixture()
def admin(db):
    from app.core.security import hash_password
    from app.models.user import User

    user = User(email="admin@example.com", password_hash=hash_password("admin-pass-123"),
                role="admin", display_name="Admin")
    db.add(user)
    db.commit()
    return user


@pytest.fixture()
def user(db):
    from app.core.security import hash_password
    from app.models.user import User

    user = User(email="user@example.com", password_hash=hash_password("user-pass-123"),
                role="user", display_name="User")
    db.add(user)
    db.commit()
    return user


@pytest.fixture()
def api_client(db):
    from fastapi.testclient import TestClient

    from app.main import create_app

    app = create_app(bootstrap=False)
    with TestClient(app) as client:
        yield client


def auth_headers(user) -> dict:
    from app.core.security import create_access_token

    return {"Authorization": f"Bearer {create_access_token(user.id, user.role)}"}