"""Phase 12 hardening: checks that hold across the whole API and schema, so a route or table
added later cannot quietly skip authentication, row-level security or the request limits."""

import re
import uuid
from typing import Any

import httpx
import pytest

from app.core.config import get_settings
from tests.conftest import LoginFn, create_org, owner_conn, requires_db

# Operations anyone may call without signing in. Anything else must answer 401.
PUBLIC = {
    ("GET", "/healthz"),
    ("GET", "/readyz"),
    ("GET", "/healthz/jobs"),  # worker heartbeat age, for uptime monitors
    ("GET", "/api/v1/auth/config"),
    ("GET", "/api/v1/auth/login"),
    ("GET", "/api/v1/auth/callback"),
    ("POST", "/api/v1/auth/dev-login"),
    ("POST", "/api/v1/auth/guest"),  # public demo only (AUTH_PROVIDER=guest); 404 elsewhere
    ("POST", "/api/v1/auth/logout"),
    ("POST", "/api/v1/invitations/lookup"),
    ("POST", "/api/v1/demo-requests"),
    ("GET", "/api/v1/meta"),  # app name, version and environment
    ("GET", "/api/v1/roles"),  # the fixed role and permission matrix
}
# Tables shared by every organization on purpose (no org_id column), checked by name so a
# new table without org_id is a conscious decision.
GLOBAL_TABLES = {"users", "sessions", "organizations", "alembic_version", "demo_requests"}


def _operations(app: Any) -> list[tuple[str, str]]:
    return [
        (method.upper(), path)
        for path, ops in app.openapi()["paths"].items()
        for method in ops
        if method in ("get", "post", "put", "patch", "delete")
    ]


def test_public_list_is_current(app: Any) -> None:
    assert PUBLIC <= set(_operations(app)), "a public route was removed or renamed"


async def test_every_other_route_requires_sign_in(client: httpx.AsyncClient, app: Any) -> None:
    origin = get_settings().frontend_url.rstrip("/")
    failures = []
    for method, path in _operations(app):
        if (method, path) in PUBLIC:
            continue
        url = re.sub(r"\{[^}]+\}", str(uuid.uuid4()), path)
        response = await client.request(
            method,
            url,
            headers={"Origin": origin, "X-Org-Id": str(uuid.uuid4())},
            json={} if method != "GET" else None,
        )
        if response.status_code != 401:
            failures.append(f"{method} {path} -> {response.status_code}")
    assert not failures, failures


async def test_api_responses_are_not_cacheable(client: httpx.AsyncClient) -> None:
    response = await client.get("/api/v1/auth/config")
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["x-content-type-options"] == "nosniff"


async def test_oversized_bodies_are_refused(client: httpx.AsyncClient) -> None:
    limit = get_settings().max_request_bytes
    origin = get_settings().frontend_url.rstrip("/")
    declared = await client.post(
        "/api/v1/demo-requests",
        content=b"x" * (limit + 1),
        headers={"Content-Type": "application/json", "Origin": origin},
    )
    assert declared.status_code == 413

    async def chunks() -> Any:  # no Content-Length: counted while reading
        for _ in range(limit // 65536 + 2):
            yield b" " * 65536

    streamed = await client.post(
        "/api/v1/demo-requests",
        content=chunks(),
        headers={"Content-Type": "application/json", "Origin": origin},
    )
    assert streamed.status_code == 413


@requires_db
async def test_signed_in_sessions_are_rate_limited(
    login: LoginFn, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "api_rate_limit_per_minute", 5)
    alice = await login("alice@limits.example")
    bob = await login("bob@limits.example")
    codes = [(await alice.get("/api/v1/me")).status_code for _ in range(7)]
    assert codes[:4] == [200] * 4 and codes[-1] == 429
    assert (await bob.get("/api/v1/me")).status_code == 200  # per session, not global


@requires_db
async def test_every_tenant_table_has_forced_row_level_security(login: LoginFn) -> None:
    owner = await login("rls@schema.example")
    await create_org(owner, "Schema Co")  # makes sure the schema is migrated
    conn = await owner_conn()
    try:
        tables = await conn.fetch(
            """
            SELECT c.relname, c.relrowsecurity, c.relforcerowsecurity,
                   EXISTS (SELECT 1 FROM information_schema.columns col
                           WHERE col.table_schema = 'public' AND col.table_name = c.relname
                             AND col.column_name = 'org_id') AS has_org,
                   (SELECT count(*) FROM pg_policies p
                    WHERE p.schemaname = 'public' AND p.tablename = c.relname) AS policies
            FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
            WHERE n.nspname = 'public' AND c.relkind = 'r'
            """
        )
    finally:
        await conn.close()
    unprotected = [
        t["relname"]
        for t in tables
        if t["has_org"] and not (t["relrowsecurity"] and t["relforcerowsecurity"] and t["policies"])
    ]
    assert not unprotected, f"tenant tables without forced RLS: {unprotected}"
    unexplained = [
        t["relname"]
        for t in tables
        if not t["has_org"] and t["relname"] not in GLOBAL_TABLES and not t["relrowsecurity"]
    ]
    assert not unexplained, f"tables with no org_id and no RLS: {unexplained}"
