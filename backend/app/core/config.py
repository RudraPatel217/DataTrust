"""Application configuration with environment validation and production safety checks."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Central configuration loaded from environment variables or .env."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    APP_NAME: str = "DataTrust"
    ENVIRONMENT: Literal["development", "test", "production"] = "development"
    DEBUG: bool = False
    API_V1_PREFIX: str = "/api/v1"
    LOG_LEVEL: str = "INFO"

    SECRET_KEY: str = Field(
        default="dev-only-insecure-key-replace-in-production-at-least-32-chars"
    )

    DATABASE_URL: str = "sqlite:///./datatrust_dev.db"
    DB_POOL_SIZE: int = 10
    DB_MAX_OVERFLOW: int = 20

    SESSION_COOKIE_NAME: str = "datatrust_session"
    SESSION_TTL_MINUTES: int = 480
    COOKIE_SECURE: bool = False
    COOKIE_SAMESITE: Literal["lax", "strict", "none"] = "lax"
    CORS_ALLOWED_ORIGINS: str = "http://localhost:3000"

    RATE_LIMIT_AUTH_PER_MINUTE: int = 10
    RATE_LIMIT_API_PER_MINUTE: int = 120
    AUTH_LOCKOUT_THRESHOLD: int = 5
    AUTH_LOCKOUT_BASE_SECONDS: int = 60
    PASSWORD_RESET_TTL_MINUTES: int = 15

    STORAGE_ROOT: str = "./storage"
    MAX_UPLOAD_SIZE_BYTES: int = 25 * 1024 * 1024  # 25 MB
    MAX_UNCOMPRESSED_SIZE_BYTES: int = 100 * 1024 * 1024  # 100 MB
    MAX_COMPRESSION_RATIO: float = 50.0
    MAX_ROWS: int = 250_000
    MAX_COLUMNS: int = 200
    PARSE_TIMEOUT_SECONDS: int = 30
    WORKER_CONCURRENCY: int = 4
    DEFAULT_RETENTION_DAYS: int = 90

    @field_validator("CORS_ALLOWED_ORIGINS")
    @classmethod
    def validate_cors(cls, v: str) -> str:
        origins = [o.strip() for o in v.split(",") if o.strip()]
        if "*" in origins:
            raise ValueError("Wildcard '*' is forbidden in CORS_ALLOWED_ORIGINS")
        return ",".join(origins)

    @property
    def cors_origins_list(self) -> list[str]:
        return [o.strip() for o in self.CORS_ALLOWED_ORIGINS.split(",") if o.strip()]

    @property
    def storage_path(self) -> Path:
        return Path(self.STORAGE_ROOT).resolve()

    @model_validator(mode="after")
    def validate_production_security(self) -> "Settings":
        if self.COOKIE_SAMESITE == "none" and not self.COOKIE_SECURE:
            raise ValueError("COOKIE_SECURE must be true when COOKIE_SAMESITE='none'")
        if self.ENVIRONMENT == "production":
            if self.DEBUG:
                raise ValueError("DEBUG must be false in production")
            if (
                len(self.SECRET_KEY) < 32
                or "CHANGE_ME" in self.SECRET_KEY
                or "dev-only" in self.SECRET_KEY
                or "replace-in-production" in self.SECRET_KEY
            ):
                raise ValueError("A strong SECRET_KEY (>=32 chars) is required in production")
            if not self.COOKIE_SECURE:
                raise ValueError("COOKIE_SECURE must be true in production")
            if self.DATABASE_URL.startswith("sqlite"):
                raise ValueError("SQLite is not permitted in production; configure PostgreSQL")
        return self


@lru_cache
def get_settings() -> Settings:
    """Return cached Settings instance."""
    return Settings()
