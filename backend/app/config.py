"""Application settings. All secrets come from environment variables."""
from __future__ import annotations

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="SENSING_", env_file=".env", extra="ignore")

    environment: str = "development"
    database_url: str = "sqlite:///./sensing_dev.db"
    redis_url: str = "redis://localhost:6379/0"
    celery_task_always_eager: bool = True

    jwt_secret: str = "dev-insecure-secret-change-me"
    jwt_expire_minutes: int = 60 * 24
    cors_origins: list[str] = ["http://localhost:3000"]

    admin_email: str = "admin@localhost"
    admin_password: str = ""  # if empty, no admin is bootstrapped

    # LLM providers
    openai_api_key: str = ""
    openai_base_url: str = "https://api.openai.com/v1"
    openai_model: str = "gpt-4o-mini"
    anthropic_api_key: str = ""
    anthropic_base_url: str = "https://api.anthropic.com"
    anthropic_model: str = "claude-3-5-haiku-latest"
    embedding_provider: str = "local"  # "local" | "openai"
    embedding_model: str = "text-embedding-3-small"
    embedding_dim: int = 256
    llm_timeout_seconds: float = 60.0
    llm_max_retries: int = 2

    daily_llm_budget_usd: float = 5.0
    per_task_budget_usd: float = 1.0

    github_token: str = ""
    user_agent: str = "SensingIntelligence/0.1 (+https://sensing.laizheli.cloud)"

    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = ""
    smtp_starttls: bool = True

    # Ingestion controls
    http_timeout_seconds: float = 30.0
    http_max_retries: int = 3
    max_articles_per_run: int = 100

    @property
    def is_production(self) -> bool:
        return self.environment.lower() == "production"

    @property
    def is_sqlite(self) -> bool:
        return self.database_url.startswith("sqlite")


@lru_cache
def get_settings() -> Settings:
    return Settings()