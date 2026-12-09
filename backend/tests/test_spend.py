"""Cost workspace end to end: explorer, explanation, forecast, anomalies, export, budgets,
alerts and subscriptions, on measured (synced) data and on the demo workspace."""

import csv
import io
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

import httpx
import pytest

from app.core import email as email_mod
from app.spend import alerts as alerts_mod
from tests.conftest import LoginFn, app_conn, create_org, invite_and_join, owner_conn, requires_db
from tests.fakes import OPENAI_DAILY_TOTAL
from tests.test_integrations import Setup, fakes, queued, run, setup  # noqa: F401

pytestmark = [pytest.mark.integration, requires_db]
TODAY = datetime.now(UTC).date()
WINDOW = {"start": str(TODAY - timedelta(days=9)), "end": str(TODAY)}
TEN_DAYS = (OPENAI_DAILY_TOTAL * 10).quantize(Decimal("0.01"))
SPEND_TABLES = (
    "budgets",
    "alert_events",
    "anomaly_reviews",
    "spend_settings",
    "subscriptions",
    "subscription_terms",
)


async def synced(setup: Setup) -> tuple[httpx.AsyncClient, str]:  # noqa: F811
    owner, org, body = await setup()
    result = await run(org, body["id"])
    assert result.status == "succeeded", result.error_message
    return owner, org


async def evaluate(org: str) -> list[Any]:
    from app.core.db import get_sessionmaker

    async with get_sessionmaker()() as session:
        return await alerts_mod.evaluate(session, uuid.UUID(org), TODAY)


async def test_breakdown_timeseries_and_summary_match_the_synced_facts(setup: Setup) -> None:  # noqa: F811
    owner, _ = await synced(setup)
    rows = await owner.get("/api/v1/spend/breakdown", params={**WINDOW, "group_by": "model"})
    body = rows.json()
    assert body["evidence"] == "measured" and Decimal(body["total"]) == TEN_DAYS
    for row in body["rows"]:
        assert sum(Decimal(v) for v in row["split"].values()) == Decimal(row["cost"])
    split = (
        await owner.get("/api/v1/spend/breakdown", params={**WINDOW, "group_by": "token_type"})
    ).json()
    by_type = {r["key"]: Decimal(r["cost"]) for r in split["rows"]}
    assert by_type == {
        "input": Decimal("11.05"),
        "output": Decimal("2.00"),
        "other": Decimal("3.00"),
    }
    series = (
        await owner.get(
            "/api/v1/spend/timeseries", params={**WINDOW, "group_by": "provider", "interval": "day"}
        )
    ).json()
    # Each point is rounded to cents for display ($1.605 a day shows as $1.60).
    cells = [Decimal(v) for p in series["points"] for v in p["values"].values()]
    assert abs(sum(cells) - TEN_DAYS) <= Decimal("0.005") * len(cells)
    summary = (await owner.get("/api/v1/spend/summary", params=WINDOW)).json()
    assert Decimal(summary["total"]) == TEN_DAYS and summary["subscriptions"] == "0.00"
    assert summary["currency"] == "USD" and summary["forecast"]["evidence"] == "estimated"
    filtered = (
        await owner.get(
            "/api/v1/spend/breakdown",
            params={**WINDOW, "group_by": "model", "provider": "anthropic"},
        )
    ).json()
    assert filtered["rows"] == [] and filtered["total"] == "0.00"


async def test_explanation_effects_sum_exactly_to_the_change(setup: Setup) -> None:  # noqa: F811
    owner, _ = await synced(setup)
    for params in (
        WINDOW,
        {"start": str(TODAY - timedelta(days=4)), "end": str(TODAY)},
        {
            **WINDOW,
            "base_start": str(TODAY - timedelta(days=9)),
            "base_end": str(TODAY - timedelta(days=5)),
        },
    ):
        e = (await owner.get("/api/v1/spend/explain", params=params)).json()
        effects = sum(Decimal(v) for v in e["effects"].values())
        assert Decimal(e["previous"]) + effects == Decimal(e["current"]), e
        assert Decimal(e["change"]) == Decimal(e["current"]) - Decimal(e["previous"])
        assert e["sentence"] and "₹" not in e["sentence"]
        assert Decimal(e["change"]) == 0 or "$" in e["sentence"]
    half = await owner.get(
        "/api/v1/spend/explain",
        params={"start": str(TODAY), "end": str(TODAY), "base_start": str(TODAY)},
    )
    assert half.status_code == 400


async def test_forecast_reports_its_method_and_band(setup: Setup) -> None:  # noqa: F811
    owner, _ = await synced(setup)
    f = (await owner.get("/api/v1/spend/forecast")).json()
    assert f["evidence"] == "estimated"
    assert Decimal(f["low"]) <= Decimal(f["point"]) <= Decimal(f["high"])
    assert Decimal(f["point"]) >= Decimal(f["actual"])
    # Ten days of history is too short to backtest: the band says so instead of guessing.
    assert f["band"] in ("fallback", "none") and f["method"]
    quarter = (await owner.get("/api/v1/spend/forecast", params={"period": "quarter"})).json()
    assert quarter["period_start"] <= str(TODAY) <= quarter["period_end"]


async def test_export_is_csv_in_usd_and_audited(setup: Setup) -> None:  # noqa: F811
    owner, org = await synced(setup)
    response = await owner.get("/api/v1/spend/export.csv", params={**WINDOW, "group_by": "model"})
    assert response.status_code == 200 and response.headers["content-type"].startswith("text/csv")
    rows = list(csv.DictReader(io.StringIO(response.text)))
    assert sum(Decimal(r["cost_usd"]) for r in rows) == TEN_DAYS
    assert all(r["evidence"] == "measured" for r in rows)
    assert {"input_usd", "output_usd", "cache_read_usd"} <= set(rows[0])
    conn = await owner_conn()
    try:
        actions = await conn.fetchval(
            "SELECT count(*) FROM audit_logs WHERE org_id = $1 AND action = 'spend.exported'",
            uuid.UUID(org),
        )
    finally:
        await conn.close()
    assert actions == 1


async def test_anomaly_review_and_settings(setup: Setup, login: LoginFn) -> None:  # noqa: F811
    owner, org = await synced(setup)
    found = (await owner.get("/api/v1/spend/anomalies", params=WINDOW)).json()
    assert found["items"] == []  # flat synthetic usage, and too little history
    assert found["thresholds"] == {"z": "3.5", "min_usd": "50.00", "min_pct": "10"}
    review = {
        "dimension": "model",
        "key": "gpt-4o",
        "day": str(TODAY - timedelta(days=1)),
        "status": "dismissed",
        "reason": "Planned load test",
    }
    assert (await owner.put("/api/v1/spend/anomalies/review", json=review)).status_code == 204
    assert (
        await owner.put("/api/v1/spend/anomalies/review", json={**review, "status": "open"})
    ).status_code == 204
    settings = await owner.put(
        "/api/v1/spend/settings",
        json={"anomaly_z": "4", "anomaly_min_usd": "25", "anomaly_min_pct": "15"},
    )
    assert settings.json() == {
        "anomaly_z": "4",
        "anomaly_min_usd": "25.00",
        "anomaly_min_pct": "15",
    }
    assert (await owner.get("/api/v1/spend/settings")).json() == settings.json()
    assert (
        await owner.put(
            "/api/v1/spend/settings",
            json={"anomaly_z": "1", "anomaly_min_usd": "25", "anomaly_min_pct": "15"},
        )
    ).status_code == 422

    viewer = await login("viewer@spend.example")
    await invite_and_join(owner, viewer, "viewer@spend.example", "viewer")
    viewer.headers["X-Org-Id"] = org
    assert (await viewer.get("/api/v1/spend/anomalies", params=WINDOW)).status_code == 200
    assert (await viewer.put("/api/v1/spend/anomalies/review", json=review)).status_code == 403
    assert (
        await viewer.post("/api/v1/budgets", json={"name": "x", "scope_type": "org", "amount": "1"})
    ).status_code == 403


async def test_budgets_alerts_dedup_and_email(
    setup: Setup,  # noqa: F811
    login: LoginFn,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner, org = await synced(setup)
    sent: list[tuple[list[str], str]] = []

    async def fake_send(recipients: list[str], subject: str, body: str) -> str:
        sent.append((recipients, subject))
        assert "₹" not in body and "$" in body
        return "sent"

    monkeypatch.setattr(alerts_mod, "send_email", fake_send)
    finance = await login("fin@spend.example")
    await invite_and_join(owner, finance, "fin@spend.example", "finance")
    finance.headers["X-Org-Id"] = org

    created = await finance.post(
        "/api/v1/budgets",
        json={"name": "All AI", "scope_type": "org", "amount": "1.00", "thresholds": [100, 50, 50]},
    )
    assert created.status_code == 201, created.text
    budget = created.json()
    assert budget["thresholds"] == [50, 100] and budget["scope_label"] == "Whole organization"
    project = (await owner.post("/api/v1/projects", json={"name": "Support"})).json()
    scoped = await owner.post(
        "/api/v1/budgets",
        json={
            "name": "Support",
            "scope_type": "project",
            "scope_ref": project["id"],
            "amount": "500",
        },
    )
    assert scoped.json()["scope_label"] == "Project: Support"
    assert (
        await owner.post(
            "/api/v1/budgets",
            json={
                "name": "Bad",
                "scope_type": "project",
                "scope_ref": str(uuid.uuid4()),
                "amount": "5",
            },
        )
    ).status_code == 404
    assert (
        await owner.post(
            "/api/v1/budgets", json={"name": "No scope", "scope_type": "team", "amount": "5"}
        )
    ).status_code == 422

    status = budget["status"]
    month_has_data = Decimal(status["actual"]) > 0
    if month_has_data:
        assert status["state"] == "over" and status["crossed"] == [50, 100]

    first = await evaluate(org)
    again = await evaluate(org)
    assert again == []  # dedup: nothing fires twice
    alerts = (await owner.get("/api/v1/alerts")).json()
    assert alerts["open"] == len(first)
    if month_has_data:
        kinds = sorted(a["kind"] for a in alerts["items"])
        assert kinds.count("budget_threshold") == 2
        assert all(a["email_status"] == "sent" for a in alerts["items"])
        assert len(sent) == 1
        assert set(sent[0][0]) == {"fin@spend.example"} | {
            m["email"] for m in (await owner.get("/api/v1/members")).json() if m["role"] == "owner"
        }
        alert_id = alerts["items"][0]["id"]
        acked = await finance.post(f"/api/v1/alerts/{alert_id}/acknowledge")
        assert acked.json()["acknowledged_at"] is not None
        assert (await owner.get("/api/v1/alerts")).json()["open"] == len(first) - 1

    updated = await owner.put(
        f"/api/v1/budgets/{budget['id']}",
        json={"name": "All AI", "scope_type": "org", "amount": "100000", "thresholds": [80]},
    )
    assert updated.json()["status"]["state"] in ("ok", "at_risk", "warning")
    assert (await owner.delete(f"/api/v1/budgets/{budget['id']}")).status_code == 204
    assert len((await owner.get("/api/v1/budgets")).json()) == 1


async def test_email_without_smtp_is_reported_not_configured(db: None) -> None:
    assert await email_mod.send_email(["a@example.com"], "s", "b") == "not_configured"
    assert await email_mod.send_email([], "s", "b") in ("no_recipients", "not_configured")


async def test_subscriptions_amortize_into_every_view(setup: Setup) -> None:  # noqa: F811
    owner, _ = await synced(setup)
    start = TODAY - timedelta(days=60)
    created = await owner.post(
        "/api/v1/subscriptions",
        json={
            "name": "Team chat",
            "vendor": "Example vendor",
            "billing_period": "monthly",
            "unit_price": "30.00",
            "quantity": 10,
            "start_date": str(start),
        },
    )
    assert created.status_code == 201, created.text
    sub = created.json()
    assert sub["monthly_cost"] == "300.00" and sub["active"] and len(sub["terms"]) == 1
    duplicate = await owner.post(
        "/api/v1/subscriptions",
        json={
            "name": "TEAM CHAT",
            "vendor": "x",
            "unit_price": "1",
            "quantity": 1,
            "start_date": str(start),
        },
    )
    assert duplicate.status_code == 409

    summary = (await owner.get("/api/v1/spend/summary", params=WINDOW)).json()
    subs = Decimal(summary["subscriptions"])
    # $300 a month spread per day: ten days is about $100, never the whole month at once.
    assert Decimal("90") < subs < Decimal("110")
    assert Decimal(summary["total"]) == TEN_DAYS + subs
    overview = (await owner.get("/api/v1/overview", params=WINDOW)).json()
    assert overview["totals"]["current"] == summary["total"]  # one ledger, one number
    assert overview["forecast"]["projected"] == summary["forecast"]["point"]
    assert "Subscriptions" in overview["providers"]
    by_source = (
        await owner.get("/api/v1/spend/breakdown", params={**WINDOW, "group_by": "source"})
    ).json()
    assert {r["key"]: Decimal(r["cost"]) for r in by_source["rows"]}["subscription"] == subs

    changed = await owner.post(
        f"/api/v1/subscriptions/{sub['id']}/terms",
        json={
            "effective_from": str(TODAY - timedelta(days=4)),
            "unit_price": "30.00",
            "quantity": 20,
        },
    )
    assert changed.json()["quantity"] == 20 and len(changed.json()["terms"]) == 2
    e = (
        await owner.get(
            "/api/v1/spend/explain",
            params={"start": str(TODAY - timedelta(days=4)), "end": str(TODAY)},
        )
    ).json()
    assert Decimal(e["effects"]["seats_count"]) > 0
    assert Decimal(e["previous"]) + sum(Decimal(v) for v in e["effects"].values()) == Decimal(
        e["current"]
    )
    assert (
        await owner.post(
            f"/api/v1/subscriptions/{sub['id']}/terms",
            json={
                "effective_from": str(start - timedelta(days=1)),
                "unit_price": "1",
                "quantity": 1,
            },
        )
    ).status_code == 422
    ended = await owner.put(
        f"/api/v1/subscriptions/{sub['id']}",
        json={
            "name": "Team chat",
            "vendor": "Example vendor",
            "end_date": str(TODAY - timedelta(days=1)),
        },
    )
    assert ended.json()["active"] is False
    assert (await owner.delete(f"/api/v1/subscriptions/{sub['id']}")).status_code == 204
    assert (await owner.get("/api/v1/subscriptions")).json() == []


async def test_subscription_csv_import_previews_then_applies_all_or_nothing(
    login: LoginFn,
) -> None:
    owner = await login("owner@subs.example")
    await create_org(owner, "Subs Co")
    await owner.post("/api/v1/teams", json={"name": "Platform"})

    def upload(text: str, apply: bool) -> Any:
        return owner.post(
            "/api/v1/subscriptions/import",
            params={"apply": str(apply).lower()},
            files={"file": ("subs.csv", text.encode(), "text/csv")},
        )

    bad = (
        "name,vendor,unit_price_usd,quantity,start_date,team\n"
        "Chat,Vendor A,₹500,5,2026-01-01,\n"
        "Code,Vendor B,19,abc,2026-01-01,\n"
        "Docs,Vendor C,10,2,2026/01/01,\n"
        "Notes,Vendor D,10,2,2026-01-01,Nobody\n"
    )
    result = (await upload(bad, True)).json()
    assert result["applied"] is False
    assert [(e["row"], e["field"]) for e in result["errors"]] == [
        (2, "unit_price_usd"),
        (3, "quantity"),
        (4, "start_date"),
        (5, "team"),
    ]
    assert (await owner.get("/api/v1/subscriptions")).json() == []

    good = (
        "name,vendor,unit_price_usd,quantity,start_date,billing_period,team,colour\n"
        "Chat,Vendor A,$30.00,5,2026-01-01,monthly,Platform,blue\n"
        "Code,Vendor B,228,10,2026-01-01,annual,,\n"
    )
    preview = (await upload(good, False)).json()
    assert preview == {
        "applied": False,
        "created": 2,
        "updated": 0,
        "errors": [],
        "warnings": ["Ignored unknown columns: colour"],
    }
    assert (await owner.get("/api/v1/subscriptions")).json() == []
    applied = (await upload(good, True)).json()
    assert applied["applied"] is True and applied["created"] == 2
    subs = {s["name"]: s for s in (await owner.get("/api/v1/subscriptions")).json()}
    assert subs["Chat"]["owner_label"] == "Team: Platform"
    assert subs["Code"]["monthly_cost"] == "190.00"  # $228 x 10 a year

    change = "name,vendor,unit_price_usd,quantity,start_date\nchat,Vendor A,30,8,2026-06-01\n"
    again = (await upload(change, True)).json()
    assert again["created"] == 0 and again["updated"] == 1
    chat = next(s for s in (await owner.get("/api/v1/subscriptions")).json() if s["name"] == "Chat")
    assert [t["quantity"] for t in chat["terms"]] == [5, 8]


async def test_demo_workspace_has_cost_data_and_never_alerts(login: LoginFn) -> None:
    owner = await login("owner@demo-spend.example")
    demo = (await owner.post("/api/v1/orgs/demo")).json()
    owner.headers["X-Org-Id"] = demo["id"]
    summary = (await owner.get("/api/v1/spend/summary", params=WINDOW)).json()
    assert summary["evidence"] == "demo" and Decimal(summary["total"]) > 0
    assert Decimal(summary["subscriptions"]) > 0
    e = (await owner.get("/api/v1/spend/explain", params=WINDOW)).json()
    assert Decimal(e["previous"]) + sum(Decimal(v) for v in e["effects"].values()) == Decimal(
        e["current"]
    )
    subs = (await owner.get("/api/v1/subscriptions")).json()
    assert subs and all(s["read_only"] and "(demo)" in s["name"] for s in subs)
    f = (await owner.get("/api/v1/spend/forecast")).json()
    assert f["band"] == "backtest" and f["backtest"]["mape_pct"] is not None
    await owner.post("/api/v1/budgets", json={"name": "Tiny", "scope_type": "org", "amount": "1"})
    assert await evaluate(demo["id"]) == []
    assert (await owner.get("/api/v1/alerts")).json() == {"open": 0, "items": []}


async def test_rls_isolates_spend_tables(setup: Setup, login: LoginFn) -> None:  # noqa: F811
    owner, org = await synced(setup)
    await owner.post("/api/v1/budgets", json={"name": "A", "scope_type": "org", "amount": "1"})
    await owner.post(
        "/api/v1/subscriptions",
        json={
            "name": "A sub",
            "vendor": "v",
            "unit_price": "1",
            "quantity": 1,
            "start_date": str(TODAY),
        },
    )
    await owner.put(
        "/api/v1/spend/settings",
        json={"anomaly_z": "4", "anomaly_min_usd": "1", "anomaly_min_pct": "1"},
    )
    await evaluate(org)
    other = await login("other@spend.example")
    other_org = await create_org(other, "Other Co")
    assert (await other.get("/api/v1/budgets")).json() == []
    assert (await other.get("/api/v1/subscriptions")).json() == []
    assert (await other.get("/api/v1/alerts")).json()["open"] == 0
    budget_id = (await owner.get("/api/v1/budgets")).json()[0]["id"]
    assert (await other.delete(f"/api/v1/budgets/{budget_id}")).status_code == 404

    conn = await app_conn()
    try:
        for table in SPEND_TABLES:
            assert await conn.fetchval(f"SELECT count(*) FROM {table}") == 0, table  # no context
        await conn.execute("SELECT set_config('app.current_org', $1, false)", other_org)
        for table in SPEND_TABLES:
            assert await conn.fetchval(f"SELECT count(*) FROM {table}") == 0, table
        await conn.execute("SELECT set_config('app.current_org', $1, false)", org)
        assert await conn.fetchval("SELECT count(*) FROM budgets") == 1
        assert await conn.fetchval("SELECT count(*) FROM subscription_terms") == 1
    finally:
        await conn.close()
