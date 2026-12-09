"""Optimization (Phase 10): rules-based recommendations with their assumptions, the decision
lifecycle, the customer's price catalog and the model comparison lab.

Proposed gate: every recommendation shows its formula and each input with its source, actions
record decisions only (audited, never changing a provider), and realized savings are measured
from the data afterwards.
"""

import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

import httpx

from app.optimize.rules import (
    AppSpend,
    BudgetRisk,
    KeyGroup,
    KeyInfo,
    Rate,
    SeatInfo,
    SeatTool,
    Workload,
    budget_risk,
    duplicate_seats,
    idle_keys,
    model_mix,
    overlapping_apps,
    per_m,
    unused_seats,
)
from tests.conftest import LoginFn, app_conn, create_org, invite_and_join, owner_conn, requires_db
from tests.fakes import FakeGitHub
from tests.test_adoption import _connect, _sync, github  # noqa: F401
from tests.test_integrations import Setup, fakes, queued, run, setup  # noqa: F401
from tests.test_spend import synced

TODAY = datetime.now(UTC).date()
OPT_TABLES = ("model_prices", "optimize_settings", "recommendations")


# ---------------------------------------------------------------- the rules (no database)


def _tool(key: str, logins: dict[str, int | None], price: str | None = "19.00") -> SeatTool:
    return SeatTool(
        key=key,
        name=f"Tool {key}",
        category="coding_assistant",
        seats=[
            SeatInfo(
                login,
                TODAY - timedelta(days) if days is not None else None,
                TODAY - timedelta(200),
            )
            for login, days in logins.items()
        ],
        seat_price=Decimal(price) if price else None,
        price_source="Subscription “Tool” (entered)",
        synced="synced 2026-12-09 06:00 UTC",
        monthly_cost=None,
    )


def test_unused_seats_shows_formula_inputs_and_people() -> None:
    [f] = unused_seats([_tool("a", {"ann": 1, "ben": 31, "cat": None})], 30, TODAY)
    assert f.title == "Reclaim 2 unused Tool a seats"
    assert f.savings == Decimal("38.00") and f.confidence == "high"
    assert f.formula == "unused seats × seat price per month"
    assert per_m(Decimal("2.8")) == "$2.80 per 1M tokens"
    assert per_m(Decimal("0.6448")) == "$0.6448 per 1M tokens"
    assert [(a["name"], a["value"]) for a in f.assumptions] == [
        ("Unused seats", "2"),
        ("Seat price per month", "$19.00"),
        ("Inactivity threshold", "30 days"),
    ]
    assert all(a["source"] for a in f.assumptions)
    assert [e["label"] for e in f.evidence] == ["cat", "ben"] and f.people_evidence
    # No linked subscription: the count stands, the saving is unknown, never guessed.
    [g] = unused_seats([_tool("b", {"ann": 40}, price=None)], 30, TODAY)
    assert g.savings is None and g.confidence == "medium"
    assert g.assumptions[1]["value"] == "Unknown"
    assert unused_seats([_tool("c", {"ann": 29})], 30, TODAY) == []


def test_duplicate_seats_and_overlapping_apps() -> None:
    a = _tool("a", {"ann": 1, "ben": 2}, "19.00")
    b = _tool("b", {"ANN": 1, "dee": 2}, "39.00")
    [f] = duplicate_seats([a, b])
    assert f.savings == Decimal("19.00")  # one duplicate, at the cheaper seat
    assert [e["label"] for e in f.evidence] == ["ann"]

    apps = [
        AppSpend("1", "Chat A", "chat_assistant", "approved", Decimal("500")),
        AppSpend("2", "Chat B", "chat_assistant", "under_review", Decimal("200")),
        AppSpend("3", "Chat C", "chat_assistant", "retired", Decimal("900")),
    ]
    [o] = overlapping_apps(apps)
    assert o.savings is None and o.confidence == "low"  # overlap in people is not known
    assert o.title == "2 chat assistants in use: Chat A and Chat B"
    assert o.assumptions[-1] == {
        "name": "People using both",
        "value": "Not known",
        "source": "Cairn has no per-person data",
    }


def test_idle_keys_are_hygiene_not_savings() -> None:
    group = KeyGroup(
        "i",
        "OpenAI · main",
        [KeyInfo("old", TODAY - timedelta(40)), KeyInfo("new", TODAY), KeyInfo("never", None)],
        "synced",
    )
    [f] = idle_keys([group], 30, TODAY)
    assert f.kind == "hygiene" and f.savings is None
    assert [e["label"] for e in f.evidence] == ["never", "old"]


def _rate(label: str, i: str, o: str, catalog: bool = True, family: str | None = None) -> Rate:
    return Rate(
        label, {"input": Decimal(i), "output": Decimal(o)}, "Price catalog", catalog, family
    )


def test_model_mix_is_a_candidate_with_its_arithmetic() -> None:
    w = Workload(
        "p1",
        "Search",
        "t1",
        "openai",
        "OpenAI",
        "big-model",
        Decimal("300"),
        {"input": 10_000_000, "output": 5_000_000},
    )
    rates = {
        ("openai", "big-model"): _rate("big-model", "10", "40"),
        ("openai", "small-model"): _rate("small-model", "1", "4"),
        ("anthropic", "other"): _rate("other", "0.1", "0.1"),  # another provider: never
    }
    [f] = model_mix([w], rates, Decimal(100), 30, 30)
    # Same tokens on small-model: 10M × $1 + 5M × $4 = $30; saving $300 − $30.
    assert f.savings == Decimal("270.00") and f.confidence == "medium"
    assert f.title == "Evaluate small-model for Search (now big-model)"
    assert f.team_id == "t1"
    names = [a["name"] for a in f.assumptions]
    assert "Same tokens on small-model, last 30 days" in names
    assert f.assumptions[-1]["value"] == "Not compared"  # quality is never assumed
    # Different families never match; a measured-only rate is low confidence.
    family = {
        ("openai", "big-model"): _rate("big-model", "10", "40", family="a"),
        ("openai", "small-model"): _rate("small-model", "1", "4", family="b"),
    }
    assert model_mix([w], family, Decimal(100), 30, 30) == []
    measured = {("openai", "small-model"): _rate("small-model", "1", "4", catalog=False)}
    assert model_mix([w], measured, Decimal(100), 30, 30)[0].confidence == "low"
    # Under the minimum spend or the minimum saving: nothing.
    assert model_mix([w], rates, Decimal(1000), 30, 30) == []
    assert model_mix([w], rates, Decimal(100), 95, 30) == []
    # A token type the candidate has no price for: it cannot be compared.
    cached = Workload(**{**w.__dict__, "tokens": {**w.tokens, "cache_read": 1}})
    assert model_mix([cached], rates, Decimal(100), 30, 30) == []


def test_budget_risk() -> None:
    b = BudgetRisk(
        "b1",
        "Org",
        Decimal(100),
        date(2026, 12, 1),
        date(2026, 12, 31),
        Decimal(60),
        Decimal(130),
        Decimal(110),
        Decimal(150),
        "method",
        None,
    )
    [f] = budget_risk([b])
    assert f.kind == "risk" and f.confidence == "high" and "$30.00" in f.title
    assert budget_risk([BudgetRisk(**{**b.__dict__, "point": Decimal(90)})]) == []


# ---------------------------------------------------------------- end to end


async def _recs(c: httpx.AsyncClient, **params: str) -> dict[str, Any]:
    r = await c.get("/api/v1/recommendations", params=params)
    assert r.status_code == 200, r.text
    body: dict[str, Any] = r.json()
    return body


async def _audit(org: str, action: str) -> int:
    conn = await owner_conn()
    try:
        n: int = await conn.fetchval(
            "SELECT count(*) FROM audit_logs WHERE org_id = $1 AND action = $2",
            uuid.UUID(org),
            action,
        )
    finally:
        await conn.close()
    return n


async def _price(c: httpx.AsyncClient, model: str, i: str, o: str, **extra: Any) -> httpx.Response:
    return await c.post(
        "/api/v1/model-prices",
        json={
            "provider": "openai",
            "model": model,
            "input_per_m": i,
            "output_per_m": o,
            "source_url": "https://example.com/pricing",
            "checked_on": str(TODAY),
            **extra,
        },
    )


@requires_db
async def test_unused_seats_lifecycle_and_measured_realized_savings(
    login: LoginFn,
    github: FakeGitHub,  # noqa: F811
) -> None:
    owner, org, body = await _connect(login, "owner@opt.example")
    assert (await _sync(org, body["id"])).status == "succeeded"
    sub = await owner.post(
        "/api/v1/subscriptions",
        json={
            "name": "Copilot Business",
            "vendor": "GitHub",
            "unit_price": "19.00",
            "quantity": 4,
            "billing_period": "monthly",
            "start_date": str(TODAY - timedelta(days=90)),
            "integration_id": body["id"],
        },
    )
    assert sub.status_code == 201, sub.text

    recs = await _recs(owner)
    assert recs["evidence"] == "measured"
    [seats] = [r for r in recs["items"] if r["rule"] == "unused_seats"]
    # bob (45 days) and carol (never used, assigned 60 days ago); dave is new, alice active.
    assert seats["title"] == "Reclaim 2 unused GitHub Copilot · GitHub seats"
    assert seats["est_monthly_savings"] == "38.00" and seats["confidence"] == "high"
    assert {e["label"] for e in seats["evidence"]} == {"bob", "carol"}
    price = next(a for a in seats["assumptions"] if a["name"] == "Seat price per month")
    assert price == {
        "name": "Seat price per month",
        "value": "$19.00",
        "source": "Subscription “Copilot Business” (entered)",
    }
    assert seats["baseline_monthly_cost"] == "76.00" and seats["trackable"]
    assert recs["totals"]["open_savings"] == "38.00"
    assert recs["totals"]["open_savings_low"] == "0.00"

    # Reading again refreshes the finding without duplicating it.
    again = await _recs(owner)
    assert [r["id"] for r in again["items"]] == [r["id"] for r in recs["items"]]

    # Viewers see the recommendation but not the people; they cannot decide.
    viewer = await login("viewer@opt.example")
    await invite_and_join(owner, viewer, "viewer@opt.example", "viewer")
    viewer.headers["X-Org-Id"] = org
    seen = next(r for r in (await _recs(viewer))["items"] if r["id"] == seats["id"])
    assert seen["evidence"] == [] and seen["evidence_hidden"] == 2
    act = f"/api/v1/recommendations/{seats['id']}/actions"
    assert (await viewer.post(act, json={"action": "accept"})).status_code == 403

    # Lifecycle: invalid moves are refused, dismissing needs a reason, all of it audited.
    assert (await owner.post(act, json={"action": "mark_realized"})).status_code == 409
    assert (await owner.post(act, json={"action": "dismiss"})).status_code == 422
    accepted = await owner.post(act, json={"action": "accept"})
    assert accepted.status_code == 200 and accepted.json()["status"] == "accepted"
    assert accepted.json()["decided_by"] == "owner@opt.example"

    # The customer removes two seats (their own action, outside Cairn). Realized savings are
    # measured from the subscription afterwards, not copied from the estimate.
    terms = await owner.post(
        f"/api/v1/subscriptions/{sub.json()['id']}/terms",
        json={"effective_from": str(TODAY), "unit_price": "19.00", "quantity": 2},
    )
    assert terms.status_code == 200, terms.text
    after = next(r for r in (await _recs(owner))["items"] if r["id"] == seats["id"])
    assert after["current_monthly_cost"] == "38.00" and after["measured_change"] == "38.00"
    done = await owner.post(act, json={"action": "mark_realized"})
    assert done.json()["status"] == "realized"
    assert done.json()["realized_monthly_savings"] == "38.00"
    assert (await _recs(owner))["totals"]["realized_savings"] == "38.00"
    reopened = await owner.post(act, json={"action": "reopen"})
    assert (
        reopened.json()["status"] == "open" and reopened.json()["realized_monthly_savings"] is None
    )
    dismissed = await owner.post(
        act, json={"action": "dismiss", "reason": "Seats are for new hires"}
    )
    assert dismissed.json()["reason"] == "Seats are for new hires"
    for action in ("accepted", "realized", "reopened", "dismissed"):
        assert await _audit(org, f"recommendation.{action}") == 1

    # The status filter.
    assert [r["id"] for r in (await _recs(owner, status="dismissed"))["items"]] == [seats["id"]]


@requires_db
async def test_catalog_model_mix_idle_keys_budget_risk_and_lab(setup: Setup) -> None:  # noqa: F811
    owner, org = await synced(setup)
    settings = await owner.put(
        "/api/v1/optimization/settings",
        json={
            "unused_seat_days": 30,
            "idle_key_days": 30,
            "model_mix_min_usd": "0",
            "model_mix_min_pct": 30,
        },
    )
    assert settings.status_code == 200, settings.text
    assert await _audit(org, "optimization.settings_changed") == 1

    # The catalog: https only, no future dates, one price per model (any case), audited.
    assert (await _price(owner, "o3", "2", "8", source_url="http://x.example")).status_code == 422
    future = str(TODAY + timedelta(days=1))
    assert (await _price(owner, "o3", "2", "8", checked_on=future)).status_code == 422
    o3 = await _price(owner, "o3", "10", "40")
    assert o3.status_code == 201, o3.text
    assert o3.json()["input_per_m"] == "$10.00" and o3.json()["age_days"] == 0
    assert (await _price(owner, "O3", "1", "1")).status_code == 409
    mini = await _price(owner, "o4-mini", "1.1", "4.4")
    assert mini.json()["input_per_m"] == "$1.10"
    assert await _audit(org, "model_price.created") == 2

    # An old key with no usage, and a budget that will be exceeded.
    conn = await owner_conn()
    try:
        integration = await conn.fetchval(
            "SELECT id FROM integrations WHERE org_id = $1", uuid.UUID(org)
        )
        old = datetime.now(UTC) - timedelta(days=90)
        await conn.execute(
            "INSERT INTO external_entities (id, org_id, integration_id, kind, external_id, name,"
            " status, discovered, last_seen_at, created_at)"
            " VALUES ($1, $2, $3, 'api_key', 'key_old', 'old test key', 'active', false, now(),"
            " $4)",
            uuid.uuid4(),
            uuid.UUID(org),
            integration,
            old,
        )
    finally:
        await conn.close()
    await owner.post("/api/v1/budgets", json={"name": "Org", "scope_type": "org", "amount": "1"})

    recs = await _recs(owner)
    by_rule = {r["rule"]: r for r in recs["items"]}
    mix = by_rule["model_mix"]
    assert mix["title"] == "Evaluate o4-mini for usage with no project (now o3)"
    assert mix["confidence"] == "medium"  # both prices from the catalog
    assert Decimal(mix["est_monthly_savings"]) > 0
    sources = {a["name"]: a["source"] for a in mix["assumptions"]}
    assert sources["o4-mini price, input"].startswith("Price catalog (entered; https://example.com")
    assert sources["Quality"] == "Evaluate on your own tasks before switching"
    keys = by_rule["idle_keys"]
    assert keys["kind"] == "hygiene" and keys["est_monthly_savings"] is None
    assert [e["label"] for e in keys["evidence"]] == ["old test key"]
    risk = by_rule["budget_risk"]
    assert risk["kind"] == "risk" and "Org is forecast to exceed" in risk["title"]
    assert "unused_seats" not in by_rule  # no seat tool connected: nothing invented
    assert (await _recs(owner, rule="idle_keys"))["items"] == [keys]

    # Removing the candidate's price: the finding no longer applies, its decision is kept.
    act = f"/api/v1/recommendations/{mix['id']}/actions"
    await owner.post(act, json={"action": "accept"})
    assert (await owner.delete(f"/api/v1/model-prices/{mini.json()['id']}")).status_code == 204
    gone = next(r for r in (await _recs(owner))["items"] if r["id"] == mix["id"])
    assert gone["still_applies"] is False and gone["status"] == "accepted"

    # The lab: measured cost next to the catalog, quality and latency not invented.
    lab = (await owner.get("/api/v1/optimization/models")).json()
    rows = {r["model"]: r for r in lab["rows"]}
    assert rows["o3"]["in_use"] and rows["o3"]["catalog"]["model"] == "o3"
    assert rows["o3"]["catalog_cost"] is not None and rows["o3"]["measured_cost"] is not None
    assert rows["gpt-4o"]["catalog"] is None and rows["gpt-4o"]["measured_per_m"]
    assert lab["quality"].startswith("Not measured")


@requires_db
async def test_roles_team_leads_and_validation(setup: Setup, login: LoginFn) -> None:  # noqa: F811
    owner, org = await synced(setup)
    team = (await owner.post("/api/v1/teams", json={"name": "Alpha"})).json()["id"]
    await owner.post(
        "/api/v1/budgets",
        json={"name": "Alpha budget", "scope_type": "team", "scope_ref": team, "amount": "1"},
    )
    await owner.post("/api/v1/budgets", json={"name": "Org", "scope_type": "org", "amount": "1"})
    finance = await login("finance@opt.example")
    await invite_and_join(owner, finance, "finance@opt.example", "finance")
    finance.headers["X-Org-Id"] = org
    assert (await _price(finance, "o3", "10", "40")).status_code == 201  # finance manages money
    lead = await login("lead@opt.example")
    await invite_and_join(owner, lead, "lead@opt.example", "team_lead")
    lead.headers["X-Org-Id"] = org
    lead_id = (await owner.get("/api/v1/control/access")).json()["team_leads"][0]["user_id"]
    await owner.put(f"/api/v1/control/team-scopes/{lead_id}", json={"team_ids": [team]})

    owner_titles = {r["title"] for r in (await _recs(owner))["items"]}
    lead_titles = {r["title"] for r in (await _recs(lead))["items"]}
    assert any(t.startswith("Org is forecast") for t in owner_titles)
    assert lead_titles == {t for t in owner_titles if t.startswith("Alpha budget")}
    assert (await _price(lead, "o4-mini", "1", "4")).status_code == 403
    bad = await owner.put(
        "/api/v1/optimization/settings",
        json={
            "unused_seat_days": 3,
            "idle_key_days": 30,
            "model_mix_min_usd": "0",
            "model_mix_min_pct": 30,
        },
    )
    assert bad.status_code == 422
    other = await login("other@opt.example")
    await create_org(other, "Other Co")
    first = (await _recs(owner))["items"][0]["id"]
    assert (await other.get(f"/api/v1/recommendations/{first}")).status_code == 404


@requires_db
async def test_demo_recommendations_are_labelled(login: LoginFn) -> None:
    owner = await login("owner@demo-opt.example")
    demo = (await owner.post("/api/v1/orgs/demo")).json()
    owner.headers["X-Org-Id"] = demo["id"]
    recs = await _recs(owner)
    assert recs["evidence"] == "demo"
    seats = next(r for r in recs["items"] if r["rule"] == "unused_seats")
    assert seats["title"].startswith("Reclaim") and "(demo)" in seats["title"]
    price = next(a for a in seats["assumptions"] if a["name"] == "Seat price per month")
    assert "demo data" in price["source"]
    lab = (await owner.get("/api/v1/optimization/models")).json()
    assert lab["evidence"] == "demo" and lab["rows"]
    assert all(r["catalog"] is None for r in lab["rows"])  # Cairn ships no prices


@requires_db
async def test_rls_isolates_optimization_tables(setup: Setup, login: LoginFn) -> None:  # noqa: F811
    owner, org = await synced(setup)
    await _price(owner, "o3", "10", "40")
    await owner.post("/api/v1/budgets", json={"name": "Org", "scope_type": "org", "amount": "1"})
    await _recs(owner)
    other = await login("rls@opt.example")
    other_org = await create_org(other, "Elsewhere")
    conn = await app_conn()
    try:
        for table in OPT_TABLES:
            assert await conn.fetchval(f"SELECT count(*) FROM {table}") == 0, table
        await conn.execute("SELECT set_config('app.current_org', $1, false)", other_org)
        for table in OPT_TABLES:
            assert await conn.fetchval(f"SELECT count(*) FROM {table}") == 0, table
        await conn.execute("SELECT set_config('app.current_org', $1, false)", org)
        assert await conn.fetchval("SELECT count(*) FROM model_prices") == 1
        assert await conn.fetchval("SELECT count(*) FROM recommendations") >= 1
    finally:
        await conn.close()
