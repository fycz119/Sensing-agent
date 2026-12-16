"""FastAPI application factory."""
from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .config import get_settings
from .core.logging import configure_logging, get_logger

log = get_logger(__name__)


def create_app(bootstrap: bool = True) -> FastAPI:
    configure_logging()
    settings = get_settings()
    app = FastAPI(title="Sensing Global Intelligence API", version="0.1.0")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type"],
    )

    from .api import admin, auth, content, dashboard, health, intel, notifications, public, research, sources
    # Register Celery task definitions in-process so eager-mode triggers resolve.
    from .workers import tasks as _worker_tasks  # noqa: F401

    for module in (health, auth, sources, content, research, intel, notifications, admin, dashboard, public):
        app.include_router(module.router)

    if bootstrap:
        _bootstrap(app)
    return app


def _bootstrap(app: FastAPI) -> None:
    settings = get_settings()
    from .db import get_engine, init_db

    if settings.is_sqlite:
        init_db()
    else:
        # Production schema is managed by Alembic; verify connectivity only.
        from sqlalchemy import inspect, text

        engine = get_engine()
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        if "users" not in inspect(engine).get_table_names():
            log.warning("Database schema missing — run `alembic upgrade head` before serving traffic")
            return

    if settings.admin_password:
        from sqlalchemy import select

        from .agents.source_admin import seed_initial_sources
        from .core.security import hash_password
        from .db import session_scope
        from .models.user import User, UserPreference

        db = session_scope()
        try:
            admin = db.execute(select(User).where(User.email == settings.admin_email.lower())).scalar_one_or_none()
            if admin is None:
                admin = User(email=settings.admin_email.lower(),
                             password_hash=hash_password(settings.admin_password),
                             role="admin", display_name="Administrator")
                db.add(admin)
                db.flush()
                db.add(UserPreference(user_id=admin.id))
                log.info("bootstrap admin created")
            created = seed_initial_sources(db, admin)
            db.commit()
            if created:
                log.info(f"seeded {created} initial sources")
        finally:
            db.close()


app = create_app()