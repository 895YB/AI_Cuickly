"""Phase 13 production readiness: error handling, shutdown, pool settings, job health,
security.txt and the production configuration guard."""

from datetime import UTC, datetime, timedelta
from typing import Any

import fakeredis
import httpx
import pytest
from fastapi import APIRouter
from sqlalchemy.exc import IntegrityError, OperationalError

from app.api import health
from app.core import db as core_db
from app.core.config import Settings, get_settings

# ---------- centralized error handling ----------


def _router_raising(exc: Exception) -> APIRouter:
    router = APIRouter()

    @router.get("/api/v1/_boom")
    async def boom() -> None:
        raise exc

    return router


async def test_unexpected_errors_are_problem_json_with_a_trace_id(app: Any) -> None:
    app.include_router(_router_raising(RuntimeError("password=hunter2 in a message")))
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.get("/api/v1/_boom", headers={"X-Request-ID": "trace-12345"})
    assert response.status_code == 500
    assert response.headers["content-type"] == "application/problem+json"
    body = response.json()
    assert body["trace_id"] == "trace-12345"
    assert response.headers["X-Request-ID"] == "trace-12345"
    assert "hunter2" not in response.text  # the message stays in the log
    assert response.headers["Cache-Control"] == "no-store"


async def test_unique_constraint_races_are_409_not_500(app: Any, client: httpx.AsyncClient) -> None:
    app.include_router(_router_raising(IntegrityError("INSERT ...", {}, Exception("dup"))))
    response = await client.get("/api/v1/_boom")
    assert response.status_code == 409
    assert response.json()["title"] == "Conflict"
    assert "INSERT" not in response.text


async def test_database_outage_is_503_with_retry_after(app: Any, client: httpx.AsyncClient) -> None:
    app.include_router(_router_raising(OperationalError("SELECT 1", {}, Exception("down"))))
    response = await client.get("/api/v1/_boom")
    assert response.status_code == 503
    assert response.headers["Retry-After"] == "5"


# ---------- database pool ----------


def test_engine_options_come_from_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DB_POOL_SIZE", "4")
    monkeypatch.setenv("DB_MAX_OVERFLOW", "2")
    monkeypatch.setenv("DB_STATEMENT_TIMEOUT_MS", "5000")
    get_settings.cache_clear()
    try:
        options = core_db.engine_options()
    finally:
        get_settings.cache_clear()
    assert options["pool_size"] == 4
    assert options["max_overflow"] == 2
    assert options["pool_pre_ping"] is True
    assert options["connect_args"]["server_settings"]["statement_timeout"] == "5000"


def test_statement_timeout_zero_means_no_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DB_STATEMENT_TIMEOUT_MS", "0")
    get_settings.cache_clear()
    try:
        options = core_db.engine_options()
    finally:
        get_settings.cache_clear()
    assert "statement_timeout" not in options["connect_args"]["server_settings"]


async def test_shutdown_disposes_the_engine_only_when_created() -> None:
    core_db.get_engine.cache_clear()
    await core_db.dispose_engine()  # nothing created: a no-op
    core_db.get_engine()
    assert core_db.get_engine.cache_info().currsize == 1
    await core_db.dispose_engine()
    assert core_db.get_engine.cache_info().currsize == 0


async def test_lifespan_runs_startup_and_shutdown(app: Any) -> None:
    async with app.router.lifespan_context(app):
        pass  # must not raise with nothing connected


# ---------- background job health ----------


@pytest.fixture
def heartbeat_redis(monkeypatch: pytest.MonkeyPatch) -> fakeredis.FakeAsyncRedis:
    redis = fakeredis.FakeAsyncRedis(decode_responses=True)
    monkeypatch.setattr(health, "get_redis", lambda: redis)
    return redis


async def test_jobs_health_ok_after_a_recent_heartbeat(
    client: httpx.AsyncClient, heartbeat_redis: fakeredis.FakeAsyncRedis
) -> None:
    await heartbeat_redis.set(health.HEARTBEAT_KEY, datetime.now(UTC).isoformat())
    response = await client.get("/healthz/jobs")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


@pytest.mark.parametrize("age", [None, timedelta(hours=1)])
async def test_jobs_health_503_when_the_worker_or_beat_stopped(
    client: httpx.AsyncClient, heartbeat_redis: fakeredis.FakeAsyncRedis, age: timedelta | None
) -> None:
    if age is not None:
        await heartbeat_redis.set(health.HEARTBEAT_KEY, (datetime.now(UTC) - age).isoformat())
    response = await client.get("/healthz/jobs")
    assert response.status_code == 503
    assert response.json()["status"] == "stale"


async def test_jobs_health_503_when_redis_is_down(
    client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def down() -> None:
        raise ConnectionError("redis://:secret@redis")

    monkeypatch.setattr(health, "last_heartbeat", down)
    response = await client.get("/healthz/jobs")
    assert response.status_code == 503
    assert "secret" not in response.text


# ---------- readiness detail in production ----------


async def test_readyz_hides_failure_detail_in_production(
    app: Any, client: httpx.AsyncClient
) -> None:
    async def down() -> None:
        raise ConnectionRefusedError

    production = Settings.model_construct(
        **{**get_settings().model_dump(), "app_env": "production"}
    )
    app.dependency_overrides[health.get_readiness_checks] = lambda: {"database": down}
    app.dependency_overrides[get_settings] = lambda: production
    response = await client.get("/readyz")
    assert response.status_code == 503
    assert response.json()["checks"]["database"]["detail"] is None


# ---------- security.txt ----------


async def test_security_txt_is_404_until_a_contact_is_configured(client: httpx.AsyncClient) -> None:
    response = await client.get("/.well-known/security.txt")
    assert response.status_code == 404


async def test_security_txt_publishes_the_configured_contact(
    app: Any, client: httpx.AsyncClient
) -> None:
    configured = Settings(
        _env_file=None,
        security_contact="mailto:security@example.test",
        security_policy_url="https://example.test/security",
    )
    app.dependency_overrides[get_settings] = lambda: configured
    response = await client.get("/.well-known/security.txt")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/plain")
    lines = response.text.splitlines()
    assert "Contact: mailto:security@example.test" in lines
    assert "Policy: https://example.test/security" in lines
    expires = next(line for line in lines if line.startswith("Expires: "))
    assert datetime.fromisoformat(expires.removeprefix("Expires: ")) > datetime.now(UTC)


def test_security_contact_must_be_a_uri() -> None:
    with pytest.raises(ValueError, match="SECURITY_CONTACT"):
        Settings(_env_file=None, security_contact="security at example")


# ---------- production configuration guard ----------

PRODUCTION = {
    "APP_ENV": "production",
    "AUTH_PROVIDER": "workos",
    "WORKOS_CLIENT_ID": "client_x",
    "WORKOS_API_KEY": "sk_x",
    "SESSION_SECRET": "p" * 48,
    "COOKIE_SECURE": "true",
    "FRONTEND_URL": "https://cairn.example.test",
    "CORS_ORIGINS": "https://cairn.example.test",
    "WORKOS_REDIRECT_URI": "https://cairn.example.test/api/v1/auth/callback",
}


def _env(monkeypatch: pytest.MonkeyPatch, overrides: dict[str, str]) -> None:
    for key, value in {**PRODUCTION, **overrides}.items():
        monkeypatch.setenv(key, value)


def test_a_complete_https_production_config_loads(monkeypatch: pytest.MonkeyPatch) -> None:
    _env(monkeypatch, {})
    assert Settings(_env_file=None).is_production


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("FRONTEND_URL", "http://cairn.example.test"),
        ("CORS_ORIGINS", "https://cairn.example.test,http://localhost:5173"),
        ("WORKOS_REDIRECT_URI", "http://cairn.example.test/api/v1/auth/callback"),
    ],
)
def test_production_requires_https_urls(
    monkeypatch: pytest.MonkeyPatch, key: str, value: str
) -> None:
    _env(monkeypatch, {key: value})
    with pytest.raises(ValueError, match=f"{key} must use https://"):
        Settings(_env_file=None)


def test_wildcard_cors_is_refused_everywhere(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CORS_ORIGINS", "*")
    with pytest.raises(ValueError, match="cannot be"):
        Settings(_env_file=None)
