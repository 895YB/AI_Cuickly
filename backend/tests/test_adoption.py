"""Adoption: the GitHub Copilot connector, seats, activity, departments and identity links."""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from app.integrations import tasks
from app.integrations.connectors import TRANSPORTS
from app.integrations.connectors import github_copilot as copilot_mod
from app.integrations.connectors.base import ConnectorError, InvalidResponse, MissingPermission
from app.integrations.connectors.github_copilot import GitHubCopilotConnector, normalize_user_day
from tests.conftest import LoginFn, app_conn, create_org, invite_and_join, requires_db
from tests.fakes import GITHUB_NO_METRICS_TOKEN, GITHUB_TOKEN, FakeGitHub

TODAY = datetime.now(UTC).date()


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch: pytest.MonkeyPatch) -> None:
    async def fake_sleep(_: float) -> None:
        return None

    monkeypatch.setattr(copilot_mod, "_sleep", fake_sleep)


def connector(
    fake: FakeGitHub, token: str = GITHUB_TOKEN, org: str = "acme"
) -> GitHubCopilotConnector:
    return GitHubCopilotConnector(token, account=org, transport=fake.transport())


# ---------- connector (no database)


async def test_seats_are_read_across_pages() -> None:
    conn = connector(FakeGitHub(extra_seats=150))
    seats = await conn.seats()
    await conn.aclose()
    assert len(seats) == 154
    alice = next(s for s in seats if s.user_login == "alice")
    assert alice.external_user_id == "1" and alice.plan_type == "business"
    assert alice.assigning_team == "Engineering" and alice.last_activity_at is not None
    carol = next(s for s in seats if s.user_login == "carol")
    assert carol.last_activity_at is None


async def test_reports_are_downloaded_without_the_token() -> None:
    fake = FakeGitHub()
    conn = connector(fake)
    rows = [r async for r in conn.fetch(TODAY - timedelta(days=4), TODAY)]
    await conn.aclose()
    assert fake.storage_auth_headers == []  # the GitHub token never reached the storage host
    days = {r.day for r in rows}
    assert days == {TODAY - timedelta(days=i) for i in range(1, 5)}  # today is not complete yet
    assert {r.payload["user_login"] for r in rows} == {"alice", "carol"}
    assert "totals_by_client" not in rows[0].payload  # raw storage keeps only used fields


async def test_report_links_must_be_https() -> None:
    conn = connector(FakeGitHub(link_scheme="http"))
    with pytest.raises(InvalidResponse):
        _ = [r async for r in conn.fetch(TODAY - timedelta(days=2), TODAY)]
    await conn.aclose()


async def test_no_reports_for_days_is_an_error_not_zero_use() -> None:
    conn = connector(FakeGitHub(no_reports=True))
    with pytest.raises(ConnectorError, match="usage metrics"):
        _ = [r async for r in conn.fetch(TODAY - timedelta(days=10), TODAY)]
    await conn.aclose()


async def test_validate_explains_missing_access() -> None:
    conn = connector(FakeGitHub(), token=GITHUB_NO_METRICS_TOKEN)
    with pytest.raises(MissingPermission, match="usage metrics") as info:
        await conn.validate()
    await conn.aclose()
    assert GITHUB_NO_METRICS_TOKEN not in info.value.message
    wrong_org = connector(FakeGitHub(), org="nope")
    with pytest.raises(ConnectorError, match="could not find"):
        await wrong_org.validate()
    await wrong_org.aclose()


def test_active_means_real_use_not_telemetry() -> None:
    idle = normalize_user_day({"user_id": 3, "user_login": "carol", "used_chat": False})
    assert idle["active"] is False and idle["models"] == {}
    used = normalize_user_day(
        {
            "user_id": 1,
            "user_login": "alice",
            "used_cli": True,
            "ai_credits_used": 0.5,
            "totals_by_model_feature": [{"model": "auto", "user_initiated_interaction_count": 2}],
        }
    )
    assert used["active"] is True and used["models"] == {"auto": 2}
    assert str(used["ai_credits"]) == "0.5"


# ---------- end to end (database)

Setup = Any


@pytest.fixture
def github(monkeypatch: pytest.MonkeyPatch) -> FakeGitHub:
    fake = FakeGitHub()
    monkeypatch.setitem(TRANSPORTS, "github_copilot", fake.transport())
    monkeypatch.setattr(tasks, "enqueue_sync", lambda *a: None)
    return fake


async def _sync(org_id: str, integration_id: str) -> Any:
    from app.core.db import get_sessionmaker
    from app.integrations.sync import run_sync

    async with get_sessionmaker()() as session:
        return await run_sync(session, uuid.UUID(org_id), uuid.UUID(integration_id), "initial")


async def _connect(
    login: LoginFn, email: str = "owner@copilot.example"
) -> tuple[Any, str, dict[str, Any]]:
    owner = await login(email)
    org = await create_org(owner, "Copilot Co")
    response = await owner.post(
        "/api/v1/integrations",
        json={
            "provider": "github_copilot",
            "name": "GitHub",
            "account": "acme",
            "api_key": GITHUB_TOKEN,
            "backfill_days": 14,
        },
    )
    assert response.status_code == 201, response.text
    return owner, org, response.json()


def _range(days: int = 7) -> dict[str, str]:
    return {"start": str(TODAY - timedelta(days=days - 1)), "end": str(TODAY)}


@requires_db
async def test_connect_requires_a_valid_organization(login: LoginFn, github: FakeGitHub) -> None:
    owner = await login("o@gh.example")
    await create_org(owner, "GH Co")
    body = {"provider": "github_copilot", "name": "GitHub", "api_key": GITHUB_TOKEN}
    assert (await owner.post("/api/v1/integrations", json=body)).status_code == 422
    bad = await owner.post("/api/v1/integrations", json={**body, "account": "nope"})
    assert bad.status_code == 400 and "could not find" in bad.json()["detail"]
    injected = await owner.post("/api/v1/integrations", json={**body, "account": "acme/../x"})
    assert injected.status_code == 422


@requires_db
async def test_seats_and_activity_become_adoption(login: LoginFn, github: FakeGitHub) -> None:
    owner, org, body = await _connect(login)
    run = await _sync(org, body["id"])
    assert run.status == "succeeded", run.error_message
    assert run.provider_total_usd is None and run.cairn_total_usd is None  # no money in Copilot
    item = (await owner.get("/api/v1/integrations")).json()[0]
    assert item["seats"] == 4 and item["account"] == "acme" and item["reconciliation"] is None

    a = (await owner.get("/api/v1/adoption", params=_range())).json()
    assert a["evidence"] == "measured"
    assert a["seats"] == {
        "total": 4,
        "used_in_range": 1,
        "idle": 2,
        "new_unused": 1,
        "pending_cancellation": 0,
    }
    assert a["active_users"]["current"] == 1  # carol's telemetry-only rows do not count
    assert [d["active_users"] for d in a["daily"]][-1] == 0 and max(
        d["active_users"] for d in a["daily"]
    ) == 1
    assert {m["name"]: m["users"] for m in a["models"]} == {"gpt-5.4": 1}
    assert {f["name"] for f in a["features"]} == {"Code completion", "Agent mode"}
    assert {s["login"] for s in a["idle_seats"]} == {"bob", "carol"}
    bob = next(s for s in a["idle_seats"] if s["login"] == "bob")
    assert bob["days_idle"] == 45
    assert a["by_department"] == [
        {"department": "Not in the directory", "seats": 4, "used": 1, "idle": 2}
    ]

    # Re-syncing replaces, never duplicates.
    await _sync(org, body["id"])
    again = (await owner.get("/api/v1/adoption", params=_range())).json()
    assert again["active_users"] == a["active_users"] and again["seats"] == a["seats"]


@requires_db
async def test_departments_from_directory_and_manual_links(
    login: LoginFn, github: FakeGitHub
) -> None:
    owner, org, body = await _connect(login, "owner2@copilot.example")
    await _sync(org, body["id"])
    dept = (await owner.post("/api/v1/departments", json={"name": "Engineering"})).json()
    team = (
        await owner.post("/api/v1/teams", json={"name": "Platform", "department_id": dept["id"]})
    ).json()
    # Exact external ID match links alice automatically.
    await owner.post(
        "/api/v1/people",
        json={
            "email": "alice@co.example",
            "full_name": "Alice A",
            "team_id": team["id"],
            "external_id": "Alice",
        },
    )
    # Carol's login matches nobody: it needs a manual link.
    carol_p = (
        await owner.post(
            "/api/v1/people",
            json={"email": "c@co.example", "full_name": "Carol C", "team_id": team["id"]},
        )
    ).json()
    a = (await owner.get("/api/v1/adoption", params=_range())).json()
    carol = next(x for x in a["logins"] if x["login"] == "carol")
    assert carol["person_id"] is None
    link = await owner.post(
        "/api/v1/identity-links",
        json={"external_user_id": carol["external_user_id"], "person_id": carol_p["id"]},
    )
    assert link.status_code == 201, link.text
    a = (await owner.get("/api/v1/adoption", params=_range())).json()
    eng = next(d for d in a["by_department"] if d["department"] == "Engineering")
    assert eng == {"department": "Engineering", "seats": 2, "used": 1, "idle": 1}
    assert next(s for s in a["idle_seats"] if s["login"] == "carol")["person"] == "Carol C"
    # Unknown seat or foreign person is refused.
    bad = await owner.post(
        "/api/v1/identity-links", json={"external_user_id": "999", "person_id": carol_p["id"]}
    )
    assert bad.status_code == 404
    # Removing the link puts carol back outside the directory.
    assert (await owner.delete(f"/api/v1/identity-links/{link.json()['id']}")).status_code == 204
    a = (await owner.get("/api/v1/adoption", params=_range())).json()
    assert next(d for d in a["by_department"] if d["department"] == "Engineering")["seats"] == 1


@requires_db
async def test_viewers_see_aggregates_but_no_people(login: LoginFn, github: FakeGitHub) -> None:
    owner, org, body = await _connect(login, "owner3@copilot.example")
    await _sync(org, body["id"])
    viewer = await login("viewer@copilot.example")
    await invite_and_join(owner, viewer, "viewer@copilot.example", "viewer")
    viewer.headers["X-Org-Id"] = org
    a = (await viewer.get("/api/v1/adoption", params=_range())).json()
    assert a["seats"]["total"] == 4
    assert a["idle_seats"] is None and a["logins"] is None
    assert "alice" not in str(a) and "bob" not in str(a)
    link = await viewer.post(
        "/api/v1/identity-links", json={"external_user_id": "1", "person_id": str(uuid.uuid4())}
    )
    assert link.status_code == 403


@requires_db
async def test_demo_workspace_shows_labelled_invented_adoption(login: LoginFn) -> None:
    owner = await login("demo@copilot.example")
    demo = (await owner.post("/api/v1/orgs/demo")).json()
    owner.headers["X-Org-Id"] = demo["id"]
    first = (await owner.get("/api/v1/adoption", params=_range(30))).json()
    second = (await owner.get("/api/v1/adoption", params=_range(30))).json()
    assert first == second and first["evidence"] == "demo"
    s = first["seats"]
    assert s["total"] == sum(d["seats"] for d in first["by_department"]) == 112
    assert s["used_in_range"] == sum(d["used"] for d in first["by_department"])


@requires_db
async def test_real_org_without_copilot_gets_nothing_invented(login: LoginFn) -> None:
    owner = await login("none@copilot.example")
    await create_org(owner, "Nothing Co")
    a = (await owner.get("/api/v1/adoption", params=_range())).json()
    assert a["evidence"] == "none" and a["seats"] is None and a["daily"] == []


@requires_db
async def test_rls_isolates_adoption_tables(login: LoginFn, github: FakeGitHub) -> None:
    _, org_a, body = await _connect(login, "a@iso.example")
    await _sync(org_a, body["id"])
    other = await login("b@iso.example")
    org_b = await create_org(other, "Other")
    conn = await app_conn()
    try:
        async with conn.transaction():
            await conn.execute("SELECT set_config('app.current_org', $1, true)", org_b)
            for table in ("seats", "user_activity_daily", "identity_links"):
                count = await conn.fetchval(
                    f"SELECT count(*) FROM {table} WHERE org_id = $1", uuid.UUID(org_a)
                )
                assert count == 0, table
        async with conn.transaction():
            await conn.execute("SELECT set_config('app.current_org', $1, true)", org_a)
            assert await conn.fetchval("SELECT count(*) FROM seats") == 4
    finally:
        await conn.close()
