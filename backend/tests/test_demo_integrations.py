"""The demo workspace's Integrations page: invented, labelled, consistent with the demo spend
pages, and read-only. Real organizations never see invented integrations."""

import uuid
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from app.insights.demo_assets import demo_inventory
from app.integrations.demo import demo_entities, demo_integrations, demo_runs
from tests.conftest import LoginFn, requires_db

NOW = datetime(2026, 12, 9, 15, 40, tzinfo=UTC)
TODAY = NOW.date()
LEDGER_NAME = {"openai": "OpenAI", "anthropic": "Anthropic", "google_vertex": "Google"}


def test_demo_integrations_cover_the_demo_providers_and_copilot() -> None:
    items = demo_integrations("seed", NOW)
    assert [i["provider"] for i in items] == [
        "openai",
        "anthropic",
        "google_vertex",
        "github_copilot",
    ]
    assert all(str(i["name"]).endswith("(demo)") and i["health"] == "healthy" for i in items)
    copilot = items[-1]
    assert isinstance(copilot["seats"], int) and copilot["seats"] > 0
    assert copilot["spend_30d"] == "0.00" and copilot["reconciliation"] is None
    # Stable for the same seed and time; syncs are in the past.
    assert demo_integrations("seed", NOW) == items
    assert all(i["last_success_at"] <= NOW for i in items)  # type: ignore[operator]


def test_demo_spend_matches_visibility() -> None:
    inventory = demo_inventory("seed", TODAY - timedelta(days=29), TODAY, TODAY)
    by_provider: dict[str, Decimal] = defaultdict(Decimal)
    for asset in inventory.assets:
        if asset.kind == "api_key":
            by_provider[asset.provider] += Decimal(asset.spend)
    for item in demo_integrations("seed", NOW)[:3]:
        visible = by_provider[LEDGER_NAME[str(item["provider"])]]
        assert abs(Decimal(str(item["spend_30d"])) - visible) <= Decimal("0.01") * 20


def test_demo_runs_and_entities_belong_to_demo_integrations() -> None:
    items = demo_integrations("seed", NOW)
    ids = {i["id"] for i in items}
    runs = demo_runs("seed", items[0]["id"], NOW)  # type: ignore[arg-type]
    assert runs is not None and len(runs) == 20
    assert all(r["status"] == "succeeded" for r in runs)
    assert demo_runs("seed", uuid.uuid4(), NOW) is None
    entities = demo_entities("seed", NOW)
    assert entities and all(e["integration_id"] in ids for e in entities)
    assert {e["kind"] for e in entities} >= {"api_key", "project", "workspace"}


@requires_db
async def test_demo_workspace_lists_read_only_demo_integrations(login: LoginFn) -> None:
    owner = await login("integrations-demo@example.com")
    real = (await owner.post("/api/v1/orgs", json={"name": "Real Co"})).json()
    demo = (await owner.post("/api/v1/orgs/demo")).json()
    owner.headers["X-Org-Id"] = demo["id"]
    listed = (await owner.get("/api/v1/integrations")).json()
    assert len(listed) == 4 and all(i["name"].endswith("(demo)") for i in listed)
    first = listed[0]["id"]
    runs = await owner.get(f"/api/v1/integrations/{first}/runs")
    assert runs.status_code == 200 and len(runs.json()) == 20
    assert (await owner.get(f"/api/v1/integrations/{uuid.uuid4()}/runs")).status_code == 404
    entities = (await owner.get("/api/v1/external-entities")).json()
    assert entities and {e["integration_id"] for e in entities} <= {i["id"] for i in listed}
    # Nothing can be changed: the demo integrations are not stored.
    assert (await owner.post(f"/api/v1/integrations/{first}/sync")).status_code == 404
    assert (
        await owner.patch(f"/api/v1/integrations/{first}", json={"paused": True})
    ).status_code == 404
    assert (await owner.delete(f"/api/v1/integrations/{first}")).status_code == 404
    # A real organization never sees invented integrations.
    owner.headers["X-Org-Id"] = real["id"]
    assert (await owner.get("/api/v1/integrations")).json() == []
    assert (await owner.get("/api/v1/external-entities")).json() == []
