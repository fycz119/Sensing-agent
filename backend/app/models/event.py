"""Event domain: events, article links, history, entities and relations."""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import Float, ForeignKey, String, Text, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from ..db import JSONType, UTCDateTime, VectorType
from .common import Base, TimestampMixin, UUIDMixin


class Event(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "events"

    title: Mapped[str] = mapped_column(Text, nullable=False)
    summary: Mapped[str] = mapped_column(Text, default="")
    event_type: Mapped[str] = mapped_column(String(50), default="development", index=True)
    category: Mapped[str] = mapped_column(String(100), default="technology", index=True)
    topics: Mapped[list] = mapped_column(JSONType, default=list)
    first_detected_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    last_updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, index=True)
    importance_score: Mapped[float] = mapped_column(Float, default=0.0, index=True)
    importance_components: Mapped[dict] = mapped_column(JSONType, default=dict)
    confidence: Mapped[float] = mapped_column(Float, default=0.5)
    verification_status: Mapped[str] = mapped_column(String(30), default="unverified")  # unverified|source_reported|independently_confirmed
    centroid: Mapped[list | None] = mapped_column(VectorType(256), nullable=True)
    merged_into_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey("events.id"), nullable=True)
    owner_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id"), nullable=True, index=True)


class EventArticle(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "event_articles"

    event_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("events.id"), nullable=False, index=True)
    article_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("articles.id"), nullable=False, index=True)
    role: Mapped[str] = mapped_column(String(50), default="coverage")  # primary|implementation|benchmark|coverage|discussion
    confidence: Mapped[float] = mapped_column(Float, default=0.5)
    rationale: Mapped[dict] = mapped_column(JSONType, default=dict)

    __table_args__ = (UniqueConstraint("event_id", "article_id", name="uq_event_articles_pair"),)


class EventHistory(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "event_history"

    event_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("events.id"), nullable=False, index=True)
    action: Mapped[str] = mapped_column(String(50), nullable=False)  # created|article_added|merged|split|updated
    detail: Mapped[dict] = mapped_column(JSONType, default=dict)
    actor: Mapped[str] = mapped_column(String(100), default="system")


class Entity(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "entities"

    canonical_name: Mapped[str] = mapped_column(String(255), nullable=False)
    normalized_name: Mapped[str] = mapped_column(String(255), nullable=False, unique=True)
    entity_type: Mapped[str] = mapped_column(String(50), nullable=False, index=True)  # company|product|person|institution|model|framework|technology|repository|investor|funding_round
    aliases: Mapped[list] = mapped_column(JSONType, default=list)
    attributes: Mapped[dict] = mapped_column(JSONType, default=dict)
    mention_count: Mapped[int] = mapped_column(default=0)


class EventEntity(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "event_entities"

    event_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("events.id"), nullable=False, index=True)
    entity_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("entities.id"), nullable=False, index=True)
    role: Mapped[str] = mapped_column(String(50), default="mentioned")

    __table_args__ = (UniqueConstraint("event_id", "entity_id", name="uq_event_entities_pair"),)


class EntityRelation(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "entity_relations"

    entity_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("entities.id"), nullable=False, index=True)
    related_entity_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("entities.id"), nullable=False)
    relation_type: Mapped[str] = mapped_column(String(50), nullable=False)  # develops|acquired|invested_in|alias_of
    evidence: Mapped[dict] = mapped_column(JSONType, default=dict)

    __table_args__ = (UniqueConstraint("entity_id", "related_entity_id", "relation_type", name="uq_entity_relations_triple"),)