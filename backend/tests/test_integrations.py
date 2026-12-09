"""Integrations end to end: connect, vault, sync, reconcile, attribute, and read it back."""

import uuid
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

import httpx
import pytest

from app.integrations import tasks
from app.integrations.connectors import TRANSPORTS
from app.integrations.connectors import openai as openai_mod
from tests.conftest import LoginFn, app_conn, create_org, invite_and_join, owner_conn, requires_db
from tests.fakes import ANTHROPIC_KEY, OPENAI_DAILY_TOTAL, OPENAI_KEY, FakeAnthropic, FakeOpenAI

pytestmark = [pytest.mark.integration, requires_db]
TODAY = datetime.now(UTC).date()
Queued = list[tuple[uuid.UUID, uuid.UUID, str]]


@pytest.fixture
def queued(monkeypatch: pytest.MonkeyPatch) -> Queued:
    calls: Queued = []
    monkeypatch.setattr(tasks, "enqueue_sync", lambda o, i, t: calls.append((o, i, t)))

    async def no_sleep(_: float) -> None:
        return None

    monkeypatch.setattr(openai_mod, "_sleep", no_sleep)
    return calls


@pytest.fixture
def fakes(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    openai, anthropic = FakeOpenAI(), FakeAnthropic()
    monkeypatch.setitem(TRANSPORTS, "openai", openai.transport())
    monkeypatch.setitem(TRANSPORTS, "anthropic", anthropic.transport())
    return {"openai": openai, "anthropic": anthropic}


async def run(org_id: str, integration_id: str, trigger: str = "initial") -> Any:
    from app.core.db import get_sessionmaker
    from app.integrations.sync import run_sync

    async with get_sessionmaker()() as session:
        return await run_sync(session, uuid.UUID(org_id), uuid.UUID(integration_id), trigger)


async def connect(
    c: httpx.AsyncClient, provider: str = "openai", key: str = OPENAI_KEY, days: int = 10
) -> httpx.Response:
    return await c.post(
        "/api/v1/integrations",
        json={
            "provider": provider,
            "name": f"{provider} main",
            "api_key": key,
            "backfill_days": days,
        },
    )


Setup = Callable[..., Awaitable[tuple[httpx.AsyncClient, str, dict[str, Any]]]]


@pytest.fixture
def setup(login: LoginFn, queued: Queued, fakes: dict[str, Any]) -> Setup:
    async def _setup(
        provider: str = "openai", key: str = OPENAI_KEY
    ) -> tuple[httpx.AsyncClient, str, dict[str, Any]]:
        owner = await login(f"owner-{uuid.uuid4().hex[:6]}@co.example")
        org = await create_org(owner, "Spend Co")
        response = await connect(owner, provider, key)
        assert response.status_code == 201, response.text
        return owner, org, response.json()

    return _setup


async def test_connect_stores_the_key_encrypted_and_never_returns_it(
    setup: Setup, queued: Queued
) -> None:
    owner, org, body = await setup()
    assert body["credential_hint"] == OPENAI_KEY[-4:]
    assert body["health"] == "syncing"
    assert OPENAI_KEY not in str(body)
    assert queued == [(uuid.UUID(org), uuid.UUID(body["id"]), "initial")]
    listed = (await owner.get("/api/v1/integrations")).json()
    assert OPENAI_KEY not in str(listed)
    conn = await owner_conn()
    try:
        stored = await conn.fetchval(
            "SELECT credential FROM integrations WHERE id = $1", uuid.UUID(body["id"])
        )
        wrapped = await conn.fetchval(
            "SELECT wrapped_key FROM org_data_keys WHERE org_id = $1", uuid.UUID(org)
        )
        audit = await conn.fetch(
            "SELECT before, after FROM audit_logs WHERE org_id = $1", uuid.UUID(org)
        )
    finally:
        await conn.close()
    assert OPENAI_KEY.encode() not in stored and len(wrapped) > 32
    assert all(OPENAI_KEY not in str(row) for row in audit)


async def test_a_bad_key_is_rejected_before_anything_is_stored(
    login: LoginFn, queued: Queued, fakes: dict[str, Any]
) -> None:
    owner = await login("owner@bad.example")
    await create_org(owner, "Bad Key Co")
    wrong = await connect(owner, "openai", "sk-wrong-000000000000")
    assert wrong.status_code == 400 and "Admin key" in wrong.json()["detail"]
    project_key = await connect(owner, "anthropic", "sk-ant-api03-not-admin-0000")
    assert project_key.status_code == 400 and "Admin API key" in project_key.json()["detail"]
    assert (await owner.get("/api/v1/integrations")).json() == [] and queued == []


async def test_demo_workspace_cannot_connect(
    login: LoginFn, queued: Queued, fakes: dict[str, Any]
) -> None:
    owner = await login("owner@demo-int.example")
    demo = (await owner.post("/api/v1/orgs/demo")).json()
    owner.headers["X-Org-Id"] = demo["id"]
    assert (await connect(owner)).status_code == 400


async def test_roles(setup: Setup, login: LoginFn) -> None:
    owner, org, body = await setup()
    finance = await login("fin@co.example")
    await invite_and_join(owner, finance, "fin@co.example", "finance")
    finance.headers["X-Org-Id"] = org
    assert (await finance.get("/api/v1/integrations")).status_code == 200
    assert (await connect(finance)).status_code == 403
    assert (await finance.post(f"/api/v1/integrations/{body['id']}/sync")).status_code == 403
    viewer = await login("view@co.example")
    await invite_and_join(owner, viewer, "view@co.example", "viewer")
    viewer.headers["X-Org-Id"] = org
    assert (await viewer.get("/api/v1/integrations")).status_code == 403
    assert (
        await viewer.get("/api/v1/overview", params={"start": str(TODAY), "end": str(TODAY)})
    ).status_code == 200


async def test_sync_builds_facts_that_reconcile_and_resync_is_idempotent(setup: Setup) -> None:
    owner, org, body = await setup()
    first = await run(org, body["id"])
    assert first.status == "succeeded", first.error_message
    assert first.provider_total_usd == first.cairn_total_usd == OPENAI_DAILY_TOTAL * 10
    second = await run(org, body["id"], "manual")
    assert second.status == "succeeded"
    assert second.cairn_total_usd == second.provider_total_usd
    item = (await owner.get("/api/v1/integrations")).json()[0]
    assert item["health"] == "healthy"
    assert item["reconciliation"]["within_tolerance"] is True
    assert item["reconciliation"]["difference_pct"] == "0.000"
    assert item["spend_30d"] == str((OPENAI_DAILY_TOTAL * 10).quantize(Decimal("0.01")))
    conn = await owner_conn()
    try:
        facts = await conn.fetchval(
            "SELECT count(*) FROM usage_facts_daily WHERE org_id = $1", uuid.UUID(org)
        )
    finally:
        await conn.close()
    assert facts == 10 * (4 + 2)  # replaced, not appended
    runs = (await owner.get(f"/api/v1/integrations/{body['id']}/runs")).json()
    assert [r["status"] for r in runs] == ["succeeded", "succeeded"]


async def test_overview_inventory_and_graph_use_measured_data(setup: Setup) -> None:
    owner, org, body = await setup()
    await run(org, body["id"])
    window = {"start": str(TODAY - timedelta(days=9)), "end": str(TODAY)}
    ov = (await owner.get("/api/v1/overview", params=window)).json()
    assert ov["evidence"] == "measured" and ov["providers"] == ["OpenAI"]
    assert Decimal(ov["totals"]["current"]) == (OPENAI_DAILY_TOTAL * 10).quantize(Decimal("0.01"))
    assert ov["budget"] is None  # nobody set one
    e = ov["explanation"]
    effects = sum(Decimal(e[k]) for k in ("volume", "mix", "price", "new"))
    assert Decimal(e["previous"]) + effects == Decimal(e["current"])
    assert Decimal(ov["attribution"]["attributed"]) == 0
    inv = (await owner.get("/api/v1/inventory", params=window)).json()
    assert {m["model"] for m in inv["models"]} >= {"gpt-4o", "o3"}
    gpt = next(m for m in inv["models"] if m["model"] == "gpt-4o")
    assert gpt["input_tokens"] == 800 * 10 and gpt["requests"] == 100
    assert {a["name"] for a in inv["assets"]} >= {"Support bot", "Research", "proj_a prod key"}
    graph = (await owner.get("/api/v1/asset-graph", params=window)).json()
    for column in range(5):
        col = sum(Decimal(n["spend"]) for n in graph["nodes"] if n["column"] == column)
        assert col == Decimal(graph["total"]), column
    assert {n["label"] for n in graph["nodes"] if n["column"] == 4} == {"Unattributed"}


async def test_attribution_rules_move_spend_to_projects(setup: Setup) -> None:
    owner, org, body = await setup()
    await run(org, body["id"])
    project = (await owner.post("/api/v1/projects", json={"name": "Customer support"})).json()
    entities = (await owner.get("/api/v1/external-entities")).json()
    support = next(e for e in entities if e["name"] == "Support bot")
    rules = await owner.post(
        "/api/v1/attribution-rules",
        json={"entity_kind": "project", "entity_id": support["id"], "project_id": project["id"]},
    )
    assert rules.status_code == 201, rules.text
    window = {"start": str(TODAY - timedelta(days=9)), "end": str(TODAY)}
    ov = (await owner.get("/api/v1/overview", params=window)).json()
    assert Decimal(ov["attribution"]["attributed"]) == Decimal("3.00")  # (0.1 + 0.2) x 10
    assert ov["top_movers"][0]["name"] in {"Customer support", "Research (unattributed)"}
    # A later sync keeps the mapping.
    await run(org, body["id"], "manual")
    ov = (await owner.get("/api/v1/overview", params=window)).json()
    assert Decimal(ov["attribution"]["attributed"]) == Decimal("3.00")
    # A name rule catches the other project; deleting it moves the spend back.
    other = (await owner.post("/api/v1/projects", json={"name": "R&D"})).json()
    created = (
        await owner.post(
            "/api/v1/attribution-rules",
            json={"entity_kind": "project", "pattern": "research", "project_id": other["id"]},
        )
    ).json()
    ov = (await owner.get("/api/v1/overview", params=window)).json()
    assert Decimal(ov["attribution"]["unattributed"]) == 0
    name_rule = next(r for r in created if r["match_type"] == "name_contains")
    assert (await owner.delete(f"/api/v1/attribution-rules/{name_rule['id']}")).status_code == 204
    ov = (await owner.get("/api/v1/overview", params=window)).json()
    assert Decimal(ov["attribution"]["attributed"]) == Decimal("3.00")


async def test_rule_precedence_key_then_direct_then_name(setup: Setup) -> None:
    owner, org, body = await setup()
    await run(org, body["id"])
    window = {"start": str(TODAY - timedelta(days=9)), "end": str(TODAY)}
    by_name = (await owner.post("/api/v1/projects", json={"name": "By name"})).json()
    by_scope = (await owner.post("/api/v1/projects", json={"name": "By project"})).json()
    by_key = (await owner.post("/api/v1/projects", json={"name": "By key"})).json()
    entities = (await owner.get("/api/v1/external-entities")).json()
    support = next(e for e in entities if e["name"] == "Support bot")
    key = next(e for e in entities if e["name"] == "proj_a prod key")
    # Created in the "wrong" order on purpose: precedence must not depend on age.
    for payload in (
        {
            "entity_kind": "project",
            "pattern": "support",
            "project_id": by_name["id"],
            "priority": 0,
        },
        {"entity_kind": "project", "entity_id": support["id"], "project_id": by_scope["id"]},
        {"entity_kind": "api_key", "entity_id": key["id"], "project_id": by_key["id"]},
    ):
        assert (await owner.post("/api/v1/attribution-rules", json=payload)).status_code == 201
    movers = (await owner.get("/api/v1/overview", params=window)).json()["top_movers"]
    names = {m["name"]: m["current"] for m in movers}
    # proj_a's keyed spend (0.1 + 0.2 per day) goes to the key's project.
    assert names.get("By key") == "3.00" and "By project" not in names and "By name" not in names


async def test_anthropic_sync(setup: Setup) -> None:
    owner, org, body = await setup("anthropic", ANTHROPIC_KEY)
    result = await run(org, body["id"])
    assert result.status == "succeeded", result.error_message
    assert result.cairn_total_usd == result.provider_total_usd > 0
    item = (await owner.get("/api/v1/integrations")).json()[0]
    assert item["provider_refreshed_at"] is not None
    assert item["data_through"] == str(TODAY - timedelta(days=1))  # today is partial


async def test_failures_are_recorded_without_the_secret(
    setup: Setup, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner, org, body = await setup()

    def revoked(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"error": {"message": f"bad key {OPENAI_KEY}"}})

    monkeypatch.setitem(TRANSPORTS, "openai", httpx.MockTransport(revoked))
    result = await run(org, body["id"])
    assert result.status == "failed" and result.error_class == "auth_failed"
    item = (await owner.get("/api/v1/integrations")).json()[0]
    assert item["health"] == "failing" and OPENAI_KEY not in str(item)
    ov = (
        await owner.get("/api/v1/overview", params={"start": str(TODAY), "end": str(TODAY)})
    ).json()
    assert ov["evidence"] == "none"
    assert ov["alerts"][0]["severity"] == "critical"


async def test_sync_works_when_openai_refuses_key_grouping(
    setup: Setup, fakes: dict[str, Any]
) -> None:
    owner, org, body = await setup()
    fakes["openai"].no_key_grouping = True
    result = await run(org, body["id"])
    assert result.status == "succeeded", result.error_message
    assert result.cairn_total_usd == result.provider_total_usd == OPENAI_DAILY_TOTAL * 10
    item = (await owner.get("/api/v1/integrations")).json()[0]
    assert item["health"] == "healthy" and item["reconciliation"]["within_tolerance"]


async def test_non_usd_rows_are_held_out(setup: Setup, fakes: dict[str, Any]) -> None:
    owner, org, body = await setup()
    fakes["openai"].currency = "eur"
    result = await run(org, body["id"])
    assert result.held_out_rows == 40 and result.cairn_total_usd == 0
    window = {"start": str(TODAY - timedelta(days=9)), "end": str(TODAY)}
    ov = (await owner.get("/api/v1/overview", params=window)).json()
    assert any(a["title"] == "Some spend is not in USD" for a in ov["alerts"])


async def test_pause_rotate_and_delete(setup: Setup, queued: Queued) -> None:
    owner, org, body = await setup()
    path = f"/api/v1/integrations/{body['id']}"
    paused = (await owner.patch(path, json={"paused": True})).json()
    assert paused["health"] == "paused"
    assert (await owner.post(f"{path}/sync")).status_code == 409
    assert await run(org, body["id"]) is None
    await owner.patch(path, json={"paused": False})
    rotated = await owner.put(f"{path}/credential", json={"api_key": "sk-wrong-000000000000"})
    assert rotated.status_code == 400
    assert (await owner.delete(path)).status_code == 204
    assert (await owner.get("/api/v1/integrations")).json() == []


async def test_scheduler_sees_due_integrations_across_orgs_but_nothing_else(setup: Setup) -> None:
    _, org_a, a = await setup()
    _, _, b = await setup()
    await run(org_a, a["id"])  # just synced: not due
    conn = await app_conn()
    try:
        due = await conn.fetch("SELECT org_id, id FROM cairn_due_integrations(60)")
        visible = await conn.fetchval("SELECT count(*) FROM integrations")
    finally:
        await conn.close()
    assert {str(r["id"]) for r in due} == {b["id"]}
    assert visible == 0  # the app role still sees no rows without an org context


async def test_rls_isolates_integration_tables(setup: Setup) -> None:
    _, org_a, a = await setup()
    await run(org_a, a["id"])
    _, org_b, _ = await setup()
    conn = await app_conn()
    try:
        async with conn.transaction():
            await conn.execute("SELECT set_config('app.current_org', $1, true)", org_b)
            for table in (
                "integrations",
                "usage_facts_daily",
                "raw_usage_records",
                "external_entities",
                "sync_runs",
                "org_data_keys",
            ):
                rows = await conn.fetchval(
                    f"SELECT count(*) FROM {table} WHERE org_id = $1", uuid.UUID(org_a)
                )
                assert rows == 0, table
    finally:
        await conn.close()
