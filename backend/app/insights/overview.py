"""Executive Overview: builds the Overview payload.

Phase 4 serves demo organizations only. Real organizations get `evidence: "none"` until
connectors deliver measured data in Phase 5; nothing is ever invented for them.
"""

from __future__ import annotations

import statistics
from collections import defaultdict
from datetime import UTC, date, datetime, timedelta
from decimal import ROUND_HALF_EVEN, Decimal

from pydantic import BaseModel

from app.insights import demo_data as demo
from app.insights.explain import ModelPeriod, explain

CENT = Decimal("0.01")


def _usd(value: Decimal) -> str:
    return format(value.quantize(CENT, rounding=ROUND_HALF_EVEN), "f")


def _fmt(value: Decimal) -> str:
    sign = "-" if value < 0 else ""
    return f"{sign}${abs(value):,.2f}"


class DailyPoint(BaseModel):
    date: date
    by_provider: dict[str, str]


class Forecast(BaseModel):
    month: str
    month_to_date: str
    projected: str
    low: str
    high: str
    method: str
    band: str | None = None  # backtest | fallback | none
    mape_pct: str | None = None


class Budget(BaseModel):
    month: str
    amount: str
    month_to_date: str
    illustrative: bool = False  # demo budget, not one the org set


class Attribution(BaseModel):
    attributed: str
    unattributed: str


class ExplanationOut(BaseModel):
    previous: str
    current: str
    volume: str
    mix: str
    price: str
    new: str
    sentence: str
    discontinued: str = "0.00"
    seats: str = "0.00"


class Mover(BaseModel):
    name: str
    current: str
    previous: str


class Alert(BaseModel):
    severity: str  # warning | serious | critical
    title: str
    detail: str


class IntegrationStatus(BaseModel):
    provider: str
    status: str  # healthy | stale | failing
    last_synced_at: datetime


class OverviewOut(BaseModel):
    evidence: str  # demo | measured | none
    currency: str = "USD"
    start: date
    end: date
    previous_start: date
    previous_end: date
    providers: list[str] = []
    totals: dict[str, str] | None = None
    daily: list[DailyPoint] = []
    forecast: Forecast | None = None
    budget: Budget | None = None
    attribution: Attribution | None = None
    explanation: ExplanationOut | None = None
    top_movers: list[Mover] = []
    alerts: list[Alert] = []
    integrations: list[IntegrationStatus] = []


def previous_period(start: date, end: date) -> tuple[date, date]:
    length = (end - start).days + 1
    return start - timedelta(length), start - timedelta(1)


def empty_overview(start: date, end: date) -> OverviewOut:
    ps, pe = previous_period(start, end)
    return OverviewOut(evidence="none", start=start, end=end, previous_start=ps, previous_end=pe)


def _period(seed: str, start: date, end: date, today: date) -> dict[str, ModelPeriod]:
    out: dict[str, ModelPeriod] = {}
    for model in demo.MODELS:
        spend = tokens = Decimal(0)
        for day in demo.days(start, end):
            s, t = demo.model_day(seed, model, day, today)
            spend += s
            tokens += t
        out[model.key] = ModelPeriod(spend=spend, tokens=tokens)
    return out


def _daily_totals(seed: str, start: date, end: date, today: date) -> list[Decimal]:
    return [
        sum((demo.model_day(seed, m, d, today)[0] for m in demo.MODELS), Decimal(0))
        for d in demo.days(start, end)
    ]


def _sentence(e_prev: Decimal, e_curr: Decimal, effects: dict[str, Decimal], days_n: int) -> str:
    change = e_curr - e_prev
    if change == 0:
        return f"Spend was unchanged compared with the previous {days_n} days."
    direction = "rose" if change > 0 else "fell"
    pct = f" ({abs(change) / e_prev * 100:.1f}%)" if e_prev else ""
    driver, amount = max(effects.items(), key=lambda kv: abs(kv[1]))
    names = {
        "volume": "token volume",
        "mix": "a shift in which models were used",
        "price": "price per token",
        "new": "models that were not used before",
        "discontinued": "models that are no longer used",
        "seats_count": "a change in subscription seats",
        "seats_price": "subscription price changes",
    }
    signed = f"+{_fmt(amount)}" if amount >= 0 else _fmt(amount)
    return (
        f"Spend {direction} {_fmt(abs(change))}{pct} compared with the previous {days_n} days. "
        f"The largest driver was {names[driver]} ({signed})."
    )


def demo_overview(seed: str, start: date, end: date, today: date, now: datetime) -> OverviewOut:
    ps, pe = previous_period(start, end)
    days_n = (end - start).days + 1

    daily: list[DailyPoint] = []
    for day in demo.days(start, end):
        by_provider: dict[str, Decimal] = defaultdict(Decimal)
        for model in demo.MODELS:
            by_provider[model.provider] += demo.model_day(seed, model, day, today)[0]
        daily.append(
            DailyPoint(date=day, by_provider={p: _usd(by_provider[p]) for p in demo.PROVIDERS})
        )

    current = _period(seed, start, end, today)
    previous = _period(seed, ps, pe, today)
    e = explain(previous, current)
    effects = e.effects()

    # Projects and attribution for the selected period.
    def project_spend(period: dict[str, ModelPeriod]) -> dict[str, Decimal]:
        return {
            name: sum((period[k].spend * Decimal(str(s)) for k, s in shares.items()), Decimal(0))
            for name, shares in demo.PROJECTS
        }

    cur_projects, prev_projects = project_spend(current), project_spend(previous)
    attributed = sum(cur_projects.values(), Decimal(0))
    movers = sorted(
        demo.PROJECTS, key=lambda p: abs(cur_projects[p[0]] - prev_projects[p[0]]), reverse=True
    )

    # Forecast for the current calendar month: month-to-date plus the trailing 7-day average
    # for each remaining day; the band widens with day-to-day variation.
    month_start = today.replace(day=1)
    next_month = (month_start + timedelta(32)).replace(day=1)
    remaining = (next_month - today).days - 1
    mtd = sum(_daily_totals(seed, month_start, today, today), Decimal(0))
    recent = _daily_totals(seed, today - timedelta(13), today, today)
    avg7 = sum(recent[-7:], Decimal(0)) / 7
    spread = Decimal(str(statistics.stdev(float(x) for x in recent))) if len(recent) > 1 else 0
    projected = mtd + avg7 * remaining
    band = Decimal("1.5") * Decimal(spread) * Decimal(remaining).sqrt() if remaining else Decimal(0)

    alerts: list[Alert] = []
    if projected > demo.MONTHLY_BUDGET:
        alerts.append(
            Alert(
                severity="warning",
                title="Forecast is above this month's budget",
                detail=f"Projected {_fmt(projected)} against a budget of "
                f"{_fmt(demo.MONTHLY_BUDGET)}.",
            )
        )
    integrations = [
        IntegrationStatus(
            provider="OpenAI", status="healthy", last_synced_at=now - timedelta(minutes=12)
        ),
        IntegrationStatus(
            provider="Anthropic", status="healthy", last_synced_at=now - timedelta(minutes=14)
        ),
        IntegrationStatus(
            provider="Google", status="stale", last_synced_at=now - timedelta(hours=26)
        ),
    ]
    alerts.append(
        Alert(
            severity="serious",
            title="Google data is stale",
            detail="The last successful sync was 26 hours ago, "
            "so recent Google spend may be missing.",
        )
    )

    return OverviewOut(
        evidence="demo",
        start=start,
        end=end,
        previous_start=ps,
        previous_end=pe,
        providers=list(demo.PROVIDERS),
        totals={"current": _usd(e.current), "previous": _usd(e.previous)},
        daily=daily,
        forecast=Forecast(
            month=month_start.strftime("%Y-%m"),
            month_to_date=_usd(mtd),
            projected=_usd(projected),
            low=_usd(max(mtd, projected - band)),
            high=_usd(projected + band),
            method="Month to date plus the trailing 7-day average for each remaining day. "
            "The range is ±1.5 standard deviations of the last 14 days, widened for the "
            "days remaining.",
        ),
        budget=Budget(
            month=month_start.strftime("%Y-%m"),
            amount=_usd(demo.MONTHLY_BUDGET),
            month_to_date=_usd(mtd),
        ),
        attribution=Attribution(
            attributed=_usd(attributed), unattributed=_usd(e.current - attributed)
        ),
        explanation=ExplanationOut(
            previous=_usd(e.previous),
            current=_usd(e.current),
            volume=_usd(e.volume),
            mix=_usd(e.mix),
            price=_usd(e.price),
            new=_usd(e.new),
            discontinued=_usd(e.discontinued),
            seats=_usd(e.seats_count + e.seats_price),
            sentence=_sentence(e.previous, e.current, effects, days_n),
        ),
        top_movers=[
            Mover(name=n, current=_usd(cur_projects[n]), previous=_usd(prev_projects[n]))
            for n, _ in movers
        ],
        alerts=alerts,
        integrations=integrations,
    )


def utc_now() -> datetime:
    return datetime.now(UTC)
