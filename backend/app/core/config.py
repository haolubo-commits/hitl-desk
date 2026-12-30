"""Typed application configuration backed by environment variables."""

from functools import lru_cache

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime settings for the HitlDesk control plane."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    app_name: str = Field(default="HitlDesk")
    environment: str = Field(default="development")
    log_level: str = Field(default="INFO")

    # PostgreSQL (SQLAlchemy 2.0 async)
    database_url: str = Field(
        default="postgresql+asyncpg://hitldesk:hitldesk_dev_password@localhost:5432/hitldesk"
    )
    db_pool_size: int = Field(default=10, ge=1, le=100)
    db_max_overflow: int = Field(default=20, ge=0, le=100)
    db_echo: bool = Field(default=False)

    # Webhook signing & delivery guarantees
    webhook_signing_secret: str = Field(
        default="change-me-in-production-use-openssl-rand-hex-32",
        min_length=16,
    )
    webhook_signature_tolerance_seconds: int = Field(default=300, ge=30, le=3600)
    webhook_max_attempts: int = Field(default=6, ge=1, le=20)
    webhook_base_backoff_seconds: float = Field(default=2.0, gt=0.0, le=60.0)
    webhook_max_backoff_seconds: float = Field(default=300.0, gt=0.0, le=3600.0)
    webhook_timeout_seconds: float = Field(default=10.0, gt=0.5, le=120.0)

    # Approval engine defaults
    default_sla_seconds: int = Field(default=3600, ge=60)
    enforce_separation_of_duties: bool = Field(default=True)
    auto_expire_enabled: bool = Field(default=True)

    # CORS origins (comma-separated string or list)
    cors_origins: str = Field(default="http://localhost:5173,http://localhost:3000")

    @field_validator("environment")
    @classmethod
    def normalize_environment(cls, value: str) -> str:
        return value.strip().lower()

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def is_production(self) -> bool:
        return self.environment in {"prod", "production"}


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached singleton Settings instance."""
    return Settings()
