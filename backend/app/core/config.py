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
    # "demo" is the public demo deployment (docs/operations/demo-deployment.md): guest access
    # only, every organization is a demo workspace, nothing is real customer data.
    app_env: Literal["local", "test", "staging", "production", "demo"] = "local"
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
    # "workos" in staging and production. "dev" is a password-less login for local
    # development and tests only. "guest" is the public demo's only sign-in: one click gives
    # a temporary account with its own demo workspace. Each is refused outside its
    # environments (see validator below).
    auth_provider: Literal["workos", "dev", "guest"] = "dev"
    workos_client_id: str | None = None
    workos_api_key: SecretStr | None = None
    workos_redirect_uri: str = "http://localhost:5173/api/v1/auth/callback"
    session_secret: SecretStr = SecretStr(DEV_SESSION_SECRET)
    session_cookie_name: str = "cairn_session"
    session_ttl_hours: int = 24 * 7
    cookie_secure: bool = False
    invitation_ttl_days: int = 7
    # Public demo (AUTH_PROVIDER=guest): a guest account, its session and its demo workspace
    # last this many hours; an hourly job then deletes them.
    demo_guest_ttl_hours: int = Field(default=4, ge=1, le=72)
    # New guest accounts allowed per hour from one IP address, and in total. The total does
    # not depend on the client address, so it still holds if that address is forged.
    demo_guest_limit_per_ip_per_hour: int = Field(default=10, ge=1)
    demo_guest_limit_per_hour: int = Field(default=300, ge=1)
    # Requests per minute for one signed-in session across the API (0 disables).
    api_rate_limit_per_minute: int = Field(default=600, ge=0)
    # Largest request body the API accepts. File imports have their own, smaller limits.
    max_request_bytes: int = Field(default=6 * 1024 * 1024, ge=1024)

    # --- Integrations (Phase 5) ---
    # Master key for the credential vault: 32 random bytes, base64-encoded. It wraps each
    # organization's data key; provider credentials are never stored unencrypted. Generate one with
    #   python -c "import base64,os; print(base64.b64encode(os.urandom(32)).decode())"
    # In production this comes from the secret manager (a KMS-backed key is planned for Phase 13).
    credentials_master_key: SecretStr | None = None
    openai_base_url: str = "https://api.openai.com/v1"
    anthropic_base_url: str = "https://api.anthropic.com"
    github_api_url: str = "https://api.github.com"
    # Cairn's own AWS identity, used only to assume each customer's read-only role for the
    # AWS Bedrock connector. Without it, that connector cannot be used on this installation.
    aws_access_key_id: str | None = None
    aws_secret_access_key: SecretStr | None = None
    aws_session_token: SecretStr | None = None
    # Shown to customers for their role's trust policy, e.g. arn:aws:iam::123456789012:root
    aws_principal_arn: str | None = None
    sync_interval_minutes: int = 60
    # Demo requests from the marketing site (name, email, IP) are deleted after this many days.
    demo_request_retention_days: int = Field(default=365, ge=1)
    initial_backfill_days: int = 90
    # Days re-fetched before the last synced day, because providers revise recent figures.
    sync_overlap_days: int = 3

    # --- Email alerts (Phase 7) ---
    # Any SMTP service works (Postmark, SES, ...). With no host, alerts stay in-app only and
    # each alert records that email is not configured. Local development uses Mailpit.
    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_user: str | None = None
    smtp_password: SecretStr | None = None
    smtp_starttls: bool = True
    smtp_from: str = "Cairn alerts <alerts@localhost>"

    # Seconds each readiness dependency check may take before it counts as failed.
    readiness_timeout_s: float = 2.0

    # --- Database pool (Phase 13) ---
    # Per process: total connections = WEB_CONCURRENCY x (pool size + overflow), plus the
    # worker's. Keep that under the database's max_connections.
    db_pool_size: int = Field(default=10, ge=1)
    db_max_overflow: int = Field(default=10, ge=0)
    # Seconds a request waits for a free connection before failing with 503.
    db_pool_timeout_s: float = Field(default=10.0, gt=0)
    # Connections older than this are replaced (managed databases and proxies drop idle ones).
    db_pool_recycle_s: int = Field(default=1800, ge=60)
    # Longest a single SQL statement may run, in milliseconds (0 = no limit).
    db_statement_timeout_ms: int = Field(default=30_000, ge=0)

    # --- Background jobs (Phase 13) ---
    # Hard limit for one task; the soft limit (60 s earlier) lets the task record its failure.
    # Must stay below the sync lock's 30 minutes so a stuck sync never holds the lock forever.
    task_time_limit_s: int = Field(default=25 * 60, ge=120, le=29 * 60)
    # /healthz/jobs fails when the last worker heartbeat (queued by beat every 5 minutes) is
    # older than this.
    job_heartbeat_max_age_s: int = Field(default=15 * 60, ge=60)

    # --- Security contact (Phase 13) ---
    # Where vulnerability reports go, published at /.well-known/security.txt (RFC 9116).
    # A mailto: or https: URI chosen by the operator. Unset: security.txt returns 404.
    security_contact: str | None = None
    # Optional link to the published security policy, shown in security.txt.
    security_policy_url: str | None = None

    @field_validator("credentials_master_key", mode="before")
    @classmethod
    def _blank_key_is_unset(cls, value: object) -> object:
        """`CREDENTIALS_MASTER_KEY=` (as in .env.example) means "not configured", not a
        malformed key: the app starts, and connecting a provider says the vault is off."""
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @field_validator("security_contact", "security_policy_url", mode="before")
    @classmethod
    def _blank_is_unset(cls, value: object) -> object:
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @field_validator("database_url", "migration_database_url", mode="before")
    @classmethod
    def _async_driver(cls, value: object) -> object:
        """Managed databases (Render, Heroku-style) hand out postgres:// or postgresql://
        URLs; the app always talks to Postgres through asyncpg."""
        if isinstance(value, str):
            for prefix in ("postgres://", "postgresql://"):
                if value.startswith(prefix):
                    return "postgresql+asyncpg://" + value[len(prefix) :]
        return value

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _split_origins(cls, value: object) -> object:
        if isinstance(value, str):
            return [origin.strip() for origin in value.split(",") if origin.strip()]
        return value

    @model_validator(mode="after")
    def _guard_shared_environments(self) -> "Settings":
        if self.app_env in ("staging", "production") and self.auth_provider != "workos":
            raise ValueError(
                f"AUTH_PROVIDER={self.auth_provider} is not allowed in {self.app_env}: use workos"
            )
        if self.app_env == "demo" and self.auth_provider != "guest":
            raise ValueError("APP_ENV=demo signs visitors in as guests only: AUTH_PROVIDER=guest")
        if self.auth_provider == "guest" and self.app_env not in ("demo", "local", "test"):
            raise ValueError("AUTH_PROVIDER=guest is only allowed in the public demo")
        if self.app_env in ("staging", "production", "demo"):
            if self.session_secret.get_secret_value() == DEV_SESSION_SECRET:
                raise ValueError("SESSION_SECRET must be set in staging and production")
            if len(self.session_secret.get_secret_value()) < 32:
                raise ValueError("SESSION_SECRET must be at least 32 characters")
            if not self.cookie_secure:
                raise ValueError("COOKIE_SECURE must be true in staging and production")
            # The demo stores no provider credentials: its organizations cannot connect one.
            if self.credentials_master_key is None and self.app_env != "demo":
                raise ValueError("CREDENTIALS_MASTER_KEY must be set in staging and production")
            # Cookies are Secure and credentialed CORS is on: every browser-facing URL must be
            # HTTPS, and a wildcard origin would let any site make signed-in requests.
            for name, url in (
                ("FRONTEND_URL", self.frontend_url),
                *(
                    (("WORKOS_REDIRECT_URI", self.workos_redirect_uri),)
                    if self.auth_provider == "workos"
                    else ()
                ),
                *(("CORS_ORIGINS", origin) for origin in self.cors_origins),
            ):
                if not url.startswith("https://"):
                    raise ValueError(f"{name} must use https:// in staging and production")
        if "*" in self.cors_origins:
            raise ValueError("CORS_ORIGINS cannot be '*': list each allowed origin")
        if self.security_contact is not None and not self.security_contact.startswith(
            ("mailto:", "https://")
        ):
            raise ValueError("SECURITY_CONTACT must be a mailto: or https:// URI")
        if self.credentials_master_key is not None:
            import base64
            import binascii

            try:
                raw = base64.b64decode(
                    self.credentials_master_key.get_secret_value(), validate=True
                )
            except (binascii.Error, ValueError) as exc:
                raise ValueError("CREDENTIALS_MASTER_KEY must be base64") from exc
            if len(raw) != 32:
                raise ValueError("CREDENTIALS_MASTER_KEY must decode to 32 bytes")
        if self.auth_provider == "workos" and not (self.workos_client_id and self.workos_api_key):
            raise ValueError(
                "WORKOS_CLIENT_ID and WORKOS_API_KEY are required for AUTH_PROVIDER=workos"
            )
        return self

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"

    @property
    def is_public(self) -> bool:
        """Open to the internet without an invitation: hide API docs and failure details."""
        return self.app_env in ("production", "demo")

    @property
    def allowed_origins(self) -> set[str]:
        return {*self.cors_origins, self.frontend_url.rstrip("/")}

    @property
    def effective_migration_url(self) -> str:
        return self.migration_database_url or self.database_url


@lru_cache
def get_settings() -> Settings:
    return Settings()
