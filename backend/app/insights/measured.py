"""Overview built from measured facts (connected providers).

Same payload as the demo Overview, with `evidence = "measured"`. Budgets arrive in Phase 7,
so `budget` stays empty here rather than showing a number nobody set.
"""

from __future__ import annotations

import statistics
import uuid
from collections import defaultdict
from datetime import date, datetime, timedelta
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.directory.models import Project
from app.insights.explain import ModelPeriod, explain
from app.insights.overview import (
    Alert,
    Attribution,
    DailyPoint,
    ExplanationOut,
    Forecast,
    IntegrationStatus,
    Mover,
    OverviewOut,
    _sentence,
    _usd,
    empty_overview,
    previous_period,
)
from app.integrations.connectors import PROVIDER_NAMES
from app.integrations.models import ExternalEntity, Integration, SyncRun, UsageFact
from app.integrations.router import health

ZERO = Decimal(0)


def _days(start: date, end: date) -> list[date]:
    return [start + timedelta(days=i) for i in range((end - start).days + 1)]


async def _model_periods(
    db: AsyncSession, org_id: uuid.UUID, start: date, end: date
) -> dict[str, ModelPeriod]:
    """Spend and token volume per model. Charges with no tokens (tools, searches) count as
    one unit, so a change in them reads as a price change rather than a new model."""
    window = (UsageFact.org_id == org_id, UsageFact.day >= start, UsageFact.day <= end)
    spend: dict[str, Decimal] = defaultdict(Decimal)
    for provider, model, line_item, total in await db.execute(
        select(
            UsageFact.provider,
            UsageFact.model,
            UsageFact.line_item,
            func.sum(UsageFact.cost_usd),
        )
        .where(*window, UsageFact.kind == "cost")
        .group_by(UsageFact.provider, UsageFact.model, UsageFact.line_item)
    ):
        key = f"{provider}:{model}" if model else f"{provider}:other:{line_item}"
        spend[key] += Decimal(total or 0)
    tokens: dict[str, Decimal] = defaultdict(Decimal)
    token_sum = (
        UsageFact.input_tokens
        + UsageFact.output_tokens
        + UsageFact.cache_read_tokens
        + UsageFact.cache_write_tokens
    )
    for provider, model, count in await db.execute(
        select(UsageFact.provider, UsageFact.model, func.sum(token_sum))
        .where(*window, UsageFact.kind == "usage", UsageFact.model.is_not(None))
        .group_by(UsageFact.provider, UsageFact.model)
    ):
        tokens[f"{provider}:{model}"] += Decimal(count or 0)
    out: dict[str, ModelPeriod] = {}
    for key, amount in spend.items():
        volume = tokens.get(key, ZERO)
        if amount > 0 and volume == 0:
            volume = Decimal(1)
        out[key] = ModelPeriod(spend=amount, tokens=volume)
    return out


async def _daily(
    db: AsyncSession, org_id: uuid.UUID, start: date, end: date
) -> dict[date, dict[str, Decimal]]:
    out: dict[date, dict[str, Decimal]] = defaultdict(lambda: defaultdict(Decimal))
    for day, provider, total in await db.execute(
        select(UsageFact.day, UsageFact.provider, func.sum(UsageFact.cost_usd))
        .where(
            UsageFact.org_id == org_id,
            UsageFact.kind == "cost",
            UsageFact.day >= start,
            UsageFact.day <= end,
        )
        .group_by(UsageFact.day, UsageFact.provider)
    ):
        out[day][provider] += Decimal(total or 0)
    return out


async def _by_owner(
    db: AsyncSession, org_id: uuid.UUID, start: date, end: date
) -> dict[str, Decimal]:
    """Spend per Cairn project; unattributed spend is grouped by the provider's own scope."""
    rows = await db.execute(
        select(Project.name, ExternalEntity.name, func.sum(UsageFact.cost_usd))
        .select_from(UsageFact)
        .outerjoin(Project, Project.id == UsageFact.project_id)
        .outerjoin(ExternalEntity, ExternalEntity.id == UsageFact.scope_entity_id)
        .where(
            UsageFact.org_id == org_id,
            UsageFact.kind == "cost",
            UsageFact.day >= start,
            UsageFact.day <= end,
        )
        .group_by(Project.name, ExternalEntity.name)
    )
    out: dict[str, Decimal] = defaultdict(Decimal)
    for project, scope, total in rows:
        name = project or f"{scope or 'No project'} (unattributed)"
        out[name] += Decimal(total or 0)
    return out


async def measured_overview(
    db: AsyncSession, org_id: uuid.UUID, start: date, end: date, today: date, now: datetime
) -> OverviewOut:
    integrations = list(
        (
            await db.execute(
                select(Integration)
                .where(Integration.org_id == org_id)
                .order_by(Integration.created_at)
            )
        ).scalars()
    )
    if not integrations:
        return empty_overview(start, end)

    statuses: list[IntegrationStatus] = []
    alerts: list[Alert] = []
    for integration in integrations:
        state = health(integration, now)
        label = f"{PROVIDER_NAMES[integration.provider]} · {integration.name}"
        statuses.append(
            IntegrationStatus(
                provider=label,
                status=state,
                last_synced_at=integration.last_success_at or integration.created_at,
            )
        )
        if state == "failing":
            alerts.append(
                Alert(
                    severity="critical",
                    title=f"{label} is failing to sync",
                    detail=integration.last_error or "The last sync failed.",
                )
            )
        elif state == "stale":
            alerts.append(
                Alert(
                    severity="serious",
                    title=f"{label} data is stale",
                    detail="The last successful sync was more than 6 hours ago, "
                    "so recent spend may be missing.",
                )
            )
    held_out = (
        await db.execute(
            select(func.coalesce(func.sum(SyncRun.held_out_rows), 0)).where(
                SyncRun.org_id == org_id,
                SyncRun.status == "succeeded",
                SyncRun.id.in_(
                    select(SyncRun.id)
                    .where(SyncRun.org_id == org_id, SyncRun.status == "succeeded")
                    .order_by(SyncRun.created_at.desc())
                    .limit(len(integrations))
                ),
            )
        )
    ).scalar_one()
    if held_out:
        alerts.append(
            Alert(
                severity="warning",
                title="Some spend is not in USD",
                detail=f"{held_out} provider rows reported another currency. Cairn does not "
                "convert currencies, so they are left out of every total.",
            )
        )

    has_data = (
        await db.execute(
            select(func.count()).select_from(UsageFact).where(UsageFact.org_id == org_id).limit(1)
        )
    ).scalar_one()
    ps, pe = previous_period(start, end)
    if not has_data:
        out = empty_overview(start, end)
        out.integrations = statuses
        out.alerts = alerts
        return out

    daily_raw = await _daily(db, org_id, start, end)
    providers = sorted(
        {p for row in daily_raw.values() for p in row} or {i.provider for i in integrations}
    )
    daily = [
        DailyPoint(
            date=day,
            by_provider={
                PROVIDER_NAMES[p]: _usd(daily_raw.get(day, {}).get(p, ZERO)) for p in providers
            },
        )
        for day in _days(start, end)
    ]

    current = await _model_periods(db, org_id, start, end)
    previous = await _model_periods(db, org_id, ps, pe)
    e = explain(previous, current)
    effects = e.effects()

    attributed = (
        await db.execute(
            select(func.coalesce(func.sum(UsageFact.cost_usd), 0)).where(
                UsageFact.org_id == org_id,
                UsageFact.kind == "cost",
                UsageFact.day >= start,
                UsageFact.day <= end,
                UsageFact.project_id.is_not(None),
            )
        )
    ).scalar_one()

    cur_owner = await _by_owner(db, org_id, start, end)
    prev_owner = await _by_owner(db, org_id, ps, pe)
    names = set(cur_owner) | set(prev_owner)
    movers = sorted(
        names,
        key=lambda n: abs(cur_owner.get(n, ZERO) - prev_owner.get(n, ZERO)),
        reverse=True,
    )[:6]

    # Forecast for the calendar month: month to date, plus the average of the last 7 complete
    # days for each remaining day. Today is partial, so it is not used as a rate.
    month_start = today.replace(day=1)
    next_month = (month_start + timedelta(32)).replace(day=1)
    remaining = (next_month - today).days - 1
    month_daily = await _daily(db, org_id, month_start, today)
    mtd = sum((sum(v.values(), ZERO) for v in month_daily.values()), ZERO)
    history = await _daily(db, org_id, today - timedelta(14), today - timedelta(1))
    recent = [
        sum(history.get(d, {}).values(), ZERO)
        for d in _days(today - timedelta(14), today - timedelta(1))
    ]
    forecast: Forecast | None = None
    if any(recent):
        avg7 = sum(recent[-7:], ZERO) / 7
        spread = Decimal(str(statistics.stdev(float(x) for x in recent)))
        projected = mtd + avg7 * remaining
        band = Decimal("1.5") * spread * Decimal(remaining).sqrt() if remaining else ZERO
        forecast = Forecast(
            month=month_start.strftime("%Y-%m"),
            month_to_date=_usd(mtd),
            projected=_usd(projected),
            low=_usd(max(mtd, projected - band)),
            high=_usd(projected + band),
            method="Month to date plus the average of the last 7 complete days for each "
            "remaining day. The range is ±1.5 standard deviations of the last 14 complete days, "
            "widened for the days remaining. Today is partial and providers report with a delay.",
        )

    days_n = (end - start).days + 1
    return OverviewOut(
        evidence="measured",
        start=start,
        end=end,
        previous_start=ps,
        previous_end=pe,
        providers=[PROVIDER_NAMES[p] for p in providers],
        totals={"current": _usd(e.current), "previous": _usd(e.previous)},
        daily=daily,
        forecast=forecast,
        budget=None,
        attribution=Attribution(
            attributed=_usd(Decimal(attributed)),
            unattributed=_usd(e.current - Decimal(attributed)),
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
            Mover(
                name=n,
                current=_usd(cur_owner.get(n, ZERO)),
                previous=_usd(prev_owner.get(n, ZERO)),
            )
            for n in movers
        ],
        alerts=alerts,
        integrations=statuses,
    )
