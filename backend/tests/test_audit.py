import asyncpg
import pytest

from tests.conftest import LoginFn, app_conn, create_org, invite_and_join, requires_db

pytestmark = [pytest.mark.integration, requires_db]


async def test_changes_are_audited_and_paginated(login: LoginFn) -> None:
    c = await login("owner@example.com")
    await create_org(c)
    for name in ("A", "B", "C"):
        await c.post("/api/v1/departments", json={"name": name})
    page1 = (await c.get("/api/v1/audit-logs", params={"limit": 2})).json()
    assert [e["action"] for e in page1["items"]] == ["department.created", "department.created"]
    assert page1["items"][0]["actor_email"] == "owner@example.com"
    page2 = (
        await c.get("/api/v1/audit-logs", params={"limit": 2, "cursor": page1["next_cursor"]})
    ).json()
    assert [e["action"] for e in page2["items"]] == ["department.created", "org.created"]
    assert page2["next_cursor"] is None
    assert (await c.get("/api/v1/audit-logs", params={"cursor": "bad"})).status_code == 400
    only = (await c.get("/api/v1/audit-logs", params={"action": "org.created"})).json()
    assert len(only["items"]) == 1


async def test_invitation_tokens_never_reach_the_audit_log(login: LoginFn) -> None:
    owner = await login("owner@example.com")
    await create_org(owner)
    member = await login("m@example.com")
    token = await invite_and_join(owner, member, "m@example.com", "viewer")
    entries = (await owner.get("/api/v1/audit-logs")).json()["items"]
    assert {"invitation.accepted", "invitation.created"} <= {e["action"] for e in entries}
    assert token not in str(entries)


async def test_viewers_cannot_read_the_audit_log(login: LoginFn) -> None:
    owner = await login("owner@example.com")
    await create_org(owner)
    viewer = await login("v@example.com")
    await invite_and_join(owner, viewer, "v@example.com", "viewer")
    assert (await viewer.get("/api/v1/audit-logs")).status_code == 403


async def test_audit_log_is_append_only_for_the_app_role(login: LoginFn) -> None:
    c = await login("owner@example.com")
    org_id = await create_org(c)
    conn = await app_conn()
    try:
        async with conn.transaction():
            await conn.execute("SELECT set_config('app.current_org', $1, true)", org_id)
            with pytest.raises(asyncpg.InsufficientPrivilegeError):
                await conn.execute("UPDATE audit_logs SET action = 'forged'")
        async with conn.transaction():
            await conn.execute("SELECT set_config('app.current_org', $1, true)", org_id)
            with pytest.raises(asyncpg.InsufficientPrivilegeError):
                await conn.execute("DELETE FROM audit_logs")
    finally:
        await conn.close()
