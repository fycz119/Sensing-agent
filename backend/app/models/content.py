"""Content domain: articles, versions, embeddings, metadata, relations."""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import Float, ForeignKey, Integer, String, Text, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from ..db import JSONType, UTCDateTime, VectorType
from .common import Base, TimestampMixin, UUIDMixin


class Article(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "articles"

    source_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("sources.id"), nullable=False, index=True)
    canonical_url: Mapped[str] = mapped_column(Text, nullable=False)
    source_external_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    summary: Mapped[str] = mapped_column(Text, default="")
    author: Mapped[str] = mapped_column(String(500), default="")
    published_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True, index=True)
    collected_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    language: Mapped[str] = mapped_column(String(16), default="en")
    category: Mapped[str] = mapped_column(String(100), default="technology", index=True)
    topics: Mapped[list] = mapped_column(JSONType, default=list)  # taxonomy paths
    classification_method: Mapped[str] = mapped_column(String(30), default="rules")
    tags: Mapped[list] = mapped_column(JSONType, default=list)
    content_kind: Mapped[str] = mapped_column(String(30), default="article")  # article|paper|repo|discussion|announcement
    importance_score: Mapped[float] = mapped_column(Float, default=0.0, index=True)
    importance_components: Mapped[dict] = mapped_column(JSONType, default=dict)
    duplicate_of_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey("articles.id"), nullable=True)
    raw_reference: Mapped[dict] = mapped_column(JSONType, default=dict)
    owner_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id"), nullable=True, index=True)

    __table_args__ = (
        UniqueConstraint("source_id", "source_external_id", name="uq_articles_source_external"),
        UniqueConstraint("canonical_url", "content_hash", name="uq_articles_url_hash"),
    )


class ArticleVersion(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "article_versions"

    article_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("articles.id"), nullable=False, index=True)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    summary: Mapped[str] = mapped_column(Text, default="")
    changed_fields: Mapped[dict] = mapped_column(JSONType, default=dict)


class ArticleEmbedding(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "article_embeddings"

    article_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("articles.id"), nullable=False, unique=True)
    provider: Mapped[str] = mapped_column(String(50), nullable=False)
    model: Mapped[str] = mapped_column(String(100), nullable=False)
    dim: Mapped[int] = mapped_column(Integer, nullable=False)
    embedding: Mapped[list] = mapped_column(VectorType(256), nullable=False)


class ArticleMetadata(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "article_metadata"

    article_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("articles.id"), nullable=False, index=True)
    key: Mapped[str] = mapped_column(String(100), nullable=False)
    value: Mapped[dict] = mapped_column(JSONType, default=dict)

    __table_args__ = (UniqueConstraint("article_id", "key", name="uq_article_metadata_article_key"),)


class ArticleRelation(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "article_relations"

    article_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("articles.id"), nullable=False, index=True)
    related_article_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("articles.id"), nullable=False)
    relation_type: Mapped[str] = mapped_column(String(50), nullable=False)  # duplicate|related|cites
    confidence: Mapped[float] = mapped_column(Float, default=0.0)
    rationale: Mapped[dict] = mapped_column(JSONType, default=dict)

    __table_args__ = (UniqueConstraint("article_id", "related_article_id", "relation_type", name="uq_article_relations_pair"),)