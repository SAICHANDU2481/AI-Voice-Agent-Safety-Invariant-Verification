"""Application configuration loaded from environment variables with validation."""

from functools import lru_cache
from typing import List
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Centralized configuration for API, workers, database, queue, and AI providers."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    APP_ENV: str = "local"
    APP_NAME: str = "Yubi Voice Agent Safety & Invariant Platform"
    APP_VERSION: str = "1.0.0"
    LOG_LEVEL: str = "INFO"

    # Security & JWT
    JWT_SECRET_KEY: str = "yubi-dev-secret-change-in-production-64-chars-minimum-entropy"
    JWT_ALGORITHM: str = "HS256"
    JWT_ACCESS_TOKEN_EXPIRE_MINUTES: int = 120
    CORS_ORIGINS: str = "http://localhost:5173,http://localhost:3000,http://127.0.0.1:5173"

    # Database
    DATABASE_URL: str = "sqlite+aiosqlite:///./yubi_safety_local.db"
    SYNC_DATABASE_URL: str = "sqlite:///./yubi_safety_local.db"
    DB_POOL_SIZE: int = 20
    DB_MAX_OVERFLOW: int = 40

    # Queue / Redis / Celery
    REDIS_URL: str = "redis://localhost:6379/0"
    USE_INMEMORY_QUEUE: bool = True
    QUEUE_MAX_DEPTH: int = 50000
    CELERY_BROKER_URL: str = "redis://localhost:6379/0"
    CELERY_RESULT_BACKEND: str = "redis://localhost:6379/1"

    # AI / LLM Provider
    LLM_PROVIDER: str = "deterministic_only"  # ollama | openai_compatible | deterministic_only
    LLM_BASE_URL: str = "http://localhost:11434"
    LLM_API_KEY: str = ""
    LLM_MODEL: str = "llama3.2:3b"
    LLM_TIMEOUT_SECONDS: float = 8.0
    LLM_MAX_RETRIES: int = 2

    # Whisper Transcription Adapter
    WHISPER_PROVIDER: str = "mock_compatible"  # openai_compatible | mock_compatible
    WHISPER_BASE_URL: str = "http://localhost:9000"
    WHISPER_MODEL: str = "whisper-1"

    # Safety & Thresholds
    CONFIDENCE_REVIEW_THRESHOLD: float = 0.70
    HIGH_RISK_SCORE_THRESHOLD: float = 0.65
    CRITICAL_RISK_SCORE_THRESHOLD: float = 0.85
    RATE_LIMIT_PER_MINUTE: int = 6000
    MAX_TRANSCRIPT_CHARS: int = 60000
    MAX_TURNS_PER_CONVERSATION: int = 200

    @property
    def cors_origin_list(self) -> List[str]:
        return [origin.strip() for origin in self.CORS_ORIGINS.split(",") if origin.strip()]

    @property
    def is_sqlite(self) -> bool:
        return self.DATABASE_URL.startswith("sqlite")


@lru_cache
def get_settings() -> Settings:
    return Settings()
