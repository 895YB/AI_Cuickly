"""ROI (thin): measured unit costs, versioned assumptions, and the estimated value.

Gate: measured and estimated figures are separated everywhere. Unit metrics are never
labelled estimated and carry no assumption; the estimate is always labelled estimated and
names the source (measured, assumed, entered) of every input.
"""

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

import asyncpg
import pytest

from app.roi.service import Assumptions, SeatTool, estimate_tool
from tests.conftest import LoginFn, app_conn, create_org, invite_and_join, owner_conn, requires_db
from tests.test_adoption import _connect, _sync, github  # noqa: F401
from tests.test_integrations import Setup, fakes, queued, run, setup  # noqa: F401
from tests.test_spend import synced

TODAY = datetime.now(UTC).date()
WINDOW = {"start": str(TODAY - timedelta(days=9)), "end": str(TODAY)}
ESTIMATE_KEYS = {"value", "hours_saved", "net", "break_even_minutes", "assumptions"}


def _keys(obj: Any) -> set[str]:
    if isinstance(obj, dict):
        return set(obj) | {k for v in obj.values() for k in _keys(v)}
    if isinstance(obj, list):
        return {k for v in obj for k in _keys(v)}
    return set()


# ---------- pure


def test_estimate_and_break_even_are_consistent() -> None:
    tool = SeatTool("Tool", None, seats=10, active_users=8, active_user_days=120, cost=Decimal(190))
    e = estimate_tool(tool, Assumptions(Decimal(15), Decimal("60.00"), 1))
    assert e.hours_saved == Decimal("30.0") and e.value == Decimal("1800.00")
    assert e.net == Decimal("1610.00")
    # At the break-even minutes, the estimated value equals the cost.
    assert e.break_even_minutes == Decimal("1.6")  # 190 / (120 x 60 / 60)
    at_break_even = estimate_tool(tool, Assumptions(Decimal(190) / 120, Decimal("60.00"), 1))
    assert at_break_even.value == Decimal("190.00")
    assert tool.per_seat == Decimal(19) and tool.per_active_user == Decimal("23.75")
    unpriced = SeatTool("Tool", None, seats=3, active_users=0, active_user_days=0, cost=None)
    e = estimate_tool(unpriced, Assumptions(Decimal(15), Decimal(60), 1))
    assert e.value == Decimal("0.00") and e.net is None and e.break_even_minutes is None
    assert unpriced.per_seat is None and unpriced.per_active_user is None


# ---------- end to end


@pytest.mark.integration
@requires_db
async def test_unit_metrics_are_measured_and_there_is_no_estimate_without_assumptions(
    setup: Setup,  # noqa: F811
) -> None:
    owner, _ = await synced(setup)
    m = (await owner.get("/api/v1/roi/unit-metrics", params=WINDOW)).json()
    assert m["evidence"] == "measured" and m["currency"] == "USD"
    assert not _keys(m) & ESTIMATE_KEYS
    total = m["all_usage"]
    # Token-priced cost only: input + output from the fake's ten days (the $3.00 of
    # "other" line items is not per-token and is left out).
    assert Decimal(total["token_cost"]) == Decimal("13.05") and total["tokens"] > 0
    expected = Decimal("13.05") / total["tokens"] * 1_000_000
    assert abs(Decimal(total["per_million"]) - expected) < Decimal("0.01")
    assert sum(Decimal(r["token_cost"]) for r in m["tokens"]) == Decimal("13.05")
    assert m["tools"] == []
    split = (
        await owner.get("/api/v1/roi/unit-metrics", params={**WINDOW, "group_by": "token_type"})
    ).json()
    assert {r["key"] for r in split["tokens"]} <= {"input", "output", "cache_read", "cache_write"}
    assert (
        await owner.get("/api/v1/roi/unit-metrics", params={**WINDOW, "group_by": "api_key"})
    ).status_code == 422

    e = (await owner.get("/api/v1/roi/estimate", params=WINDOW)).json()
    assert e["evidence"] == "estimated" and e["assumptions"] is None
    assert e["tools"] == [] and e["total_value"] is None
    a = (await owner.get("/api/v1/roi/assumptions")).json()
    assert a == {"current": None, "history": []}  # no defaults for a real organization


@pytest.mark.integration
@requires_db
async def test_assumptions_are_versioned_audited_and_need_spend_write(
    setup: Setup,  # noqa: F811
    login: LoginFn,
) -> None:
    owner, org = await synced(setup)
    body = {"minutes_saved_per_active_day": "20", "loaded_hourly_cost_usd": "85.50"}
    first = await owner.put("/api/v1/roi/assumptions", json={**body, "note": "  Survey, Q3 "})
    assert first.status_code == 200, first.text
    assert first.json()["version"] == 1 and first.json()["note"] == "Survey, Q3"
    second = (
        await owner.put("/api/v1/roi/assumptions", json={**body, "loaded_hourly_cost_usd": "90"})
    ).json()
    assert second["version"] == 2 and second["loaded_hourly_cost_usd"] == "90.00"
    assert second["minutes_saved_per_active_day"] == "20.0" and second["example"] is False
    history = (await owner.get("/api/v1/roi/assumptions")).json()
    assert history["current"]["version"] == 2
    assert [h["version"] for h in history["history"]] == [2, 1]
    assert history["history"][1]["loaded_hourly_cost_usd"] == "85.50"  # kept, not rewritten
    for bad in (
        {**body, "minutes_saved_per_active_day": "481"},
        {**body, "minutes_saved_per_active_day": "-1"},
        {**body, "loaded_hourly_cost_usd": "0"},
        {**body, "loaded_hourly_cost_usd": "12.345"},
    ):
        assert (await owner.put("/api/v1/roi/assumptions", json=bad)).status_code == 422

    viewer = await login("viewer@roi.example")
    await invite_and_join(owner, viewer, "viewer@roi.example", "viewer")
    viewer.headers["X-Org-Id"] = org
    assert (await viewer.get("/api/v1/roi/assumptions")).status_code == 200
    assert (await viewer.get("/api/v1/roi/estimate", params=WINDOW)).status_code == 200
    assert (await viewer.put("/api/v1/roi/assumptions", json=body)).status_code == 403

    conn = await owner_conn()
    try:
        logged = await conn.fetchval(
            "SELECT count(*) FROM audit_logs WHERE org_id = $1 AND "
            "action = 'roi.assumptions_changed'",
            uuid.UUID(org),
        )
    finally:
        await conn.close()
    assert logged == 2

    # Append-only for the application role: history can be read and added to, never rewritten.
    conn = await app_conn()
    try:
        await conn.execute("SELECT set_config('app.current_org', $1, false)", org)
        assert await conn.fetchval("SELECT count(*) FROM roi_assumptions") == 2
        with pytest.raises(asyncpg.InsufficientPrivilegeError):
            await conn.execute("UPDATE roi_assumptions SET loaded_hourly_cost_usd = 1")
        with pytest.raises(asyncpg.InsufficientPrivilegeError):
            await conn.execute("DELETE FROM roi_assumptions")
        await conn.execute("SELECT set_config('app.current_org', $1, false)", str(uuid.uuid4()))
        assert await conn.fetchval("SELECT count(*) FROM roi_assumptions") == 0
    finally:
        await conn.close()
    other = await login("other@roi.example")
    await create_org(other, "Other ROI Co")
    assert (await other.get("/api/v1/roi/assumptions")).json()["history"] == []


@pytest.mark.integration
@requires_db
async def test_copilot_estimate_names_the_source_of_every_input(
    login: LoginFn,
    github: Any,  # noqa: F811
) -> None:
    owner, _, integration = await _connect(login, "owner@roi-copilot.example")
    org = owner.headers["X-Org-Id"]
    result = await _sync(org, integration["id"])
    assert result.status == "succeeded", result.error_message
    window = {"start": str(TODAY - timedelta(days=6)), "end": str(TODAY)}

    # Synced seats and activity, but no price entered yet: cost is unknown, not zero.
    tool = (await owner.get("/api/v1/roi/unit-metrics", params=window)).json()["tools"][0]
    assert tool["seats"] == 4 and tool["active_users"] == 1
    assert tool["cost"] is None and tool["per_seat"] is None and tool["subscriptions"] == []

    created = await owner.post(
        "/api/v1/subscriptions",
        json={
            "name": "Copilot Business",
            "vendor": "GitHub",
            "billing_period": "monthly",
            "unit_price": "19.00",
            "quantity": 4,
            "start_date": str(TODAY - timedelta(days=90)),
            "integration_id": integration["id"],
        },
    )
    assert created.status_code == 201, created.text
    m = (await owner.get("/api/v1/roi/unit-metrics", params=window)).json()
    tool = m["tools"][0]
    assert tool["subscriptions"] == ["Copilot Business"] and Decimal(tool["cost"]) > 0
    cost = Decimal(tool["cost"])
    assert Decimal(tool["per_active_user"]) == cost  # one active user
    assert not _keys(m) & ESTIMATE_KEYS

    await owner.put(
        "/api/v1/roi/assumptions",
        json={"minutes_saved_per_active_day": "20", "loaded_hourly_cost_usd": "60"},
    )
    e = (await owner.get("/api/v1/roi/estimate", params=window)).json()
    assert e["evidence"] == "estimated" and e["data"] == "measured" and e["currency"] == "USD"
    assert e["assumptions"]["version"] == 1 and "minutes saved" in e["formula"]
    t = e["tools"][0]
    sources = {i["name"]: i["source"] for i in t["inputs"]}
    assert sources == {
        "Active user-days": "measured",
        "Minutes saved per active day": "assumed",
        "Loaded hourly cost": "assumed",
        "Tool cost": "entered",
    }
    days = tool["active_user_days"]
    assert days >= 1 and Decimal(t["value"]) == Decimal(days) * 20  # 20 min x $60/h = $20
    assert Decimal(t["net"]) == Decimal(t["value"]) - cost
    assert Decimal(t["break_even_minutes"]) == (cost / days).quantize(Decimal("0.1"))
    assert e["total_value"] == t["value"] and e["total_cost"] == tool["cost"]


@pytest.mark.integration
@requires_db
async def test_demo_uses_labelled_example_assumptions(login: LoginFn) -> None:
    owner = await login("owner@demo-roi.example")
    demo = (await owner.post("/api/v1/orgs/demo")).json()
    owner.headers["X-Org-Id"] = demo["id"]
    m = (await owner.get("/api/v1/roi/unit-metrics", params=WINDOW)).json()
    assert m["evidence"] == "demo" and Decimal(m["all_usage"]["per_million"]) > 0
    assert m["tools"][0]["name"].endswith("(demo)") and Decimal(m["tools"][0]["cost"]) > 0
    a = (await owner.get("/api/v1/roi/assumptions")).json()
    assert a["current"]["example"] is True and a["current"]["version"] is None
    assert "not a benchmark" in a["current"]["note"] and a["history"] == []
    e = (await owner.get("/api/v1/roi/estimate", params=WINDOW)).json()
    assert e["evidence"] == "estimated" and e["data"] == "demo"
    assert Decimal(e["total_value"]) > 0 and e["assumptions"]["example"] is True
    await owner.put(
        "/api/v1/roi/assumptions",
        json={"minutes_saved_per_active_day": "5", "loaded_hourly_cost_usd": "40"},
    )
    e2 = (await owner.get("/api/v1/roi/estimate", params=WINDOW)).json()
    assert e2["assumptions"]["version"] == 1 and e2["assumptions"]["example"] is False
    assert Decimal(e2["total_value"]) < Decimal(e["total_value"])
