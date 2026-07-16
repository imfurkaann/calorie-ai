"""
CaloriAI — Core Configuration Module
=====================================
All application settings are loaded from environment variables (.env file).
Pydantic-Settings provides type safety, validation, and helpful error messages
when required variables are missing.

Usage:
    from app.core.config import settings
    print(settings.APP_NAME)
"""

from functools import lru_cache
from typing import List, Optional

from pydantic import AnyHttpUrl, Field, PostgresDsn, RedisDsn, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """
    Central configuration class for CaloriAI.
    All values are loaded from environment variables or .env file.
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",  # Ignore unknown env vars gracefully
    )

    # ──────────────────────────────────────────────────────────
    # APPLICATION
    # ──────────────────────────────────────────────────────────
    APP_NAME: str = "CaloriAI"
    APP_ENV: str = Field(default="development", pattern="^(development|staging|production)$")
    APP_HOST: str = "0.0.0.0"
    APP_PORT: int = Field(default=8000, ge=1, le=65535)
    APP_DEBUG: bool = False
    SECRET_KEY: str = Field(min_length=32)

    @property
    def is_production(self) -> bool:
        return self.APP_ENV == "production"

    @property
    def is_development(self) -> bool:
        return self.APP_ENV == "development"

    # ──────────────────────────────────────────────────────────
    # DATABASE
    # ──────────────────────────────────────────────────────────
    POSTGRES_HOST: str = "localhost"
    POSTGRES_PORT: int = 5432
    POSTGRES_DB: str = "calori_tracker"
    POSTGRES_USER: str = "calori_user"
    POSTGRES_PASSWORD: str = "change_me_in_production"

    DATABASE_URL: str = "sqlite+aiosqlite:///./dev.db"  # Override with postgresql+asyncpg://... in production
    DATABASE_POOL_SIZE: int = Field(default=10, ge=1, le=50)
    DATABASE_MAX_OVERFLOW: int = Field(default=10, ge=0, le=50)
    DATABASE_POOL_TIMEOUT: int = 30

    # ──────────────────────────────────────────────────────────
    # REDIS
    # ──────────────────────────────────────────────────────────
    REDIS_URL: str = "redis://localhost:6379/0"
    REDIS_CACHE_TTL: int = Field(default=3600, ge=60)  # seconds
    REDIS_MAX_CONNECTIONS: int = 20

    # ──────────────────────────────────────────────────────────
    # AI PROVIDERS
    # ──────────────────────────────────────────────────────────
    OPENAI_API_KEY: str
    GEMINI_API_KEY: Optional[str] = None
    ANTHROPIC_API_KEY: Optional[str] = None  # Optional 3rd fallback

    # ──────────────────────────────────────────────────────────
    # AI CONFIGURATION
    # ──────────────────────────────────────────────────────────
    # Cost-aware cascade: start with the mini model and escalate only when
    # deterministic quality signals say the result is ambiguous or complex.
    AI_PRIMARY_MODEL: str = "gpt-5.6-terra"
    AI_CHEAP_MODEL: str = "gpt-5.4-mini"
    AI_FALLBACK_MODEL: str = "gemini/gemini-3.5-flash"
    AI_SECONDARY_FALLBACK_MODEL: Optional[str] = None
    AI_MAX_TOKENS: int = Field(default=1200, ge=100, le=4096)
    AI_CHEAP_INPUT_USD_PER_M: float = Field(default=0.75, ge=0)
    AI_CHEAP_OUTPUT_USD_PER_M: float = Field(default=4.50, ge=0)
    AI_PRIMARY_INPUT_USD_PER_M: float = Field(default=2.50, ge=0)
    AI_PRIMARY_OUTPUT_USD_PER_M: float = Field(default=15.00, ge=0)
    AI_TEMPERATURE: float = Field(default=0.1, ge=0.0, le=1.0)
    AI_IMAGE_DETAIL: str = Field(default="high", pattern="^(low|high|auto)$")
    AI_ESCALATION_ENABLED: bool = True
    AI_IDENTIFICATION_ESCALATION_THRESHOLD: float = Field(default=0.72, ge=0.0, le=1.0)
    AI_PORTION_ESCALATION_THRESHOLD: float = Field(default=0.55, ge=0.0, le=1.0)
    AI_COMPLEX_ITEM_COUNT: int = Field(default=4, ge=2, le=20)
    AI_TIMEOUT_SECONDS: int = Field(default=30, ge=5, le=120)
    AI_MAX_RETRIES: int = Field(default=3, ge=1, le=10)
    AI_RETRY_DELAY_SECONDS: float = 2.0

    # ──────────────────────────────────────────────────────────
    # NUTRITION DATABASES
    # ──────────────────────────────────────────────────────────
    USDA_API_KEY: str = "DEMO_KEY"
    USDA_BASE_URL: str = "https://api.nal.usda.gov/fdc/v1"
    USDA_RATE_LIMIT_PER_HOUR: int = 1000
    OPENFOODFACTS_BASE_URL: str = "https://world.openfoodfacts.org/api/v2"

    # ──────────────────────────────────────────────────────────
    # IMAGE PROCESSING
    # ──────────────────────────────────────────────────────────
    MAX_IMAGE_SIZE_MB: int = Field(default=10, ge=1, le=50)
    ALLOWED_IMAGE_TYPES: str = "jpeg,jpg,png,webp,heic,heif"
    IMAGE_RESIZE_MAX_DIMENSION: int = Field(default=1536, ge=256, le=4096)
    IMAGE_MAX_PIXELS: int = Field(default=25_000_000, ge=1_000_000, le=100_000_000)
    EXIF_STRIP_ENABLED: bool = True

    @property
    def max_image_size_bytes(self) -> int:
        return self.MAX_IMAGE_SIZE_MB * 1024 * 1024

    @property
    def allowed_image_types_list(self) -> List[str]:
        return [t.strip().lower() for t in self.ALLOWED_IMAGE_TYPES.split(",")]

    # ──────────────────────────────────────────────────────────
    # RATE LIMITING
    # ──────────────────────────────────────────────────────────
    RATE_LIMIT_ANALYZE_PER_USER: str = "10/minute"
    RATE_LIMIT_GLOBAL: str = "1000/minute"

    # ──────────────────────────────────────────────────────────
    # SECURITY & AUTH
    # ──────────────────────────────────────────────────────────
    API_KEY_LENGTH: int = 32
    JWT_SECRET_KEY: str = Field(min_length=32)
    JWT_ALGORITHM: str = "HS256"
    JWT_EXPIRE_MINUTES: int = Field(default=60, ge=5)
    CORS_ORIGINS: str = "http://localhost:3000,http://localhost:5173"

    @property
    def cors_origins_list(self) -> List[str]:
        return [origin.strip() for origin in self.CORS_ORIGINS.split(",")]

    # ──────────────────────────────────────────────────────────
    # CELERY
    # ──────────────────────────────────────────────────────────
    CELERY_TASK_ALWAYS_EAGER: bool = False
    CELERY_BROKER_URL: str = "redis://localhost:6379/1"
    CELERY_RESULT_BACKEND: str = "redis://localhost:6379/2"
    CELERY_TASK_SOFT_TIME_LIMIT: int = 90   # seconds — soft limit (raises exception)
    CELERY_TASK_HARD_TIME_LIMIT: int = 120  # seconds — hard limit (kills worker)
    CELERY_WORKER_CONCURRENCY: int = 4
    CELERY_TASK_MAX_RETRIES: int = 3

    # ──────────────────────────────────────────────────────────
    # MONITORING & OBSERVABILITY
    # ──────────────────────────────────────────────────────────
    SENTRY_DSN: Optional[str] = None
    LOG_LEVEL: str = Field(default="INFO", pattern="^(DEBUG|INFO|WARNING|ERROR|CRITICAL)$")
    LOG_JSON_FORMAT: bool = False


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """
    Returns a cached Settings instance.
    Using lru_cache ensures the .env file is only parsed once at startup,
    not on every request.
    """
    return Settings()


# Module-level singleton for easy import
settings = get_settings()
