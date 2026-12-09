"""Worker/scheduling tests: durable state, idempotency, dead letters, outbox, migrations."""
from __future__ import annotations

import uuid

import pytest

from app.models.scheduling import DeadLetterTask, OutboxEvent, TaskRun


class TestTaskPersistence:
    def test_task_run_recorded(self, db):
        from app.workers import tasks

        result = tasks.rescore_events.apply().get()
        assert result["skipped"] is False
        run = db.query(TaskRun).filter_by(task_name="rescore_events").one()
        assert run.status == "success"
        assert run.data_cutoff_at is not None

    def test_idempotency_key_prevents_duplicate(self, db):
        from app.workers import tasks

        r1 = tasks.generate_briefing_task.apply(kwargs={"kind": "daily_global"}).get()
        r2 = tasks.generate_briefing_task.apply(kwargs={"kind": "daily_global"}).get()
        assert r1["skipped"] is False
        assert r2["skipped"] is True
        assert db.query(TaskRun).filter_by(task_name="generate_briefing").count() == 1

    def test_failure_then_dead_letter(self, db, monkeypatch):
        from app.workers import tasks

        def boom(db_):
            raise RuntimeError("persistent failure")

        monkeypatch.setattr(tasks, "_execute_tracked", tasks._execute_tracked)  # no-op keep ref
        for _ in range(tasks.MAX_ATTEMPTS):
            result = tasks._execute_tracked("failing_task", boom, idempotency_key="fail:test")
        assert result["dead"] is True
        dl = db.query(DeadLetterTask).filter_by(task_name="failing_task").one()
        assert dl.attempts == tasks.MAX_ATTEMPTS
        run = db.query(TaskRun).filter_by(idempotency_key="fail:test").one()
        assert run.status == "dead"

    def test_outbox_dedup_and_publish(self, db):
        from app.workers import tasks

        tasks.enqueue_outbox(db, "briefing.generated", {"briefing_id": str(uuid.uuid4())},
                             dedup_key="test:1")
        tasks.enqueue_outbox(db, "briefing.generated", {"briefing_id": str(uuid.uuid4())},
                             dedup_key="test:1")
        db.commit()
        assert db.query(OutboxEvent).count() == 1
        result = tasks.publish_outbox.apply().get()
        assert result["published"] == 1
        assert db.query(OutboxEvent).one().published_at is not None

    def test_worker_restart_keeps_state(self, db):
        """Durable state lives in the DB, not Redis: a fresh session sees it."""
        from app.db import session_scope
        from app.workers import tasks

        tasks.startup_intelligence.apply().get()
        fresh = session_scope()
        try:
            run = fresh.query(TaskRun).filter_by(task_name="startup_intelligence").one()
            assert run.status == "success"
        finally:
            fresh.close()

    def test_dead_letter_replay(self, db):
        from app.workers import tasks

        dl = DeadLetterTask(task_name="sensing.rescore_events", args={}, error={"message": "old"}, attempts=3)
        db.add(dl)
        db.commit()
        result = tasks.replay_dead_letter(str(dl.id))
        assert result["replayed"] is True
        db.refresh(dl)
        assert dl.replayed_at is not None


class TestMigrations:
    def test_alembic_upgrade_head_creates_schema(self, tmp_path, monkeypatch):
        import subprocess
        import sys
        from pathlib import Path

        db_file = tmp_path / "mig.db"
        backend_dir = Path(__file__).resolve().parents[1]
        env = {**__import__("os").environ, "SENSING_DATABASE_URL": f"sqlite:///{db_file}"}
        proc = subprocess.run(
            [sys.executable, "-m", "alembic", "upgrade", "head"],
            cwd=backend_dir, env=env, capture_output=True, text=True, timeout=120)
        assert proc.returncode == 0, proc.stderr
        import sqlite3

        conn = sqlite3.connect(db_file)
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        conn.close()
        assert {"sources", "articles", "events", "research_jobs", "briefings",
                "llm_usage", "task_runs", "alembic_version"} <= tables
        assert len(tables) >= 50

    def test_alembic_downgrade_removes_schema(self, tmp_path):
        import subprocess
        import sys
        from pathlib import Path

        db_file = tmp_path / "mig2.db"
        backend_dir = Path(__file__).resolve().parents[1]
        env = {**__import__("os").environ, "SENSING_DATABASE_URL": f"sqlite:///{db_file}"}
        for args in (["upgrade", "head"], ["downgrade", "base"]):
            proc = subprocess.run([sys.executable, "-m", "alembic", *args],
                                  cwd=backend_dir, env=env, capture_output=True, text=True, timeout=120)
            assert proc.returncode == 0, proc.stderr
        import sqlite3

        conn = sqlite3.connect(db_file)
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        conn.close()
        assert "articles" not in tables