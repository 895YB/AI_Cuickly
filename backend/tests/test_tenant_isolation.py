"""Tenant isolation: one organization must never read, change or reference another's data.

Two layers are tested independently:
- the API (membership checks, org-scoped queries), and
- PostgreSQL row-level security, by connecting directly as the API's database role, which
  is what would still protect data if an application bug skipped an org filter.
"""

import asyncpg
import httpx
import pytest

from tests.conftest import LoginFn, app_conn, create_org, owner_conn, requires_db

pytestmark = [pytest.mark.integration, requires_db]

TENANT_TABLES = [
    "departments",
    "teams",
    "people",
    "projects",
    "audit_logs",
    "memberships",
    "invitations",
]

# Every org-scoped GET endpoint. New endpoints must be added here (see test_route_coverage).
TENANT_GET_ENDPOINTS = [
    "/api/v1/orgs/current",
    "/api/v1/members",
    "/api/v1/invitations",
    "/api/v1/departments",
    "/api/v1/teams",
    "/api/v1/people",
    "/api/v1/projects",
    "/api/v1/audit-logs",
    "/api/v1/overview",
    "/api/v1/inventory",
    "/api/v1/asset-graph",
    "/api/v1/integrations",
    "/api/v1/integrations/providers",
    "/api/v1/external-entities",
    "/api/v1/attribution-rules",
    "/api/v1/adoption",
    "/api/v1/spend/summary",
    "/api/v1/spend/breakdown",
    "/api/v1/spend/timeseries",
    "/api/v1/spend/explain",
    "/api/v1/spend/forecast",
    "/api/v1/spend/anomalies",
    "/api/v1/spend/export.csv",
    "/api/v1/spend/settings",
    "/api/v1/budgets",
    "/api/v1/alerts",
    "/api/v1/roi/unit-metrics",
    "/api/v1/roi/assumptions",
    "/api/v1/roi/estimate",
    "/api/v1/applications",
    "/api/v1/alert-rules",
    "/api/v1/control/access",
    "/api/v1/recommendations",
    "/api/v1/model-prices",
    "/api/v1/optimization/settings",
    "/api/v1/optimization/models",
    "/api/v1/subscriptions",
]


async def _seed(c: httpx.AsyncClient, prefix: str) -> dict[str, str]:
    dept = (await c.post("/api/v1/departments", json={"name": f"{prefix} Dept"})).json()
    team = (
        await c.post("/api/v1/teams", json={"name": f"{prefix} Team", "department_id": dept["id"]})
    ).json()
    person = (
        await c.post("/api/v1/people", json={"email": f"{prefix.lower()}@example.com"})
    ).json()
    project = (await c.post("/api/v1/projects", json={"name": f"{prefix} Project"})).json()
    invite = (
        await c.post("/api/v1/invitations", json={"email": f"new-{prefix.lower()}@example.com"})
    ).json()
    return {
        "departments": dept["id"],
        "teams": team["id"],
        "people": person["id"],
        "projects": project["id"],
        "invitations": invite["id"],
    }


@pytest.fixture
async def two_orgs(login: LoginFn) -> dict[str, object]:
    alice = await login("alice@a.example")
    org_a = await create_org(alice, "Org A")
    bob = await login("bob@b.example")
    org_b = await create_org(bob, "Org B")
    return {
        "alice": alice,
        "bob": bob,
        "org_a": org_a,
        "org_b": org_b,
        "ids_a": await _seed(alice, "A"),
        "ids_b": await _seed(bob, "B"),
    }


def test_route_coverage(app) -> None:  # type: ignore[no-untyped-def]
    """Fail when a new org-scoped GET route is added without an isolation test.

    Org-scoped routes are found through the public OpenAPI schema: they all declare the
    X-Org-Id header (from the get_org_context dependency)."""
    schema = app.openapi()
    scoped = {
        path
        for path, operations in schema["paths"].items()
        if "get" in operations
        and "{" not in path
        and any(
            p["in"] == "header" and p["name"].lower() == "x-org-id"
            for p in operations["get"].get("parameters", [])
        )
    }
    assert scoped == set(TENANT_GET_ENDPOINTS)


@pytest.mark.parametrize("path", TENANT_GET_ENDPOINTS)
async def test_non_member_cannot_use_another_orgs_context(two_orgs: dict, path: str) -> None:  # type: ignore[type-arg]
    alice: httpx.AsyncClient = two_orgs["alice"]
    response = await alice.get(path, headers={"X-Org-Id": two_orgs["org_b"]})
    assert response.status_code == 403


async def test_unknown_org_looks_the_same_as_a_foreign_org(two_orgs: dict) -> None:  # type: ignore[type-arg]
    alice: httpx.AsyncClient = two_orgs["alice"]
    foreign = await alice.get("/api/v1/departments", headers={"X-Org-Id": two_orgs["org_b"]})
    unknown = await alice.get(
        "/api/v1/departments", headers={"X-Org-Id": "00000000-0000-4000-8000-000000000000"}
    )
    assert foreign.status_code == unknown.status_code == 403
    assert foreign.json()["detail"] == unknown.json()["detail"]


@pytest.mark.parametrize("kind", ["departments", "teams", "people", "projects"])
async def test_foreign_ids_are_not_found_in_own_context(two_orgs: dict, kind: str) -> None:  # type: ignore[type-arg]
    alice: httpx.AsyncClient = two_orgs["alice"]
    foreign_id = two_orgs["ids_b"][kind]
    bodies = {
        "departments": {"name": "Hijacked"},
        "teams": {"name": "Hijacked"},
        "people": {"email": "hijacked@example.com"},
        "projects": {"name": "Hijacked"},
    }
    assert (await alice.patch(f"/api/v1/{kind}/{foreign_id}", json=bodies[kind])).status_code == 404
    assert (await alice.delete(f"/api/v1/{kind}/{foreign_id}")).status_code == 404
    # Bob's data is untouched.
    bob: httpx.AsyncClient = two_orgs["bob"]
    names = str((await bob.get(f"/api/v1/{kind}")).json())
    assert "Hijacked" not in names and "hijacked" not in names


async def test_foreign_member_and_invitation_ids_are_not_found(two_orgs: dict) -> None:  # type: ignore[type-arg]
    alice: httpx.AsyncClient = two_orgs["alice"]
    bob: httpx.AsyncClient = two_orgs["bob"]
    bob_member_id = (await bob.get("/api/v1/members")).json()[0]["id"]
    assert (
        await alice.patch(f"/api/v1/members/{bob_member_id}", json={"role": "viewer"})
    ).status_code == 404
    assert (await alice.delete(f"/api/v1/members/{bob_member_id}")).status_code == 404
    assert (
        await alice.delete(f"/api/v1/invitations/{two_orgs['ids_b']['invitations']}")
    ).status_code == 404


async def test_cannot_reference_another_orgs_rows(two_orgs: dict) -> None:  # type: ignore[type-arg]
    alice: httpx.AsyncClient = two_orgs["alice"]
    ids_b = two_orgs["ids_b"]
    r1 = await alice.post(
        "/api/v1/teams", json={"name": "X", "department_id": ids_b["departments"]}
    )
    r2 = await alice.post(
        "/api/v1/people", json={"email": "x@a.example", "team_id": ids_b["teams"]}
    )
    r3 = await alice.post("/api/v1/projects", json={"name": "X", "team_id": ids_b["teams"]})
    assert [r1.status_code, r2.status_code, r3.status_code] == [422, 422, 422]


async def test_lists_only_contain_own_rows(two_orgs: dict) -> None:  # type: ignore[type-arg]
    alice: httpx.AsyncClient = two_orgs["alice"]
    for path in TENANT_GET_ENDPOINTS[1:]:
        body = (await alice.get(path)).json()
        assert "B Dept" not in str(body) and "bob@b.example" not in str(body), path
    me = (await alice.get("/api/v1/me")).json()
    assert [m["org_name"] for m in me["memberships"]] == ["Org A"]


async def test_invitation_tokens_cannot_join_by_guessing(two_orgs: dict, login: LoginFn) -> None:  # type: ignore[type-arg]
    eve = await login("eve@evil.example")
    for token in ("A" * 43, two_orgs["ids_b"]["invitations"]):
        response = await eve.post("/api/v1/invitations/accept", json={"token": token})
        assert response.status_code == 404


# ---------- database layer: row-level security for the app role ----------


async def _count(
    conn: asyncpg.Connection, table: str, org: str | None, user: str | None = None
) -> int:
    async with conn.transaction():
        await conn.execute(
            "SELECT set_config('app.current_org', $1, true), set_config('app.current_user', $2, true)",
            org or "",
            user or "",
        )
        return int(await conn.fetchval(f"SELECT count(*) FROM {table}"))


async def test_rls_hides_everything_without_context(two_orgs: dict) -> None:  # type: ignore[type-arg]
    conn = await app_conn()
    try:
        for table in [*TENANT_TABLES, "organizations"]:
            assert await _count(conn, table, None) == 0, table
    finally:
        await conn.close()


async def test_rls_shows_only_the_current_org(two_orgs: dict) -> None:  # type: ignore[type-arg]
    conn = await app_conn()
    owner = await owner_conn()
    try:
        for table in TENANT_TABLES:
            total = int(await owner.fetchval(f"SELECT count(*) FROM {table}"))
            in_a = await _count(conn, table, two_orgs["org_a"])
            in_b = await _count(conn, table, two_orgs["org_b"])
            assert in_a > 0 and in_b > 0 and in_a + in_b == total, table
            expected_a = int(
                await owner.fetchval(
                    f"SELECT count(*) FROM {table} WHERE org_id = $1", two_orgs["org_a"]
                )
            )
            assert in_a == expected_a, table
    finally:
        await conn.close()
        await owner.close()


async def test_rls_blocks_writes_into_another_org(two_orgs: dict) -> None:  # type: ignore[type-arg]
    conn = await app_conn()
    try:
        async with conn.transaction():
            await conn.execute("SELECT set_config('app.current_org', $1, true)", two_orgs["org_a"])
            with pytest.raises(asyncpg.InsufficientPrivilegeError, match="row-level security"):
                await conn.execute(
                    "INSERT INTO departments (id, org_id, name, created_at, updated_at)"
                    " VALUES (gen_random_uuid(), $1, 'Planted', now(), now())",
                    two_orgs["org_b"],
                )
        async with conn.transaction():
            await conn.execute("SELECT set_config('app.current_org', $1, true)", two_orgs["org_a"])
            updated = await conn.execute(
                "UPDATE departments SET name = 'Hijacked' WHERE id = $1",
                two_orgs["ids_b"]["departments"],
            )
            deleted = await conn.execute(
                "DELETE FROM people WHERE id = $1", two_orgs["ids_b"]["people"]
            )
            assert updated == "UPDATE 0" and deleted == "DELETE 0"
        async with conn.transaction():
            await conn.execute("SELECT set_config('app.current_org', $1, true)", two_orgs["org_a"])
            with pytest.raises(asyncpg.InsufficientPrivilegeError, match="row-level security"):
                await conn.execute(
                    "UPDATE departments SET org_id = $1 WHERE id = $2",
                    two_orgs["org_b"],
                    two_orgs["ids_a"]["departments"],
                )
    finally:
        await conn.close()


async def test_context_does_not_leak_between_transactions(two_orgs: dict) -> None:  # type: ignore[type-arg]
    conn = await app_conn()
    try:
        assert await _count(conn, "departments", two_orgs["org_a"]) == 1
        # Same pooled connection, new transaction, no context: nothing visible.
        assert int(await conn.fetchval("SELECT count(*) FROM departments")) == 0
    finally:
        await conn.close()


async def test_app_role_cannot_bypass_or_disable_rls(two_orgs: dict) -> None:  # type: ignore[type-arg]
    conn = await app_conn()
    try:
        flags = await conn.fetchrow(
            "SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user"
        )
        assert flags["rolsuper"] is False and flags["rolbypassrls"] is False
        with pytest.raises(asyncpg.InsufficientPrivilegeError):
            await conn.execute("ALTER TABLE departments DISABLE ROW LEVEL SECURITY")
        with pytest.raises(asyncpg.InsufficientPrivilegeError):
            await conn.execute("SET row_security = off; SELECT count(*) FROM departments")
    finally:
        await conn.close()


async def test_composite_foreign_keys_reject_cross_org_links_even_for_the_owner(
    two_orgs: dict,
) -> None:  # type: ignore[type-arg]
    owner = await owner_conn()
    try:
        with pytest.raises(asyncpg.ForeignKeyViolationError):
            await owner.execute(
                "INSERT INTO teams (id, org_id, department_id, name, created_at, updated_at)"
                " VALUES (gen_random_uuid(), $1, $2, 'Cross', now(), now())",
                two_orgs["org_a"],
                two_orgs["ids_b"]["departments"],
            )
    finally:
        await owner.close()
