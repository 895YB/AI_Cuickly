"""The demo workspace's Control page: invented budgets, registry apps and team leads, labelled
and read-only, next to anything a visitor creates. Real organizations never see them."""

import uuid
from datetime import date, timedelta
from decimal import Decimal

import pytest

from app.control.demo import demo_apps, demo_budgets, demo_team_leads
from app.spend.ledger import DEMO_OWNERS, demo_subscriptions
from tests.conftest import LoginFn, requires_db

TODAY = date(2026, 12, 9)


def test_demo_rows_are_stable_and_point_at_demo_data() -> None:
    org = uuid.uuid4()
    assert [d.budget.id for d in demo_budgets(org)] == [d.budget.id for d in demo_budgets(org)]
    assert all(d.budget.org_id == org and d.budget.amount > 0 for d in demo_budgets(org))
    teams = {team for team, _ in DEMO_OWNERS.values()}
    apps = demo_apps(TODAY)
    assert all(a.owner_team is None or a.owner_team in teams for a in apps)
    subs = {str(s.id) for s, _ in demo_subscriptions(TODAY)}
    linked = {ref for a in apps for kind, ref in a.sources if kind == "subscription"}
    assert linked == subs
    assert {a.status for a in apps} == {"approved", "under_review", "not_approved", "retired"}
    assert all(name in teams for lead in demo_team_leads() for _, name in lead.teams)
    assert all(lead.email.endswith("@demo.example") for lead in demo_team_leads())


@requires_db
@pytest.mark.integration
async def test_demo_control_shows_read_only_demo_rows(login: LoginFn) -> None:
    owner = await login("owner@demo-control-rows.example")
    demo = (await owner.post("/api/v1/orgs/demo")).json()
    owner.headers["X-Org-Id"] = demo["id"]

    budgets = (await owner.get("/api/v1/budgets")).json()
    assert budgets and all(b["demo"] for b in budgets)
    assert {b["scope_label"] for b in budgets} >= {
        "Whole organization",
        "Provider: Anthropic",
        "Department: Engineering",
        "Team: Support Tools",
        "Project: Internal Chat",
    }
    assert all(Decimal(b["status"]["actual"]) > 0 for b in budgets)
    org_budget = next(b for b in budgets if b["scope_type"] == "org")
    assert (await owner.delete(f"/api/v1/budgets/{org_budget['id']}")).status_code == 404

    # A budget the visitor creates sits beside them and stays editable.
    created = await owner.post(
        "/api/v1/budgets",
        json={"name": "Mine", "scope_type": "org", "period": "monthly", "amount": "1000.00"},
    )
    assert created.status_code == 201, created.text
    assert created.json()["demo"] is False
    assert len((await owner.get("/api/v1/budgets")).json()) == len(budgets) + 1

    window = {"start": str(date.today() - timedelta(days=29)), "end": str(date.today())}
    registry = (await owner.get("/api/v1/applications", params=window)).json()
    demo_rows = [a for a in registry["apps"] if a["demo"]]
    assert len(demo_rows) == len(demo_apps(date.today()))
    assert registry["counts"]["approved"] == 3
    assert any(a["review_overdue"] for a in demo_rows)
    anthropic = next(a for a in demo_rows if a["name"] == "Anthropic API")
    assert Decimal(anthropic["spend"]) > 0
    assert [s["label"] for s in registry["unregistered"]] == ["API usage: Google"]
    assert (await owner.delete(f"/api/v1/applications/{anthropic['id']}")).status_code == 404
    # A demo app's source cannot be claimed twice.
    taken = await owner.post(
        "/api/v1/applications",
        json={
            "name": "Another Anthropic",
            "vendor": "Anthropic",
            "sources": [{"kind": "provider", "ref": "Anthropic"}],
        },
    )
    assert taken.status_code == 409

    access = (await owner.get("/api/v1/control/access")).json()
    leads = [t for t in access["team_leads"] if t["demo"]]
    assert len(leads) == 2 and all(t["teams"] for t in leads)
    # Demo teams are not offered for real team leads' scopes.
    assert not {t["id"] for lead in leads for t in lead["teams"]} & {
        t["id"] for t in access["teams"]
    }


@requires_db
@pytest.mark.integration
async def test_real_organizations_have_no_demo_control_rows(login: LoginFn) -> None:
    owner = await login("owner@real-control.example")
    org = (await owner.post("/api/v1/orgs", json={"name": "Real Control Co"})).json()
    owner.headers["X-Org-Id"] = org["id"]
    assert (await owner.get("/api/v1/budgets")).json() == []
    window = {"start": str(date.today() - timedelta(days=9)), "end": str(date.today())}
    assert (await owner.get("/api/v1/applications", params=window)).json()["apps"] == []
    assert (await owner.get("/api/v1/control/access")).json()["team_leads"] == []
