"""Customer data deletion and retention: an owner can delete the organization and everything
in it, and the nightly purge removes raw provider records and demo requests past their
retention, without crossing into data it should keep."""

import uuid
from typing import Any

import pytest

from app.integrations import tasks
from app.worker.celery_app import celery_app
from tests.conftest import LoginFn, create_org, invite_and_join, owner_conn, requires_db
from tests.test_integrations import Setup, fakes, queued, run, setup  # noqa: F401

pytestmark = [pytest.mark.integration, requires_db]


async def _rows_by_table(org_id: str) -> dict[str, int]:
    """Rows that belong to the organization, in every table that has an org_id column."""
    conn = await owner_conn()
    try:
        tables = [
            r["table_name"]
            for r in await conn.fetch(
                "SELECT table_name FROM information_schema.columns "
                "WHERE table_schema = 'public' AND column_name = 'org_id'"
            )
        ]
        counts = {
            t: await conn.fetchval(f"SELECT count(*) FROM {t} WHERE org_id = $1", uuid.UUID(org_id))
            for t in tables
        }
        counts["organizations"] = await conn.fetchval(
            "SELECT count(*) FROM organizations WHERE id = $1", uuid.UUID(org_id)
        )
    finally:
        await conn.close()
    return counts


async def test_an_owner_deletes_the_organization_and_all_its_data(
    setup: Setup,  # noqa: F811
    login: LoginFn,
) -> None:
    owner, org, integration = await setup()
    assert (await run(org, integration["id"])).status == "succeeded"
    budget = await owner.post(
        "/api/v1/budgets",
        json={"name": "All", "scope_type": "org", "period": "monthly", "amount": "500.00"},
    )
    assert budget.status_code == 201, budget.text
    admin_email = f"admin-{uuid.uuid4().hex[:6]}@co.example"
    admin = await login(admin_email)
    await invite_and_join(owner, admin, admin_email, "admin")
    # Another organization's data must survive.
    _, other, other_integration = await setup()
    await run(other, other_integration["id"])
    other_before = await _rows_by_table(other)

    before = await _rows_by_table(org)
    for table in ("integrations", "raw_usage_records", "usage_facts_daily", "org_data_keys"):
        assert before[table] > 0, table
    assert before["audit_logs"] > 0 and before["budgets"] == 1 and before["memberships"] == 2

    denied = await admin.request(
        "DELETE", "/api/v1/orgs/current", json={"confirm_name": "Spend Co"}
    )
    assert denied.status_code == 403
    wrong = await owner.request("DELETE", "/api/v1/orgs/current", json={"confirm_name": "spend"})
    assert wrong.status_code == 422
    assert (await _rows_by_table(org))["organizations"] == 1

    deleted = await owner.request(
        "DELETE", "/api/v1/orgs/current", json={"confirm_name": "Spend Co"}
    )
    assert deleted.status_code == 204, deleted.text
    after = await _rows_by_table(org)
    assert {t: n for t, n in after.items() if n} == {}
    assert await _rows_by_table(other) == other_before

    # The people keep their accounts; the organization is simply gone for them.
    assert (await owner.get("/api/v1/me")).status_code == 200
    assert (await owner.get("/api/v1/orgs/current")).status_code in (403, 404)


async def test_the_nightly_purge_respects_each_organizations_retention(
    setup: Setup,  # noqa: F811
) -> None:
    _, keep, keep_integration = await setup()
    _, purge, purge_integration = await setup()
    for org, integration in ((keep, keep_integration), (purge, purge_integration)):
        await run(org, integration["id"])
    conn = await owner_conn()
    try:
        # Age every raw record by 400 days. One organization keeps 395 days, the other 730.
        for org in (keep, purge):
            await conn.execute(
                "UPDATE raw_usage_records SET day = day - 400 WHERE org_id = $1", uuid.UUID(org)
            )
        await conn.execute(
            "UPDATE organizations SET retention_days = 730 WHERE id = $1", uuid.UUID(keep)
        )
        facts_before = await conn.fetchval(
            "SELECT count(*) FROM usage_facts_daily WHERE org_id = $1", uuid.UUID(purge)
        )
        raw_keep = await conn.fetchval(
            "SELECT count(*) FROM raw_usage_records WHERE org_id = $1", uuid.UUID(keep)
        )
        for name, age in (("old", "400 days"), ("recent", "10 days")):
            await conn.execute(
                "INSERT INTO demo_requests (id, name, email, company, role, monthly_ai_spend,"
                " created_at) VALUES ($1, $2, $3, 'Co', 'Role', 'under_10k',"
                f" now() - interval '{age}')",
                uuid.uuid4(),
                f"retention-{name}",
                f"{name}@retention.example",
            )
    finally:
        await conn.close()

    counts: dict[str, Any] = await tasks._purge()  # runs as the app role
    assert counts["raw_records"] > 0 and counts["demo_requests"] >= 1

    conn = await owner_conn()
    try:
        assert (
            await conn.fetchval(
                "SELECT count(*) FROM raw_usage_records WHERE org_id = $1", uuid.UUID(purge)
            )
            == 0
        )
        assert (
            await conn.fetchval(
                "SELECT count(*) FROM raw_usage_records WHERE org_id = $1", uuid.UUID(keep)
            )
            == raw_keep
        )
        # The daily totals every page reads are kept.
        assert (
            await conn.fetchval(
                "SELECT count(*) FROM usage_facts_daily WHERE org_id = $1", uuid.UUID(purge)
            )
            == facts_before
        )
        names = {
            r["name"]
            for r in await conn.fetch(
                "SELECT name FROM demo_requests WHERE name LIKE 'retention-%'"
            )
        }
        assert names == {"retention-recent"}
    finally:
        await conn.close()


async def test_the_purge_cannot_be_turned_into_deleting_everything() -> None:
    conn = await owner_conn()
    try:
        with pytest.raises(Exception, match="at least 1"):
            await conn.fetch("SELECT * FROM cairn_purge_expired(0)")
    finally:
        await conn.close()


def test_the_purge_runs_nightly() -> None:
    entry = celery_app.conf.beat_schedule["purge-expired"]
    assert entry["task"] == "cairn.purge_expired"
    assert "cairn.purge_expired" in celery_app.tasks


async def test_a_member_deletes_their_account_but_a_sole_owner_cannot(
    login: LoginFn,
) -> None:
    owner = await login("owner@account-delete.example")
    org = await create_org(owner, "Account Co")
    viewer_email = f"viewer-{uuid.uuid4().hex[:6]}@account-delete.example"
    viewer = await login(viewer_email)
    await invite_and_join(owner, viewer, viewer_email, "viewer")
    viewer_id = (await viewer.get("/api/v1/me")).json()["id"]

    refused = await owner.delete("/api/v1/me")
    assert refused.status_code == 409
    assert "only owner of Account Co" in refused.json()["detail"]

    deleted = await viewer.delete("/api/v1/me")
    assert deleted.status_code == 204, deleted.text
    assert "max-age=0" in deleted.headers.get("set-cookie", "").lower()
    assert (await viewer.get("/api/v1/me")).status_code == 401
    conn = await owner_conn()
    try:
        assert (
            await conn.fetchval("SELECT count(*) FROM users WHERE id = $1", uuid.UUID(viewer_id))
            == 0
        )
        assert (
            await conn.fetchval(
                "SELECT count(*) FROM memberships WHERE org_id = $1", uuid.UUID(org)
            )
            == 1
        )
        # What they did stays in the organization's audit log, without them.
        assert await conn.fetchval(
            "SELECT count(*) FROM audit_logs WHERE org_id = $1 AND actor_user_id IS NULL",
            uuid.UUID(org),
        )
    finally:
        await conn.close()
    members = (await owner.get("/api/v1/members")).json()
    assert [m["email"] for m in members] == ["owner@account-delete.example"]


async def test_the_purge_removes_sessions_that_ended_long_ago(login: LoginFn) -> None:
    await login("session-holder@purge.example")
    conn = await owner_conn()
    try:
        user_id = await conn.fetchval(
            "SELECT id FROM users WHERE email = 'session-holder@purge.example'"
        )
        current = await conn.fetchval("SELECT count(*) FROM sessions WHERE user_id = $1", user_id)
        for token, expires, revoked in (
            ("old-expired", "now() - interval '40 days'", "NULL"),
            ("old-revoked", "now() + interval '1 day'", "now() - interval '31 days'"),
            ("recent-revoked", "now() + interval '1 day'", "now() - interval '2 days'"),
        ):
            await conn.execute(
                "INSERT INTO sessions (id, user_id, token_hash, expires_at, revoked_at, ip)"
                f" VALUES ($1, $2, $3, {expires}, {revoked}, '203.0.113.9')",
                uuid.uuid4(),
                user_id,
                f"{token}-{uuid.uuid4().hex}",
            )
    finally:
        await conn.close()
    counts = await tasks._purge()
    assert counts["sessions"] >= 2
    conn = await owner_conn()
    try:
        left = await conn.fetchval("SELECT count(*) FROM sessions WHERE user_id = $1", user_id)
    finally:
        await conn.close()
    assert left == current + 1  # the active session and the recently revoked one
