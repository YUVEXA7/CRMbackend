from functools import lru_cache
from typing import Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Environment-driven application configuration.

    Validates required production settings on startup and prevents unsafe defaults
    such as wildcard CORS or missing JWT verification config in production.
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",
    )

    APP_NAME: str = "YUVEXA Employee API"
    APP_ENV: Literal["development", "test", "staging", "production"] = "development"
    APP_VERSION: str = "0.1.0"
    DEBUG: bool = False
    PORT: int = 8000
    API_V1_PREFIX: str = "/api/v1"
    LOG_LEVEL: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
    LOG_FORMAT: Literal["uvicorn", "json"] = "uvicorn"

    DATABASE_URL: str = "postgresql+asyncpg://postgres:postgres@localhost:5432/yuvexa_dev"
    TEST_DATABASE_URL: str | None = None
    DATABASE_POOL_SIZE: int = Field(default=5, ge=1, le=50)
    DATABASE_MAX_OVERFLOW: int = Field(default=10, ge=0, le=50)
    DATABASE_POOL_TIMEOUT: int = Field(default=30, ge=1, le=120)

    SUPABASE_URL: str = "https://example.supabase.co"
    SUPABASE_JWT_SECRET: str | None = None
    SUPABASE_JWT_AUDIENCE: str = "authenticated"
    SUPABASE_JWKS_URL: str | None = None
    SUPABASE_ANON_KEY: str | None = None
    SUPABASE_SERVICE_ROLE_KEY: str | None = None
    SUPABASE_STORAGE_BUCKET: str = "yuvexa-private-docs"
    ALLOWED_EMAIL_DOMAIN: str = "yuvexa.co.in"

    # Transactional Email (Resend)
    RESEND_API_KEY: str | None = None
    RESEND_FROM_EMAIL: str = "YUVEXA Workspace <no-reply@yuvexa.co.in>"
    RESEND_API_BASE_URL: str = "https://api.resend.com"
    BRAND_LOGO_URL: str = "https://api.yuvexa.co.in/static/yuvexa-logo.png"

    # Google Workspace Integration (SSO + Directory Sync + Calendar + Drive)
    GOOGLE_OAUTH_CLIENT_ID: str = (
        "451918655571-jcn2n893jutp20mlev0e4epbikt82jks.apps.googleusercontent.com"
    )
    GOOGLE_WORKSPACE_DOMAIN: str = "yuvexa.co.in"
    GOOGLE_WORKSPACE_CLIENT_EMAIL: str | None = None
    GOOGLE_WORKSPACE_PRIVATE_KEY: str | None = None
    GOOGLE_WORKSPACE_ADMIN_EMAIL: str | None = None
    GOOGLE_WORKSPACE_CALENDAR_ID: str = "primary"
    GOOGLE_WORKSPACE_DRIVE_FOLDER_ID: str | None = None

    CORS_ALLOWED_ORIGINS: list[str] = Field(
        default_factory=lambda: ["http://localhost:3000", "http://localhost:8080"]
    )

    @field_validator("API_V1_PREFIX")
    @classmethod
    def validate_api_prefix(cls, value: str) -> str:
        if not value.startswith("/"):
            raise ValueError("API_V1_PREFIX must start with '/'")
        return value.rstrip("/")

    @field_validator("DATABASE_URL")
    @classmethod
    def validate_database_url(cls, value: str) -> str:
        normalized = value.strip()
        if normalized.startswith("postgres://"):
            normalized = "postgresql+asyncpg://" + normalized[len("postgres://") :]
        elif normalized.startswith("postgresql://"):
            normalized = "postgresql+asyncpg://" + normalized[len("postgresql://") :]
        if not normalized.startswith("postgresql+asyncpg://"):
            raise ValueError("DATABASE_URL must use the postgresql+asyncpg:// driver")
        return normalized

    @model_validator(mode="after")
    def validate_production_requirements(self) -> "Settings":
        if self.APP_ENV == "production":
            if self.DEBUG:
                raise ValueError("DEBUG must be False in production")
            if "*" in self.CORS_ALLOWED_ORIGINS:
                raise ValueError("Wildcard CORS origins are forbidden in production")
            if "localhost" in self.DATABASE_URL or "127.0.0.1" in self.DATABASE_URL:
                raise ValueError("Production DATABASE_URL cannot point to localhost")
            if "example.supabase.co" in self.SUPABASE_URL or not self.SUPABASE_URL.startswith(
                "https://"
            ):
                raise ValueError("Production requires a valid https:// SUPABASE_URL")
            if not self.effective_jwks_url.startswith("https://") and not self.SUPABASE_JWT_SECRET:
                raise ValueError("Production requires SUPABASE_JWT_SECRET or valid HTTPS JWKS URL")
        return self

    @property
    def effective_jwks_url(self) -> str:
        if self.SUPABASE_JWKS_URL:
            return self.SUPABASE_JWKS_URL
        return f"{self.SUPABASE_URL.rstrip('/')}/auth/v1/.well-known/jwks.json"

    @property
    def expected_jwt_issuer(self) -> str:
        return f"{self.SUPABASE_URL.rstrip('/')}/auth/v1"

    @property
    def effective_supabase_api_key(self) -> str:
        return (self.SUPABASE_ANON_KEY or self.SUPABASE_SERVICE_ROLE_KEY or "").strip()


@lru_cache
def get_settings() -> Settings:
    return Settings()
