"""Database engine, session and dialect-portable column types.

Production targets PostgreSQL 16 + pgvector. Development/tests run on SQLite
with JSON-encoded vectors; similarity search falls back to Python-side cosine.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any, Iterator

from sqlalchemy import JSON, DateTime, MetaData, Uuid, create_engine
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from sqlalchemy.types import TypeDecorator

from .config import get_settings

NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


def _json_type():
    return JSON().with_variant(JSONB(), "postgresql")


JSONType = _json_type()


def _vector_type(dim: int):
    from pgvector.sqlalchemy import Vector

    return Vector(dim).with_variant(JSON(), "sqlite")


def VectorType(dim: int):
    return _vector_type(dim)


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def ensure_utc(dt: datetime | None) -> datetime | None:
    """SQLite returns naive datetimes; normalize everything to aware UTC."""
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def new_uuid() -> uuid.UUID:
    return uuid.uuid4()


def UUIDPk():
    from sqlalchemy.orm import mapped_column

    return mapped_column(Uuid(as_uuid=True), primary_key=True, default=new_uuid)


def UTCDateTime():
    return DateTime(timezone=True)


_engine = None
_SessionLocal: sessionmaker[Session] | None = None


def get_engine():
    global _engine
    if _engine is None:
        settings = get_settings()
        kwargs: dict[str, Any] = {"pool_pre_ping": True}
        if settings.is_sqlite:
            kwargs["connect_args"] = {"check_same_thread": False, "timeout": 30}
        else:
            kwargs["pool_size"] = 5
            kwargs["max_overflow"] = 5
        _engine = create_engine(settings.database_url, **kwargs)
        if settings.is_sqlite:
            from sqlalchemy import event, text

            @event.listens_for(_engine, "connect")
            def _sqlite_pragmas(dbapi_conn, _record):
                cursor = dbapi_conn.cursor()
                cursor.execute("PRAGMA journal_mode=WAL")
                cursor.execute("PRAGMA busy_timeout=30000")
                cursor.close()
    return _engine


def get_sessionmaker() -> sessionmaker[Session]:
    global _SessionLocal
    if _SessionLocal is None:
        _SessionLocal = sessionmaker(bind=get_engine(), expire_on_commit=False)
    return _SessionLocal


def get_db() -> Iterator[Session]:
    """FastAPI dependency."""
    db = get_sessionmaker()()
    try:
        yield db
    finally:
        db.close()


def session_scope() -> Session:
    return get_sessionmaker()()


def reset_engine() -> None:
    """Used by tests to rebind to a fresh database."""
    global _engine, _SessionLocal
    if _engine is not None:
        _engine.dispose()
    _engine = None
    _SessionLocal = None


def init_db() -> None:
    """Create tables for dev/test. Production uses Alembic migrations."""
    from . import models  # noqa: F401  (register all models)

    engine = get_engine()
    if not get_settings().is_sqlite:
        from sqlalchemy import text

        with engine.connect() as conn:
            conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
            conn.commit()
    Base.metadata.create_all(engine)