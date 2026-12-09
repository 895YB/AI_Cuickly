from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest

from app.insights.overview import demo_overview
from tests.conftest import LoginFn, create_org, invite_and_join, requires_db

TODAY = date(2026, 12, 9)
NOW = datetime(2026, 12, 9, 15, 0, tzinfo=UTC)


def test_demo_overview_is_deterministic_and_consistent() -> None:
    a = demo_overview("seed", TODAY - timedelta(29), TODAY, TODAY, NOW)
    b = demo_overview("seed", TODAY - timedelta(29), TODAY, TODAY, NOW)
    assert a == b
    assert a.evidence == "demo" and a.currency == "USD"
    assert len(a.daily) == 30
    # The daily series adds up to the period total.
    daily_sum = sum(Decimal(v) for p in a.daily for v in p.by_provider.values())
    assert a.totals is not None and daily_sum == Decimal(a.totals["current"])
    # The explanation's effects add up exactly to the change.
    e = a.explanation
    assert e is not None
    effects = sum(Decimal(x) for x in (e.volume, e.mix, e.price, e.new))
    assert effects == Decimal(e.current) - Decimal(e.previous)
    # The model launched 18 days ago shows up as a "new" effect; the price cut as a price effect.
    assert Decimal(e.new) > 0 and Decimal(e.price) < 0
    assert e.sentence.startswith("Spend ")
    # Attribution splits the total exactly.
    assert a.attribution is not None
    assert Decimal(a.attribution.attributed) + Decimal(a.attribution.unattributed) == Decimal(
        a.totals["current"]
    )
    assert a.forecast is not None
    f = a.forecast
    assert Decimal(f.low) <= Decimal(f.projected) <= Decimal(f.high)
    assert Decimal(f.month_to_date) <= Decimal(f.projected)


def test_different_orgs_get_different_demo_numbers() -> None:
    a = demo_overview("org-1", TODAY - timedelta(6), TODAY, TODAY, NOW)
    b = demo_overview("org-2", TODAY - timedelta(6), TODAY, TODAY, NOW)
    assert a.totals != b.totals


def test_money_is_serialized_as_strings() -> None:
    body = demo_overview("seed", TODAY - timedelta(6), TODAY, TODAY, NOW).model_dump(mode="json")
    assert isinstance(body["totals"]["current"], str)
    assert all(isinstance(v, str) for v in body["daily"][0]["by_provider"].values())


def _range(days: int = 30) -> dict[str, str]:
    end = datetime.now(UTC).date()
    return {"start": (end - timedelta(days - 1)).isoformat(), "end": end.isoformat()}


@requires_db
async def test_real_org_gets_no_invented_data(login: LoginFn) -> None:
    owner = await login("owner@real.example")
    await create_org(owner, "Real Co")
    body = (await owner.get("/api/v1/overview", params=_range())).json()
    assert body["evidence"] == "none"
    assert body["totals"] is None and body["daily"] == [] and body["explanation"] is None


@requires_db
async def test_demo_org_flow(login: LoginFn) -> None:
    owner = await login("owner@demo.example")
    first = await owner.post("/api/v1/orgs/demo")
    assert first.status_code == 201 and first.json()["is_demo"] is True
    again = await owner.post("/api/v1/orgs/demo")
    assert again.status_code == 200 and again.json()["id"] == first.json()["id"]

    owner.headers["X-Org-Id"] = first.json()["id"]
    body = (await owner.get("/api/v1/overview", params=_range())).json()
    assert body["evidence"] == "demo" and len(body["daily"]) == 30

    me = (await owner.get("/api/v1/me")).json()
    assert me["memberships"][0]["is_demo"] is True
    audit = (await owner.get("/api/v1/audit-logs")).json()["items"]
    assert audit[0]["action"] == "org.created" and audit[0]["after"]["is_demo"] is True


@requires_db
async def test_viewers_can_read_the_overview(login: LoginFn) -> None:
    owner = await login("owner@v.example")
    await create_org(owner, "V Co")
    viewer = await login("viewer@v.example")
    await invite_and_join(owner, viewer, "viewer@v.example", "viewer")
    assert (await viewer.get("/api/v1/overview", params=_range())).status_code == 200


@requires_db
@pytest.mark.parametrize(
    ("params", "detail"),
    [
        ({"start": "2026-02-10", "end": "2026-02-01"}, "end must be on or after start."),
        ({"start": "2024-01-01", "end": "2025-06-01"}, "The range can be at most 366 days."),
        ({"start": "2999-01-01", "end": "2999-01-02"}, "The range starts in the future."),
    ],
)
async def test_overview_validates_ranges(
    login: LoginFn, params: dict[str, str], detail: str
) -> None:
    owner = await login("owner@r.example")
    await create_org(owner, "R Co")
    response = await owner.get("/api/v1/overview", params=params)
    assert response.status_code == 400 and response.json()["detail"] == detail


@requires_db
async def test_overview_requires_dates(login: LoginFn) -> None:
    owner = await login("owner@q.example")
    await create_org(owner, "Q Co")
    assert (await owner.get("/api/v1/overview")).status_code == 422


@requires_db
async def test_another_users_demo_org_is_not_reused(login: LoginFn) -> None:
    alice = await login("alice@d.example")
    bob = await login("bob@d.example")
    a = (await alice.post("/api/v1/orgs/demo")).json()["id"]
    b = (await bob.post("/api/v1/orgs/demo")).json()["id"]
    assert a != b
    bob.headers["X-Org-Id"] = a
    assert (await bob.get("/api/v1/overview", params=_range())).status_code == 403
