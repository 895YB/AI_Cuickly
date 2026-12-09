import os

# Pin a predictable test environment before the app (and its settings) are imported.
# Explicit environment variables take precedence over any developer .env file.
os.environ["APP_ENV"] = "test"
os.environ["AUTH_PROVIDER"] = "dev"
os.environ["SESSION_SECRET"] = "test-session-secret-not-used-anywhere-else-0123456789"  # noqa: S105
os.environ["COOKIE_SECURE"] = "false"
os.environ["FRONTEND_URL"] = "http://localhost:5173"
os.environ["CORS_ORIGINS"] = "http://localhost:5173"
os.environ.setdefault("LOG_LEVEL", "WARNING")
# Test-only vault key (32 zero-indexed bytes); never used outside the test suite.
os.environ["CREDENTIALS_MASTER_KEY"] = "AAECAwQFBgcICQoLDA0ODxAREhMUFRYXGBkaGxwdHh8="

import subprocess
import sys
from collections.abc import AsyncIterator, Awaitable, Callable
from pathlib import Path

import asyncpg
import fakeredis
import httpx
import pytest
from hypothesis import settings as hypothesis_settings

from app.main import create_app

# Property tests: no on-disk example database (the container's /app is read-only for it).
hypothesis_settings.register_profile("cairn", database=None)
hypothesis_settings.load_profile("cairn")

TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL")
TEST_MIGRATION_DATABASE_URL = os.environ.get("TEST_MIGRATION_DATABASE_URL")
BACKEND_DIR = Path(__file__).resolve().parents[1]
ORIGIN = {"Origin": "http://localhost:5173"}

requires_db = pytest.mark.skipif(
    not (TEST_DATABASE_URL and TEST_MIGRATION_DATABASE_URL),
    reason="TEST_DATABASE_URL and TEST_MIGRATION_DATABASE_URL not set",
)


def run_alembic(*args: str) -> None:
    env = {
        **os.environ,
        "DATABASE_URL": TEST_DATABASE_URL or "",
        "MIGRATION_DATABASE_URL": TEST_MIGRATION_DATABASE_URL or "",
    }
    subprocess.run(  # noqa: S603 - fixed argv, no shell
        [sys.executable, "-m", "alembic", *args], cwd=BACKEND_DIR, env=env, check=True
    )


def plain_url(url: str) -> str:
    return url.replace("postgresql+asyncpg://", "postgresql://")


@pytest.fixture(autouse=True)
def fake_redis(monkeypatch: pytest.MonkeyPatch) -> fakeredis.FakeAsyncRedis:
    """Rate limiting uses a fresh in-memory Redis per test."""
    from app.core import ratelimit

    redis = fakeredis.FakeAsyncRedis()
    monkeypatch.setattr(ratelimit, "get_redis", lambda: redis)
    return redis


@pytest.fixture
def app():  # type: ignore[no-untyped-def]
    return create_app()


@pytest.fixture
async def client(app) -> AsyncIterator[httpx.AsyncClient]:  # type: ignore[no-untyped-def]
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test", headers=ORIGIN) as c:
        yield c


@pytest.fixture(scope="session")
def migrated() -> None:
    if not (TEST_DATABASE_URL and TEST_MIGRATION_DATABASE_URL):
        pytest.skip("no test database")
    run_alembic("upgrade", "head")


@pytest.fixture
async def db(migrated: None, monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[None]:
    """Point the app at the test database (as the least-privilege app role) and wipe all
    data afterwards (as the owner)."""
    from app.core.config import get_settings
    from app.core.db import get_engine, get_sessionmaker

    monkeypatch.setenv("DATABASE_URL", TEST_DATABASE_URL or "")
    monkeypatch.setenv("SMTP_HOST", "")  # tests never send real email, even to a dev catcher
    for cached in (get_settings, get_engine, get_sessionmaker):
        cached.cache_clear()
    yield
    await get_engine().dispose()
    for cached in (get_settings, get_engine, get_sessionmaker):
        cached.cache_clear()
    conn = await asyncpg.connect(plain_url(TEST_MIGRATION_DATABASE_URL or ""))
    try:
        # DELETE, not TRUNCATE: TRUNCATE syncs every table's files to disk, which on Docker
        # Desktop's virtual disk costs seconds per test. Foreign-key triggers are off for this
        # one transaction (the owner role may do that), so the order does not matter.
        await conn.execute("""
            DO $$
            DECLARE t text;
            BEGIN
                SET LOCAL session_replication_role = replica;
                FOR t IN SELECT tablename FROM pg_tables
                         WHERE schemaname = 'public' AND tablename <> 'alembic_version'
                LOOP
                    EXECUTE format('DELETE FROM %I', t);
                END LOOP;
            END $$;
        """)
    finally:
        await conn.close()


LoginFn = Callable[..., Awaitable[httpx.AsyncClient]]


@pytest.fixture
async def login(app, db: None) -> AsyncIterator[LoginFn]:  # type: ignore[no-untyped-def]
    """Return a function that signs a user in and gives back their own HTTP client."""
    clients: list[httpx.AsyncClient] = []

    async def _login(email: str, name: str | None = None) -> httpx.AsyncClient:
        c = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test", headers=ORIGIN
        )
        clients.append(c)
        response = await c.post("/api/v1/auth/dev-login", json={"email": email, "name": name})
        assert response.status_code == 204, response.text
        return c

    yield _login
    for c in clients:
        await c.aclose()


async def create_org(c: httpx.AsyncClient, name: str = "Acme") -> str:
    response = await c.post("/api/v1/orgs", json={"name": name})
    assert response.status_code == 201, response.text
    org_id: str = response.json()["id"]
    c.headers["X-Org-Id"] = org_id
    return org_id


async def invite_and_join(
    owner: httpx.AsyncClient, member: httpx.AsyncClient, email: str, role: str
) -> str:
    response = await owner.post("/api/v1/invitations", json={"email": email, "role": role})
    assert response.status_code == 201, response.text
    token = response.json()["accept_url"].rsplit("/", 1)[1]
    accepted = await member.post("/api/v1/invitations/accept", json={"token": token})
    assert accepted.status_code == 200, accepted.text
    member.headers["X-Org-Id"] = owner.headers["X-Org-Id"]
    return token


async def owner_conn() -> asyncpg.Connection:
    return await asyncpg.connect(plain_url(TEST_MIGRATION_DATABASE_URL or ""))


async def app_conn() -> asyncpg.Connection:
    return await asyncpg.connect(plain_url(TEST_DATABASE_URL or ""))
