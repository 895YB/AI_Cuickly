"""Make the Overview agree with the Cost workspace.

The Overview keeps its own integration health, alerts and movers, but its totals, daily
chart, explanation, forecast, budget and attribution are recomputed here from the same
ledger the Cost pages read (usage plus amortized subscriptions), so a number never differs
between the two pages.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.insights import demo_data as demo
from app.insights.overview import (
    Alert,
    Attribution,
    DailyPoint,
    ExplanationOut,
    Forecast,
    OverviewOut,
)
from app.insights.overview import Budget as BudgetOut
from app.spend.ledger import Filters, get_ledger
from app.spend.models import Budget
from app.spend.service import (
    HISTORY_DAYS,
    explain_change,
    fmt,
    forecast,
    in_range,
    month_bounds,
    usd,
)
from app.tenancy.models import Organization

BUDGET_ALERT = "Forecast is above this month's budget"


async def align(
    db: AsyncSession,
    org: Organization,
    out: OverviewOut,
    today: date,
    teams: frozenset[str] | None = None,
) -> OverviewOut:
    """Recomputes the Overview's money from the ledger. With `teams` (a team lead), only those
    teams' lines count, and the organization-wide parts (top movers, the organization budget,
    org-level alerts) are left out."""
    if out.evidence == "none":
        return out
    start, end = out.start, out.end
    ps, pe = out.previous_start, out.previous_end
    month = month_bounds(today)
    ledger = await get_ledger(
        db, org.id, org.is_demo, min(ps, month[0] - timedelta(HISTORY_DAYS)), month[1], today
    )
    ledger = ledger.scoped(teams)
    if teams is not None:
        out.top_movers = []
        out.alerts = []
    everything = Filters()
    current = in_range(ledger.lines, start, end, everything)

    by_day: dict[date, dict[str, Decimal]] = defaultdict(lambda: defaultdict(Decimal))
    for line in current:
        by_day[line.day][ledger.label("provider", line.provider)] += line.cost
    # Biggest first, the same order (and so the same colors) as the Cost page's chart.
    spend: dict[str, Decimal] = defaultdict(Decimal)
    for day_values in by_day.values():
        for p, v in day_values.items():
            spend[p] += v
    providers = sorted(spend, key=lambda p: (-spend[p], p))
    out.providers = providers
    out.daily = [
        DailyPoint(
            date=start + timedelta(i),
            by_provider={p: usd(by_day[start + timedelta(i)][p]) for p in providers},
        )
        for i in range((end - start).days + 1)
    ]

    r = explain_change(ledger, everything, (ps, pe), (start, end))
    e = r.explanation
    out.totals = {"current": usd(e.current), "previous": usd(e.previous)}
    out.explanation = ExplanationOut(
        previous=usd(e.previous),
        current=usd(e.current),
        volume=usd(e.volume),
        mix=usd(e.mix),
        price=usd(e.price),
        new=usd(e.new),
        discontinued=usd(e.discontinued),
        seats=usd(e.seats_count + e.seats_price),
        sentence=r.sentence,
    )
    owned = sum(
        (x.cost for x in current if x.project_id or x.team_id or x.department_id), Decimal(0)
    )
    out.attribution = Attribution(attributed=usd(owned), unattributed=usd(e.current - owned))

    f = forecast(ledger, everything, month, today)
    out.forecast = Forecast(
        month=month[0].strftime("%Y-%m"),
        month_to_date=usd(f.actual),
        projected=usd(f.point),
        low=usd(f.low),
        high=usd(f.high),
        method=f.method,
        band=f.band,
        mape_pct=f"{f.backtest.mape * 100:.1f}"
        if f.backtest and f.backtest.mape is not None
        else None,
    )

    configured = (
        await db.execute(
            select(Budget)
            .where(Budget.org_id == org.id, Budget.scope_type == "org", Budget.period == "monthly")
            .order_by(Budget.created_at)
            .limit(1)
        )
    ).scalar_one_or_none()
    amount: Decimal | None = None
    if teams is not None:
        configured = None  # the organization budget is not a team's budget
    elif configured is not None:
        amount = configured.amount
    elif org.is_demo and teams is None:
        amount = demo.MONTHLY_BUDGET  # the demo's illustrative budget
    out.budget = (
        BudgetOut(
            month=month[0].strftime("%Y-%m"),
            amount=usd(amount),
            month_to_date=usd(f.actual),
            illustrative=configured is None,
        )
        if amount is not None
        else None
    )
    out.alerts = [a for a in out.alerts if a.title != BUDGET_ALERT]
    if amount is not None and f.point > amount:
        out.alerts.insert(
            0,
            Alert(
                severity="warning",
                title=BUDGET_ALERT,
                detail=f"Projected {fmt(f.point)} (estimated) against a budget of {fmt(amount)}.",
            ),
        )
    return out
