from collections import defaultdict
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest

from app.insights.demo_assets import demo_graph, demo_inventory
from app.insights.overview import demo_overview
from tests.conftest import LoginFn, requires_db

TODAY = date(2026, 12, 9)
START = TODAY - timedelta(29)


def test_every_graph_column_adds_up_to_the_total() -> None:
    g = demo_graph("seed", START, TODAY, TODAY)
    assert g.evidence == "demo" and g.currency == "USD"
    by_column: dict[int, Decimal] = defaultdict(Decimal)
    for n in g.nodes:
        by_column[n.column] += Decimal(n.spend)
    assert sorted(by_column) == [0, 1, 2, 3, 4]
    assert all(v == Decimal(g.total) for v in by_column.values())
    labels = {n.label for n in g.nodes if n.column == 4}
    assert "Unattributed" in labels and "Support Assistant" in labels
    # Every edge joins neighbouring columns.
    column = {n.id: n.column for n in g.nodes}
    assert all(column[e.target] == column[e.source] + 1 for e in g.edges)


def test_graph_matches_the_demo_overview() -> None:
    g = demo_graph("seed", START, TODAY, TODAY)
    o = demo_overview("seed", START, TODAY, TODAY, datetime(2026, 12, 9, 15, tzinfo=UTC))
    assert o.totals is not None
    assert Decimal(g.total) == pytest.approx(Decimal(o.totals["current"]), abs=Decimal("0.05"))


def test_inventory_agrees_with_the_graph() -> None:
    g = demo_graph("seed", START, TODAY, TODAY)
    inv = demo_inventory("seed", START, TODAY, TODAY)
    assert inv.evidence == "demo"
    keys = [a for a in inv.assets if a.kind == "api_key"]
    scopes = [a for a in inv.assets if a.kind != "api_key"]
    cents = Decimal("0.01") * len(inv.assets)  # each row is rounded on its own
    for rows in (inv.models, keys, scopes):
        assert abs(sum(Decimal(r.spend) for r in rows) - Decimal(g.total)) <= cents
    assert all(m.first_seen <= m.last_seen and m.input_tokens > 0 for m in inv.models)
    # Same seed, same data; another seed, other numbers.
    assert demo_inventory("seed", START, TODAY, TODAY) == inv
    assert demo_graph("other", START, TODAY, TODAY).total != g.total


@requires_db
async def test_demo_workspace_gets_labelled_demo_data(login: LoginFn) -> None:
    owner = await login("asset-demo@example.com")
    real = await owner.post("/api/v1/orgs", json={"name": "Real Co"})
    demo = (await owner.post("/api/v1/orgs/demo")).json()
    rng = f"start={START}&end={TODAY}"
    owner.headers["X-Org-Id"] = demo["id"]
    graph = (await owner.get(f"/api/v1/asset-graph?{rng}")).json()
    inv = (await owner.get(f"/api/v1/inventory?{rng}")).json()
    assert graph["evidence"] == "demo" and graph["nodes"]
    assert inv["evidence"] == "demo" and inv["models"] and inv["assets"]
    too_old = (await owner.get("/api/v1/asset-graph?start=2020-01-01&end=2020-01-31")).status_code
    assert too_old == 400
    # A real organization is never shown invented assets.
    owner.headers["X-Org-Id"] = real.json()["id"]
    assert (await owner.get(f"/api/v1/asset-graph?{rng}")).json()["evidence"] == "none"
    assert (await owner.get(f"/api/v1/inventory?{rng}")).json()["evidence"] == "none"
