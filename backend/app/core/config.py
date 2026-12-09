"""Application settings, loaded from environment variables (and a local .env in development).

Secrets are never hard-coded: every credential comes from the environment or, in production,
from the platform's secret manager injected as environment variables.
"""

from functools import lru_cache
from typing import Annotated, Literal

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

DEV_SESSION_SECRET = "dev-only-session-secret-change-me"  # noqa: S105 - rejected outside local/test


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "cairn-api"
    app_version: str = "0.1.0"
    app_env: Literal["local", "test", "staging", "production"] = "local"
    log_level: str = "INFO"
    log_json: bool = False

    # The API connects as a least-privilege role that is subject to row-level security.
    database_url: str = Field(
        default="postgresql+asyncpg://cairn_api:change-me-local-only@localhost:5432/cairn",
    )
    # Migrations run as the schema owner. Falls back to database_url when unset.
    migration_database_url: str | None = None
    redis_url: str = "redis://localhost:6379/0"
    # Comma-separated in the environment ("http://a,http://b"); NoDecode stops JSON parsing.
    cors_origins: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["http://localhost:5173"]
    )
    # Where the browser app lives; used for post-login redirects and invitation links.
    frontend_url: str = "http://localhost:5173"

    # --- Authentication ---
    # "workos" in every shared environment. "dev" is a password-less login for local
    # development and tests only; it is refused anywhere else (see validator below).
    auth_provider: Literal["workos", "dev"] = "dev"
    workos_client_id: str | None = None
    workos_api_key: SecretStr | None = None
    workos_redirect_uri: str = "http://localhost:5173/api/v1/auth/callback"
    session_secret: SecretStr = SecretStr(DEV_SESSION_SECRET)
    session_cookie_name: str = "cairn_session"
    session_ttl_hours: int = 24 * 7
    cookie_secure: bool = False
    invitation_ttl_days: int = 7

    # Seconds each readiness dependency check may take before it counts as failed.
    readiness_timeout_s: float = 2.0

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _split_origins(cls, value: object) -> object:
        if isinstance(value, str):
            return [origin.strip() for origin in value.split(",") if origin.strip()]
        return value

    @model_validator(mode="after")
    def _guard_shared_environments(self) -> "Settings":
        if self.app_env in ("staging", "production"):
            if self.auth_provider != "workos":
                raise ValueError("AUTH_PROVIDER=dev is only allowed in local and test")
            if self.session_secret.get_secret_value() == DEV_SESSION_SECRET:
                raise ValueError("SESSION_SECRET must be set in staging and production")
            if len(self.session_secret.get_secret_value()) < 32:
                raise ValueError("SESSION_SECRET must be at least 32 characters")
            if not self.cookie_secure:
                raise ValueError("COOKIE_SECURE must be true in staging and production")
        if self.auth_provider == "workos" and not (self.workos_client_id and self.workos_api_key):
            raise ValueError(
                "WORKOS_CLIENT_ID and WORKOS_API_KEY are required for AUTH_PROVIDER=workos"
            )
        return self

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"

    @property
    def allowed_origins(self) -> set[str]:
        return {*self.cors_origins, self.frontend_url.rstrip("/")}

    @property
    def effective_migration_url(self) -> str:
        return self.migration_database_url or self.database_url


@lru_cache
def get_settings() -> Settings:
    return Settings()
