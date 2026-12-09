"""Pydantic request/response schemas."""
from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    display_name: str = ""


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    role: str
    user_id: uuid.UUID


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    email: str
    display_name: str
    role: str
    timezone: str
    language: str


class UserUpdateRequest(BaseModel):
    display_name: str | None = None
    timezone: str | None = None
    language: str | None = None


class SourceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    name: str
    domain: str
    url: str
    adapter_type: str
    category: str
    language: str
    state: str
    collection_interval_minutes: int
    reliability_weight: float
    last_success_at: datetime | None
    failure_count: int
    health_status: str


class CandidateOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    name: str
    domain: str
    url: str
    category: str
    language: str
    source_type: str
    discovery_reason: str
    proposed_method: str
    terms_info: str
    estimated_interval_minutes: int
    quality_assessment: dict
    last_verified_at: datetime | None
    state: str


class ApproveCandidateRequest(BaseModel):
    adapter_type: str | None = None
    config: dict | None = None


class StateTransitionRequest(BaseModel):
    state: str


class RejectRequest(BaseModel):
    reason: str = ""


class ArticleOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    source_id: uuid.UUID
    canonical_url: str
    title: str
    summary: str
    author: str
    published_at: datetime | None
    collected_at: datetime
    language: str
    category: str
    topics: list
    classification_method: str
    tags: list
    content_kind: str
    importance_score: float
    importance_components: dict
    duplicate_of_id: uuid.UUID | None


class EventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    title: str
    summary: str
    event_type: str
    category: str
    topics: list
    first_detected_at: datetime
    last_updated_at: datetime
    importance_score: float
    importance_components: dict
    confidence: float
    verification_status: str
    merged_into_id: uuid.UUID | None


class MergeEventsRequest(BaseModel):
    source_event_id: uuid.UUID


class SplitEventRequest(BaseModel):
    article_ids: list[uuid.UUID]


class ResearchJobRequest(BaseModel):
    question: str = Field(min_length=5, max_length=2000)
    mode: str = Field(default="quick", pattern="^(quick|deep|event|scheduled)$")
    event_id: uuid.UUID | None = None
    topic_id: uuid.UUID | None = None
    budget_usd: float = Field(default=1.0, ge=0.0, le=10.0)


class ResearchJobOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    question: str
    mode: str
    event_id: uuid.UUID | None
    status: str
    current_step: str
    plan: dict
    budget_usd: float
    spent_usd: float
    error: dict | None
    created_at: datetime
    finished_at: datetime | None


class TopicRequest(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    taxonomy_path: str = ""
    description: str = ""
    keywords: list[str] = []


class TopicOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    name: str
    taxonomy_path: str
    description: str
    is_custom: bool
    monitoring_enabled: bool


class NotificationPreferenceRequest(BaseModel):
    email_enabled: bool = False
    email_address: str = ""
    daily_briefing: bool = True
    weekly_report: bool = True
    event_alerts: bool = False
    event_alert_min_score: int = Field(default=80, ge=0, le=100)
    timezone: str = "UTC"


class BudgetUpdateRequest(BaseModel):
    daily_llm_budget_usd: float | None = Field(default=None, ge=0)
    agent_name: str | None = None
    daily_usd_limit: float | None = Field(default=None, ge=0)
    per_run_usd_limit: float | None = Field(default=None, ge=0)


class SavedItemRequest(BaseModel):
    item_type: str = Field(pattern="^(article|event|report)$")
    item_id: uuid.UUID
    note: str = ""