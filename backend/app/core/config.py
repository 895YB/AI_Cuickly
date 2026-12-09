"""Application settings, loaded from environment variables (and a local .env in development).

Secrets are never hard-coded: every credential comes from the environment or, in production,
from the platform's secret manager injected as environment variables.
"""

from functools import lru_cache
from typing import Annotated, Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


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

    database_url: str = Field(
        default="postgresql+asyncpg://cairn:change-me-local-only@localhost:5432/cairn",
    )
    redis_url: str = "redis://localhost:6379/0"
    # Comma-separated in the environment ("http://a,http://b"); NoDecode stops JSON parsing.
    cors_origins: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["http://localhost:5173"]
    )

    # Seconds each readiness dependency check may take before it counts as failed.
    readiness_timeout_s: float = 2.0

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _split_origins(cls, value: object) -> object:
        if isinstance(value, str):
            return [origin.strip() for origin in value.split(",") if origin.strip()]
        return value

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"


@lru_cache
def get_settings() -> Settings:
    return Settings()
