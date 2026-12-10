"""Public demo guest access (AUTH_PROVIDER=guest, APP_ENV=demo): one click gives a temporary
account with its own demo workspace; guests cannot create real organizations or see each
other's workspaces; the hourly purge deletes expired guests and nothing else."""

import os
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from pydantic import SecretStr, ValidationError

from app.core.config import Settings, get_settings
from app.integrations import tasks
from app.worker.celery_app import celery_app
from tests.conftest import ORIGIN, LoginFn, create_org, owner_conn, requires_db

KEY = os.environ["CREDENTIALS_MASTER_KEY"]  # the suite's throwaway key (conftest.py)
DEMO = {
    "app_env": "demo",
    "auth_provider": "guest",
    "session_secret": SecretStr("s" * 40),
    "cookie_secure": True,
    "frontend_url": "https://demo.cairn.example.test",
    "cors_origins": ["https://demo.cairn.example.test"],
}


# ---------- configuration ----------


def test_the_demo_environment_accepts_guest_access_without_a_vault_key() -> None:
    settings = Settings(_env_file=None, credentials_master_key=None, **DEMO)  # type: ignore[arg-type]
    assert settings.is_public and not settings.is_production


@pytest.mark.parametrize("provider", ["dev", "workos"])
def test_the_demo_environment_allows_only_guests(provider: str) -> None:
    with pytest.raises(ValidationError, match="AUTH_PROVIDER=guest"):
        Settings(
            _env_file=None,
            **{**DEMO, "auth_provider": provider, "workos_client_id": "c", "workos_api_key": "k"},  # type: ignore[arg-type]
        )


@pytest.mark.parametrize("env", ["staging", "production"])
def test_guest_access_is_refused_in_staging_and_production(env: str) -> None:
    with pytest.raises(ValidationError, match="AUTH_PROVIDER=guest is not allowed"):
        Settings(_env_file=None, credentials_master_key=KEY, **{**DEMO, "app_env": env})  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("cookie_secure", False, "COOKIE_SECURE"),
        ("frontend_url", "http://demo.cairn.example.test", "FRONTEND_URL"),
        ("session_secret", SecretStr("short"), "SESSION_SECRET"),
    ],
)
def test_the_demo_has_the_same_transport_rules_as_production(
    field: str, value: object, message: str
) -> None:
    with pytest.raises(ValidationError, match=message):
        Settings(_env_file=None, **{**DEMO, field: value})  # type: ignore[arg-type]


def test_managed_database_urls_use_the_async_driver() -> None:
    settings = Settings(
        _env_file=None,
        database_url="postgres://u:p@db:5432/cairn",
        migration_database_url="postgresql://o:p@db:5432/cairn",
    )
    assert settings.database_url == "postgresql+asyncpg://u:p@db:5432/cairn"
    assert settings.effective_migration_url == "postgresql+asyncpg://o:p@db:5432/cairn"


async def test_the_demo_hides_api_docs_and_readiness_detail(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app import main
    from app.api import health

    demo = Settings(_env_file=None, **DEMO)  # type: ignore[arg-type]
    monkeypatch.setattr(main, "get_settings", lambda: demo)
    demo_app = main.create_app()

    async def down() -> None:
        raise ConnectionRefusedError

    demo_app.dependency_overrides[health.get_readiness_checks] = lambda: {"database": down}
    demo_app.dependency_overrides[get_settings] = lambda: demo
    transport = httpx.ASGITransport(app=demo_app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        assert (await c.get("/api/docs")).status_code == 404
        ready = await c.get("/readyz")
        assert ready.status_code == 503
        assert ready.json()["checks"]["database"]["detail"] is None


def test_the_guest_purge_runs_every_hour() -> None:
    entry = celery_app.conf.beat_schedule["purge-guests"]
    assert entry["task"] == "cairn.purge_guests"
    assert entry["schedule"].minute == {15}
    assert len(entry["schedule"].hour) == 24


# ---------- guest sign-in ----------


async def test_guest_sign_in_is_off_unless_configured(client: httpx.AsyncClient) -> None:
    assert (await client.post("/api/v1/auth/guest")).status_code == 404
    config = (await client.get("/api/v1/auth/config")).json()
    assert config == {"provider": "dev", "guest_ttl_hours": None}


@pytest.fixture
async def guest_mode(db: None, monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[None]:
    monkeypatch.setenv("AUTH_PROVIDER", "guest")
    monkeypatch.setenv("DEMO_GUEST_LIMIT_PER_IP_PER_HOUR", "3")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture
async def new_guest(app: Any, guest_mode: None) -> AsyncIterator[Any]:
    clients: list[httpx.AsyncClient] = []

    async def _guest() -> tuple[httpx.AsyncClient, dict[str, Any]]:
        c = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test", headers=ORIGIN
        )
        clients.append(c)
        response = await c.post("/api/v1/auth/guest")
        assert response.status_code == 201, response.text
        body: dict[str, Any] = response.json()
        c.headers["X-Org-Id"] = body["org_id"]
        return c, body

    yield _guest
    for c in clients:
        await c.aclose()


@pytest.mark.integration
@requires_db
async def test_a_guest_gets_a_private_temporary_demo_workspace(new_guest: Any) -> None:
    guest, body = await new_guest()
    assert body["expires_in_hours"] == 4
    me = (await guest.get("/api/v1/me")).json()
    assert me["email"].endswith("@guest.invalid")
    assert [(m["org_id"], m["role"], m["is_demo"]) for m in me["memberships"]] == [
        (body["org_id"], "owner", True)
    ]
    # Sample data, labelled, in USD.
    today = datetime.now(UTC).date()
    window = {"start": str(today - timedelta(days=29)), "end": str(today)}
    overview = await guest.get("/api/v1/overview", params=window)
    assert overview.status_code == 200, overview.text
    assert overview.json()["evidence"] == "demo"
    assert overview.json()["currency"] == "USD"
    assert overview.json()["daily"]

    conn = await owner_conn()
    try:
        row = await conn.fetchrow(
            "SELECT u.is_guest, s.expires_at - s.created_at AS ttl FROM users u "
            "JOIN sessions s ON s.user_id = u.id WHERE u.id = $1",
            uuid.UUID(me["id"]),
        )
    finally:
        await conn.close()
    assert row["is_guest"] is True
    assert abs(row["ttl"] - timedelta(hours=4)) < timedelta(minutes=1)
    cookie = guest.cookies.jar
    assert any(c.name == "cairn_session" for c in cookie)


@pytest.mark.integration
@requires_db
async def test_guests_cannot_see_each_other_or_create_real_organizations(
    new_guest: Any,
) -> None:
    first, first_body = await new_guest()
    second, _ = await new_guest()
    stolen = await second.get("/api/v1/orgs/current", headers={"X-Org-Id": first_body["org_id"]})
    assert stolen.status_code in (403, 404)
    real = await first.post("/api/v1/orgs", json={"name": "Acme"}, headers={"X-Org-Id": ""})
    assert real.status_code == 403
    assert "cannot create organizations" in real.json()["detail"]
    # Providers stay disconnected: the demo workspace refuses real credentials.
    connect = await first.post(
        "/api/v1/integrations",
        json={"provider": "openai", "name": "Real", "api_key": "sk-admin-0123456789"},
    )
    assert connect.status_code == 400
    assert "demo workspace cannot connect" in connect.json()["detail"]
    # A guest may open a fresh demo workspace after deleting theirs.
    deleted = await first.request(
        "DELETE", "/api/v1/orgs/current", json={"confirm_name": "Demo workspace"}
    )
    assert deleted.status_code == 204, deleted.text
    again = await first.post("/api/v1/orgs/demo", headers={"X-Org-Id": ""})
    assert again.status_code == 201


@pytest.mark.integration
@requires_db
async def test_guest_sign_in_is_rate_limited_per_address_and_in_total(
    app: Any, guest_mode: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test", headers=ORIGIN) as c:
        codes = [(await c.post("/api/v1/auth/guest")).status_code for _ in range(4)]
    assert codes == [201, 201, 201, 429]

    monkeypatch.setenv("DEMO_GUEST_LIMIT_PER_IP_PER_HOUR", "100")
    monkeypatch.setenv("DEMO_GUEST_LIMIT_PER_HOUR", "4")
    get_settings.cache_clear()
    async with httpx.AsyncClient(transport=transport, base_url="http://test", headers=ORIGIN) as c:
        # The total counts the three guests above; one more fits, then it is full.
        assert (await c.post("/api/v1/auth/guest")).status_code == 201
        busy = await c.post("/api/v1/auth/guest")
    assert busy.status_code == 429
    assert busy.json()["detail"] == "The demo is busy. Try again shortly."


# ---------- purge ----------


@pytest.mark.integration
@requires_db
async def test_the_purge_deletes_expired_guests_and_only_them(
    new_guest: Any, login: LoginFn, monkeypatch: pytest.MonkeyPatch
) -> None:
    expired, expired_body = await new_guest()
    fresh, fresh_body = await new_guest()
    # A real user's organization and own demo workspace must survive.
    monkeypatch.setenv("AUTH_PROVIDER", "dev")
    get_settings.cache_clear()
    owner = await login(f"owner-{uuid.uuid4().hex[:6]}@co.example")
    real_org = await create_org(owner)
    del owner.headers["X-Org-Id"]
    real_demo = (await owner.post("/api/v1/orgs/demo")).json()["id"]
    monkeypatch.setenv("AUTH_PROVIDER", "guest")
    get_settings.cache_clear()

    expired_me = (await expired.get("/api/v1/me")).json()
    conn = await owner_conn()
    try:
        await conn.execute(
            "UPDATE users SET created_at = $2 WHERE id = $1",
            uuid.UUID(expired_me["id"]),
            datetime.now(UTC) - timedelta(hours=5),
        )
    finally:
        await conn.close()

    counts = await tasks._purge_guests()
    assert counts == {"organizations": 1, "users": 1}

    conn = await owner_conn()
    try:
        remaining = {
            str(r["id"])
            for r in await conn.fetch(
                "SELECT id FROM organizations WHERE id = ANY($1::uuid[])",
                [expired_body["org_id"], fresh_body["org_id"], real_org, real_demo],
            )
        }
        users = await conn.fetchval(
            "SELECT count(*) FROM users WHERE id = $1", uuid.UUID(expired_me["id"])
        )
        sessions = await conn.fetchval(
            "SELECT count(*) FROM sessions WHERE user_id = $1", uuid.UUID(expired_me["id"])
        )
    finally:
        await conn.close()
    assert remaining == {fresh_body["org_id"], real_org, real_demo}
    assert users == 0 and sessions == 0
    # The expired guest is signed out; the fresh one still works.
    assert (await expired.get("/api/v1/me")).status_code == 401
    assert (await fresh.get("/api/v1/me")).status_code == 200


@pytest.mark.integration
@requires_db
async def test_the_guest_purge_refuses_a_zero_age(db: None) -> None:
    conn = await owner_conn()
    try:
        with pytest.raises(Exception, match="max_age_hours"):
            await conn.fetch("SELECT * FROM cairn_purge_guests(0)")
    finally:
        await conn.close()
