"""Application configuration loaded from environment variables."""

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Central settings for the DocFlow API, worker, and eval harness."""

    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "DocFlow"
    environment: str = "development"
    log_level: str = "INFO"

    # Database URLs
    migration_database_url: str = (
        "postgresql+psycopg://docflow:docflow_dev_password@localhost:5432/docflow"
    )
    database_url: str = (
        "postgresql+asyncpg://docflow_app:docflow_app_password@localhost:5432/docflow"
    )
    sync_database_url: str = (
        "postgresql+psycopg://docflow_app:docflow_app_password@localhost:5432/docflow"
    )
    checkpoint_database_url: str = (
        "postgresql://docflow_app:docflow_app_password@localhost:5432/docflow"
    )

    # Redis & Celery
    redis_url: str = "redis://localhost:6379/0"
    celery_broker_url: str = "redis://localhost:6379/0"
    celery_result_backend: str = "redis://localhost:6379/1"
    celery_visibility_timeout: int = 60
    worker_lock_ttl_seconds: int = 12
    worker_lock_blocking_timeout_seconds: int = 3

    # Object storage (MinIO locally, S3 / GCS interoperable in cloud)
    s3_endpoint_url: str = "http://localhost:9000"
    s3_public_endpoint_url: str = "http://localhost:9000"
    s3_access_key: str = "docflow_minio"
    s3_secret_key: str = "docflow_minio_secret"
    s3_bucket: str = "docflow-documents"
    s3_region: str = "us-east-1"
    presigned_expire_seconds: int = 300
    max_upload_bytes: int = 20 * 1024 * 1024  # 20 MB

    # Auth & Security
    jwt_secret_key: str = Field(default="dev-only-change-me-in-production-32-bytes-minimum")
    jwt_algorithm: str = "HS256"
    session_secret_key: str = Field(default="dev-only-session-secret-change-me-in-production")
    access_token_expire_minutes: int = 30
    refresh_token_expire_days: int = 14
    google_client_id: str = ""
    google_client_secret: str = ""
    google_redirect_uri: str = "http://localhost:8000/auth/google/callback"
    frontend_url: str = "http://localhost:3000"

    # Rate limits (requests per minute)
    login_rate_limit_per_min: int = 20
    upload_rate_limit_per_min: int = 60

    # LLM & Embeddings
    llm_provider: str = "demo"  # demo | openai | anthropic | gemini
    embedding_provider: str = "local_hash"  # local_hash | openai
    openai_api_key: str = ""
    anthropic_api_key: str = ""
    google_api_key: str = ""
    openai_classify_model: str = "gpt-4o-mini"
    openai_extract_model: str = "gpt-4o"
    anthropic_extract_model: str = "claude-3-5-sonnet-latest"
    gemini_extract_model: str = "gemini-2.0-flash"
    openai_embedding_model: str = "text-embedding-3-small"
    embedding_dim: int = 384
    prompt_version: str = "v1"
    auto_approve_threshold: float = 0.85
    doc_cost_cap_usd: float = 0.50
    tenant_monthly_budget_usd: float = 50.00
    llm_timeout_seconds: float = 30.0

    # Observability
    sentry_dsn: str = ""
    langfuse_public_key: str = ""
    langfuse_secret_key: str = ""
    langfuse_host: str = "https://cloud.langfuse.com"
    otel_exporter_otlp_endpoint: str = ""


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached application settings."""
    return Settings()
