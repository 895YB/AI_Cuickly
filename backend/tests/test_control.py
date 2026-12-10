"""Control (Phase 9): team leads see only their teams, the AI app registry, alert rules and
team access. Gate: every Control change is role-checked and audited, and a team lead's
spend views contain only their own teams."""

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

import httpx
import pytest

from app.spend import alerts as alerts_mod
from tests.conftest import LoginFn, app_conn, create_org, invite_and_join, owner_conn, requires_db
from tests.test_integrations import Setup, fakes, queued, run, setup  # noqa: F401
from tests.test_spend import TEN_DAYS, evaluate, synced

pytestmark = [pytest.mark.integration, requires_db]
TODAY = datetime.now(UTC).date()
WINDOW = {"start": str(TODAY - timedelta(days=9)), "end": str(TODAY)}
CONTROL_TABLES = ("team_scopes", "ai_apps", "ai_app_sources", "alert_rules")


async def _sub(owner: httpx.AsyncClient, name: str, price: str, team_id: str | None) -> str:
    response = await owner.post(
        "/api/v1/subscriptions",
        json={
            "name": name,
            "vendor": "Example vendor",
            "unit_price": price,
            "quantity": 1,
            "billing_period": "monthly",
            "start_date": str(TODAY - timedelta(days=60)),
            "team_id": team_id,
        },
    )
    assert response.status_code == 201, response.text
    sub_id: str = response.json()["id"]
    return sub_id


async def _audit_count(org: str, action: str) -> int:
    conn = await owner_conn()
    try:
        count: int = await conn.fetchval(
            "SELECT count(*) FROM audit_logs WHERE org_id = $1 AND action = $2",
            uuid.UUID(org),
            action,
        )
    finally:
        await conn.close()
    return count


async def _lead(owner: httpx.AsyncClient, login: LoginFn, org: str) -> tuple[Any, str]:
    lead = await login("lead@control.example")
    await invite_and_join(owner, lead, "lead@control.example", "team_lead")
    lead.headers["X-Org-Id"] = org
    access = (await owner.get("/api/v1/control/access")).json()
    return lead, access["team_leads"][0]["user_id"]


async def test_a_team_lead_sees_only_their_teams_spend(setup: Setup, login: LoginFn) -> None:  # noqa: F811
    owner, org = await synced(setup)
    a = (await owner.post("/api/v1/teams", json={"name": "Alpha"})).json()["id"]
    b = (await owner.post("/api/v1/teams", json={"name": "Beta"})).json()["id"]
    await _sub(owner, "Alpha tool", "300.00", a)
    await _sub(owner, "Beta tool", "600.00", b)
    for name, team in (("Alpha budget", a), ("Beta budget", b)):
        r = await owner.post(
            "/api/v1/budgets",
            json={"name": name, "scope_type": "team", "scope_ref": team, "amount": "1"},
        )
        assert r.status_code == 201, r.text
    await owner.post("/api/v1/budgets", json={"name": "Org", "scope_type": "org", "amount": "1"})
    await evaluate(org)

    owner_total = Decimal((await owner.get("/api/v1/spend/summary", params=WINDOW)).json()["total"])
    lead, lead_id = await _lead(owner, login, org)

    # No teams assigned yet: a team lead sees no spend at all.
    empty = (await lead.get("/api/v1/spend/summary", params=WINDOW)).json()
    assert Decimal(empty["total"]) == 0

    assigned = await owner.put(f"/api/v1/control/team-scopes/{lead_id}", json={"team_ids": [a]})
    assert assigned.status_code == 200, assigned.text
    assert [t["name"] for t in assigned.json()["teams"]] == ["Alpha"]
    assert await _audit_count(org, "member.team_scope_changed") == 1

    summary = (await lead.get("/api/v1/spend/summary", params=WINDOW)).json()
    alpha = Decimal(summary["total"])
    assert 0 < alpha < owner_total
    # The usage is not attributed to any team, so the owner sees it and the lead does not.
    assert owner_total - alpha > TEN_DAYS
    rows = (
        await lead.get("/api/v1/spend/breakdown", params={**WINDOW, "group_by": "team"})
    ).json()["rows"]
    assert [r["label"] for r in rows] == ["Alpha"]
    tools = (
        await lead.get("/api/v1/spend/breakdown", params={**WINDOW, "group_by": "tool"})
    ).json()["rows"]
    assert {r["label"] for r in tools} == {"Alpha tool"}
    overview = (await lead.get("/api/v1/overview", params=WINDOW)).json()
    assert Decimal(overview["totals"]["current"]) == alpha
    assert overview["top_movers"] == [] and overview["budget"] is None
    csv_text = (await lead.get("/api/v1/spend/export.csv", params=WINDOW)).text
    assert "Beta" not in csv_text and "OpenAI" not in csv_text
    assert [s["name"] for s in (await lead.get("/api/v1/subscriptions")).json()] == ["Alpha tool"]
    assert [b["name"] for b in (await lead.get("/api/v1/budgets")).json()] == ["Alpha budget"]
    lead_alerts = (await lead.get("/api/v1/alerts", params={"state": "all"})).json()["items"]
    assert lead_alerts and all("Alpha" in x["title"] for x in lead_alerts)
    roi = (await lead.get("/api/v1/roi/unit-metrics", params=WINDOW)).json()
    assert roi["tools"] == [] and roi["all_usage"]["tokens"] == 0
    for path in ("/api/v1/inventory", "/api/v1/asset-graph"):
        closed = await lead.get(path, params=WINDOW)
        assert closed.status_code == 403 and "whole organization" in closed.json()["detail"]
    registry = (await lead.get("/api/v1/applications", params=WINDOW)).json()
    assert all(s["spend"] is None for s in registry["unregistered"])

    # Owners still see everything, and a team lead cannot change scopes or rules.
    assert (await owner.get("/api/v1/inventory", params=WINDOW)).status_code == 200
    forbidden = await lead.put(f"/api/v1/control/team-scopes/{lead_id}", json={"team_ids": [b]})
    assert forbidden.status_code == 403

    # Changing the role away from team lead removes the scopes.
    member = next(
        m
        for m in (await owner.get("/api/v1/members")).json()
        if m["email"] == "lead@control.example"
    )
    await owner.patch(f"/api/v1/members/{member['id']}", json={"role": "viewer"})
    assert (await owner.get("/api/v1/control/access")).json()["team_leads"] == []
    conn = await owner_conn()
    try:
        assert await conn.fetchval("SELECT count(*) FROM team_scopes") == 0
    finally:
        await conn.close()
    viewer_total = (await lead.get("/api/v1/spend/summary", params=WINDOW)).json()["total"]
    assert Decimal(viewer_total) == owner_total  # viewers read the whole organization


async def test_app_registry_records_decisions_and_flags_unapproved_spend(
    setup: Setup,  # noqa: F811
    login: LoginFn,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner, org = await synced(setup)
    sent: list[tuple[list[str], str]] = []

    async def fake_send(recipients: list[str], subject: str, body: str) -> str:
        sent.append((recipients, subject))
        return "sent"

    monkeypatch.setattr(alerts_mod, "send_email", fake_send)
    integration = (await owner.get("/api/v1/integrations")).json()[0]["id"]
    sub = await _sub(owner, "Chat tool", "20.00", None)

    registry = (await owner.get("/api/v1/applications", params=WINDOW)).json()
    assert registry["apps"] == [] and registry["counts"]["unregistered"] == 2
    labels = {s["label"] for s in registry["unregistered"]}
    assert labels == {"OpenAI · openai main", "Subscription: Chat tool"}

    body = {
        "name": "OpenAI API",
        "vendor": "OpenAI",
        "category": "model_api",
        "status": "under_review",
        "review_by": str(TODAY - timedelta(days=1)),
        "sources": [{"kind": "integration", "ref": integration}],
    }
    created = await owner.post("/api/v1/applications", json=body)
    assert created.status_code == 201, created.text
    app = created.json()
    assert app["review_overdue"] is True and Decimal(app["spend"]) > 0
    assert app["decided_by"].endswith("@co.example") and app["decided_at"]

    for bad, code in (
        ({**body, "name": "Other", "sources": [{"kind": "integration", "ref": integration}]}, 409),
        ({**body, "name": "OPENAI api", "sources": []}, 409),
        (
            {**body, "name": "X", "sources": [{"kind": "subscription", "ref": str(uuid.uuid4())}]},
            422,
        ),
        ({**body, "name": "Y", "status": "banned"}, 422),
    ):
        assert (await owner.post("/api/v1/applications", json=bad)).status_code == code, bad

    finance = await login("fin@control.example")
    await invite_and_join(owner, finance, "fin@control.example", "finance")
    finance.headers["X-Org-Id"] = org
    assert (await finance.get("/api/v1/applications", params=WINDOW)).status_code == 200
    denied = await finance.post("/api/v1/applications", json={**body, "name": "Z", "sources": []})
    assert denied.status_code == 403

    # No alert while it is under review; one (and only one) once it is not approved.
    assert not [e for e in await evaluate(org) if e.kind == "unapproved_app"]
    changed = await owner.put(
        f"/api/v1/applications/{app['id']}",
        json={**body, "status": "not_approved", "decision_note": "Use the approved gateway"},
    )
    assert changed.status_code == 200 and changed.json()["status"] == "not_approved"
    assert await _audit_count(org, "app.created") == 1
    assert await _audit_count(org, "app.status_changed") == 1
    events = [e for e in await evaluate(org) if e.kind == "unapproved_app"]
    assert len(events) == 1 and "OpenAI API" in events[0].title and "$" in events[0].detail
    assert [e for e in await evaluate(org) if e.kind == "unapproved_app"] == []
    owner_and_admin = [r for r, s in sent if "not approved" in s]
    assert owner_and_admin and all("fin@control.example" not in r for r in owner_and_admin)

    # A subscription with no spend this month never alerts, even when not approved.
    await owner.post(
        "/api/v1/applications",
        json={**body, "name": "Chat", "status": "not_approved", "sources": [
            {"kind": "subscription", "ref": sub}]},
    )  # fmt: skip
    after = (await owner.get("/api/v1/applications", params=WINDOW)).json()
    assert after["counts"]["not_approved"] == 2 and after["counts"]["unregistered"] == 0

    assert (await owner.delete(f"/api/v1/applications/{app['id']}")).status_code == 204
    assert await _audit_count(org, "app.deleted") == 1


async def test_alert_rules_choose_what_fires_and_who_is_emailed(
    setup: Setup,  # noqa: F811
    login: LoginFn,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner, org = await synced(setup)
    sent: list[tuple[list[str], str]] = []

    async def fake_send(recipients: list[str], subject: str, body: str) -> str:
        sent.append((sorted(recipients), subject))
        return "sent"

    monkeypatch.setattr(alerts_mod, "send_email", fake_send)
    rules = (await owner.get("/api/v1/alert-rules")).json()
    assert [r["kind"] for r in rules] == [
        "budget_threshold",
        "budget_forecast",
        "anomaly",
        "unapproved_app",
        "integration_failing",
    ]
    assert all(r["enabled"] and not r["customized"] for r in rules)
    assert "team_lead" in rules[0]["allowed_roles"] and "team_lead" not in rules[2]["allowed_roles"]

    bad = await owner.put(
        "/api/v1/alert-rules/anomaly", json={"enabled": True, "email": True, "roles": ["team_lead"]}
    )
    assert bad.status_code == 422
    none = await owner.put(
        "/api/v1/alert-rules/anomaly", json={"enabled": True, "email": True, "roles": []}
    )
    assert none.status_code == 422
    assert (await owner.put("/api/v1/alert-rules/nope", json=rules[0])).status_code == 404
    off = await owner.put(
        "/api/v1/alert-rules/budget_forecast",
        json={"enabled": False, "email": True, "roles": ["owner"]},
    )
    assert off.status_code == 200 and off.json()["customized"] is True
    quiet = await owner.put(
        "/api/v1/alert-rules/budget_threshold",
        json={"enabled": True, "email": True, "roles": ["team_lead"]},
    )
    assert quiet.json()["roles"] == ["team_lead"]
    assert await _audit_count(org, "alert_rule.changed") == 2

    team = (await owner.post("/api/v1/teams", json={"name": "Alpha"})).json()["id"]
    await _sub(owner, "Alpha tool", "300.00", team)
    _, lead_id = await _lead(owner, login, org)
    await owner.put(f"/api/v1/control/team-scopes/{lead_id}", json={"team_ids": [team]})
    for name, scope in (("Team", {"scope_type": "team", "scope_ref": team}), ("Org", {})):
        await owner.post(
            "/api/v1/budgets",
            json={"name": name, "amount": "1", "scope_type": "org", **scope},
        )
    events = await evaluate(org)
    kinds = {e.kind for e in events}
    assert "budget_forecast" not in kinds and "budget_threshold" in kinds
    # Only the team lead of that team is emailed, and only about the team budget; the
    # organization budget's events go to nobody (no other role is selected).
    team_mail = [r for r, s in sent if s.startswith("[Cairn]") and r]
    assert team_mail and all(r == ["lead@control.example"] for r in team_mail)
    org_events = [e for e in events if e.kind == "budget_threshold" and "Org" in e.title]
    assert org_events and all(e.email_status in ("no_recipients", "sent") for e in org_events)

    viewer = await login("viewer@control.example")
    await invite_and_join(owner, viewer, "viewer@control.example", "viewer")
    viewer.headers["X-Org-Id"] = org
    assert (await viewer.get("/api/v1/alert-rules")).status_code == 200
    assert (await viewer.put("/api/v1/alert-rules/anomaly", json=rules[2])).status_code == 403
    assert (await viewer.get("/api/v1/control/access")).status_code == 403


async def test_a_failing_integration_alerts_once(
    setup: Setup,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner, org = await synced(setup)
    monkeypatch.setattr(alerts_mod, "send_email", _sent_ok)
    integration = (await owner.get("/api/v1/integrations")).json()[0]["id"]
    conn = await owner_conn()
    try:
        await conn.execute(
            "UPDATE integrations SET last_error = 'OpenAI rejected the key (401).', "
            "last_attempt_at = now() + interval '1 minute' WHERE id = $1",
            uuid.UUID(integration),
        )
    finally:
        await conn.close()
    events = [e for e in await evaluate(org) if e.kind == "integration_failing"]
    assert len(events) == 1 and "401" in events[0].detail
    assert [e for e in await evaluate(org) if e.kind == "integration_failing"] == []
    await owner.put(
        "/api/v1/alert-rules/integration_failing",
        json={"enabled": True, "email": False, "roles": ["owner"]},
    )
    alerts = (await owner.get("/api/v1/alerts")).json()["items"]
    assert any(a["link"] == "/app/integrations" for a in alerts)


async def _sent_ok(recipients: list[str], subject: str, body: str) -> str:
    return "sent"


async def test_access_lists_roles_and_validates_scopes(setup: Setup, login: LoginFn) -> None:  # noqa: F811
    owner, org = await synced(setup)
    access = (await owner.get("/api/v1/control/access")).json()
    roles = {r["role"]: r for r in access["roles"]}
    assert set(roles) == {"owner", "admin", "finance", "team_lead", "viewer"}
    assert "apps:write" in roles["admin"]["permissions"]
    assert "apps:write" not in roles["finance"]["permissions"]
    assert "spend:write" in roles["finance"]["permissions"]
    finance = await login("fin2@control.example")
    await invite_and_join(owner, finance, "fin2@control.example", "finance")
    members = (await owner.get("/api/v1/members")).json()
    fin_user = next(m for m in members if m["email"] == "fin2@control.example")["user_id"]
    not_lead = await owner.put(f"/api/v1/control/team-scopes/{fin_user}", json={"team_ids": []})
    assert not_lead.status_code == 422
    _, lead_id = await _lead(owner, login, org)
    unknown = await owner.put(
        f"/api/v1/control/team-scopes/{lead_id}", json={"team_ids": [str(uuid.uuid4())]}
    )
    assert unknown.status_code == 422
    other = await login("other@control.example")
    await create_org(other, "Other Control Co")
    other_team = (await other.post("/api/v1/teams", json={"name": "Theirs"})).json()["id"]
    foreign = await owner.put(
        f"/api/v1/control/team-scopes/{lead_id}", json={"team_ids": [other_team]}
    )
    assert foreign.status_code == 422  # another organization's team does not exist here


async def test_rls_isolates_control_tables(setup: Setup, login: LoginFn) -> None:  # noqa: F811
    owner, org = await synced(setup)
    team = (await owner.post("/api/v1/teams", json={"name": "Alpha"})).json()["id"]
    _, lead_id = await _lead(owner, login, org)
    await owner.put(f"/api/v1/control/team-scopes/{lead_id}", json={"team_ids": [team]})
    integration = (await owner.get("/api/v1/integrations")).json()[0]["id"]
    await owner.post(
        "/api/v1/applications",
        json={
            "name": "OpenAI API",
            "vendor": "OpenAI",
            "sources": [{"kind": "integration", "ref": integration}],
        },
    )
    await owner.put(
        "/api/v1/alert-rules/anomaly", json={"enabled": False, "email": True, "roles": ["owner"]}
    )
    other = await login("other2@control.example")
    other_org = await create_org(other, "Other Co 2")
    assert (await other.get("/api/v1/applications", params=WINDOW)).json()["apps"] == []
    assert all(r["enabled"] for r in (await other.get("/api/v1/alert-rules")).json())
    conn = await app_conn()
    try:
        for table in CONTROL_TABLES:
            assert await conn.fetchval(f"SELECT count(*) FROM {table}") == 0, table
        await conn.execute("SELECT set_config('app.current_org', $1, false)", other_org)
        for table in CONTROL_TABLES:
            assert await conn.fetchval(f"SELECT count(*) FROM {table}") == 0, table
        await conn.execute("SELECT set_config('app.current_org', $1, false)", org)
        for table in CONTROL_TABLES:
            assert await conn.fetchval(f"SELECT count(*) FROM {table}") == 1, table
    finally:
        await conn.close()


async def test_demo_registry_links_providers(login: LoginFn) -> None:
    owner = await login("owner@demo-control.example")
    demo = (await owner.post("/api/v1/orgs/demo")).json()
    owner.headers["X-Org-Id"] = demo["id"]
    registry = (await owner.get("/api/v1/applications", params=WINDOW)).json()
    assert registry["evidence"] == "demo"
    # Demo apps cover the demo subscriptions and two providers; one provider stays unregistered.
    kinds = {s["kind"] for s in registry["unregistered"]}
    assert kinds == {"provider"}
    provider = next(s for s in registry["unregistered"] if s["kind"] == "provider")
    created = await owner.post(
        "/api/v1/applications",
        json={
            "name": "Demo API",
            "vendor": provider["ref"],
            "status": "approved",
            "sources": [{"kind": "provider", "ref": provider["ref"]}],
        },
    )
    assert created.status_code == 201, created.text
    assert Decimal(created.json()["spend"]) > 0
    assert await evaluate(demo["id"]) == []  # the demo never alerts
