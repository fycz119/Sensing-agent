"""User domain: users, topics, preferences, saved items."""
from __future__ import annotations

import uuid

from sqlalchemy import Boolean, ForeignKey, Integer, String, Text, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from ..db import JSONType
from .common import Base, TimestampMixin, UUIDMixin


class User(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "users"

    email: Mapped[str] = mapped_column(String(255), nullable=False, unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    display_name: Mapped[str] = mapped_column(String(100), default="")
    role: Mapped[str] = mapped_column(String(20), default="user")  # user|admin
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    timezone: Mapped[str] = mapped_column(String(64), default="UTC")
    language: Mapped[str] = mapped_column(String(16), default="en")


class Topic(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "topics"

    owner_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id"), nullable=True, index=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    taxonomy_path: Mapped[str] = mapped_column(String(255), default="", index=True)
    description: Mapped[str] = mapped_column(Text, default="")
    is_custom: Mapped[bool] = mapped_column(Boolean, default=False)
    monitoring_enabled: Mapped[bool] = mapped_column(Boolean, default=True)

    __table_args__ = (UniqueConstraint("owner_id", "name", name="uq_topics_owner_name"),)


class TopicKeyword(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "topic_keywords"

    topic_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("topics.id"), nullable=False, index=True)
    keyword: Mapped[str] = mapped_column(String(255), nullable=False)
    weight: Mapped[int] = mapped_column(Integer, default=1)

    __table_args__ = (UniqueConstraint("topic_id", "keyword", name="uq_topic_keywords_pair"),)


class TopicSource(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "topic_sources"

    topic_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("topics.id"), nullable=False, index=True)
    source_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("sources.id"), nullable=False)

    __table_args__ = (UniqueConstraint("topic_id", "source_id", name="uq_topic_sources_pair"),)


class TopicEvent(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "topic_events"

    topic_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("topics.id"), nullable=False, index=True)
    event_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("events.id"), nullable=False)
    relevance: Mapped[int] = mapped_column(Integer, default=1)

    __table_args__ = (UniqueConstraint("topic_id", "event_id", name="uq_topic_events_pair"),)


class UserPreference(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "user_preferences"

    user_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id"), nullable=False, unique=True)
    theme: Mapped[str] = mapped_column(String(20), default="dark")
    briefing_hour_utc: Mapped[int] = mapped_column(Integer, default=6)
    categories: Mapped[list] = mapped_column(JSONType, default=list)
    extra: Mapped[dict] = mapped_column(JSONType, default=dict)


class SavedItem(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "saved_items"

    user_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id"), nullable=False, index=True)
    item_type: Mapped[str] = mapped_column(String(30), nullable=False)  # article|event|report
    item_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    note: Mapped[str] = mapped_column(Text, default="")

    __table_args__ = (UniqueConstraint("user_id", "item_type", "item_id", name="uq_saved_items_triple"),)