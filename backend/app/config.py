from __future__ import annotations

import secrets
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    app_name: str = "PulseChat API"
    app_version: str = "1.0.0"
    environment: Literal["development", "staging", "production", "test"] = "development"
    log_level: str = "INFO"
    api_v1_prefix: str = "/api/v1"
    cors_origins: str = "http://localhost:5173,http://localhost:3000,http://localhost"
    trust_proxy_headers: bool = False
    public_base_url: str = "http://localhost:8000"

    # Security & JWT
    jwt_secret_key: str = ""
    jwt_refresh_secret_key: str = ""
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 30
    refresh_token_expire_days: int = 7

    # Database
    database_url: str = "sqlite:///./pulsechat.db"
    db_pool_size: int = 10
    db_max_overflow: int = 20
    db_pool_recycle: int = 1800

    # Redis (Pub/Sub fan-out, presence, rate limiting)
    redis_url: str = "redis://localhost:6379/0"
    redis_enabled: bool = True
    presence_ttl_seconds: int = 90

    # Uploads
    upload_dir: str = "uploads"
    max_upload_size_mb: int = 10

    # Rate limiting
    rate_limit_enabled: bool = True
    rate_limit_api_per_minute: int = 180
    rate_limit_auth_per_minute: int = 30
    rate_limit_upload_per_minute: int = 30

    @field_validator("database_url")
    @classmethod
    def normalize_database_url(cls, v: str) -> str:
        url = v.strip()
        if url.startswith("postgres://"):
            return url.replace("postgres://", "postgresql+psycopg://", 1)
        if url.startswith("postgresql://") and "+psycopg" not in url:
            return url.replace("postgresql://", "postgresql+psycopg://", 1)
        return url

    @field_validator("public_base_url")
    @classmethod
    def strip_slash(cls, v: str) -> str:
        return v.strip().rstrip("/")

    @model_validator(mode="after")
    def validate_secrets(self) -> "Settings":
        if self.environment in ("production", "staging"):
            if not self.jwt_secret_key or len(self.jwt_secret_key) < 32 or "CHANGE_ME" in self.jwt_secret_key:
                raise ValueError("JWT_SECRET_KEY must be a strong 32+ char secret in production.")
            if (
                not self.jwt_refresh_secret_key
                or len(self.jwt_refresh_secret_key) < 32
                or "CHANGE_ME" in self.jwt_refresh_secret_key
            ):
                raise ValueError("JWT_REFRESH_SECRET_KEY must be a strong 32+ char secret in production.")
            if self.jwt_secret_key == self.jwt_refresh_secret_key:
                raise ValueError("JWT_SECRET_KEY and JWT_REFRESH_SECRET_KEY must be distinct.")
        else:
            if not self.jwt_secret_key:
                self.jwt_secret_key = secrets.token_urlsafe(48)
            if not self.jwt_refresh_secret_key:
                self.jwt_refresh_secret_key = secrets.token_urlsafe(48)
        return self

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip().rstrip("/") for o in self.cors_origins.split(",") if o.strip()]

    @property
    def is_sqlite(self) -> bool:
        return self.database_url.startswith("sqlite")

    @property
    def upload_path(self) -> Path:
        p = Path(self.upload_dir)
        p.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_size_mb * 1024 * 1024


@lru_cache
def get_settings() -> Settings:
    return Settings()
