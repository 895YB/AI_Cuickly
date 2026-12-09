"""Alert evaluation: budget thresholds, budgets at risk, and spend anomalies.

Runs after every successful sync of a real organization (the only time its data changes).
Each event has a dedup key, so it fires once:

    budget threshold   budget:{id}:{period start}:{threshold}
    budget at risk     budget-forecast:{id}:{period start}
    anomaly            anomaly:{dimension}:{key}:{day}

New events are shown in-app and emailed to the organization's owners, admins and finance
members. Demo organizations are never evaluated and never send email.
"""

from __future__ import annotations

import uuid
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.models import User
from app.core.config import get_settings
from app.core.db import set_context
from app.core.email import send_email
from app.spend.anomalies import Thresholds
from app.spend.ledger import load_ledger
from app.spend.models import AlertEvent, AnomalyReview, Budget, SpendSettings
from app.spend.service import (
    HISTORY_DAYS,
    anomalies,
    budget_period,
    budget_status,
    fmt,
)
from app.tenancy.models import Membership, Organization

RECIPIENT_ROLES = ("owner", "admin", "finance")
RECENT_DAYS = 3  # anomalies on the last few complete days alert; older ones are history


async def thresholds_for(db: AsyncSession, org_id: uuid.UUID) -> Thresholds:
    row = await db.get(SpendSettings, org_id)
    if row is None:
        return Thresholds()
    return Thresholds(
        z=float(row.anomaly_z), min_usd=row.anomaly_min_usd, min_pct=row.anomaly_min_pct
    )


def _pct(value: Decimal) -> str:
    return f"{value:.0f}%"


async def evaluate(db: AsyncSession, org_id: uuid.UUID, today: date) -> list[AlertEvent]:
    await set_context(db, org_id=org_id)
    org = await db.get(Organization, org_id)
    if org is None or org.is_demo:
        return []
    budgets = list((await db.execute(select(Budget).where(Budget.org_id == org_id))).scalars())
    periods = [budget_period(b, today) for b in budgets]
    start = min([p[0] for p in periods] + [today]) - timedelta(HISTORY_DAYS)
    end = max([p[1] for p in periods] + [today])
    ledger = await load_ledger(db, org_id, start, end)
    base = get_settings().frontend_url.rstrip("/")

    candidates: list[dict[str, object]] = []
    for budget in budgets:
        status = budget_status(ledger, budget, today)
        period_start = status.period[0].isoformat()
        scope = budget.name
        for threshold in status.crossed:
            severity = (
                "critical" if threshold >= 100 else "serious" if threshold >= 80 else "warning"
            )
            candidates.append(
                {
                    "kind": "budget_threshold",
                    "dedup_key": f"budget:{budget.id}:{period_start}:{threshold}",
                    "severity": severity,
                    "title": f"{scope} reached {threshold}% of its budget",
                    "detail": (
                        f"{fmt(status.actual)} of {fmt(budget.amount)} spent "
                        f"({_pct(status.used_pct)}) in the period starting {period_start}. "
                        f"Forecast for the period: {fmt(status.forecast.point)} (estimated)."
                    ),
                    "link": "/app/cost?tab=budgets",
                    "budget_id": budget.id,
                }
            )
        if budget.alert_on_forecast and status.state == "at_risk":
            candidates.append(
                {
                    "kind": "budget_forecast",
                    "dedup_key": f"budget-forecast:{budget.id}:{period_start}",
                    "severity": "warning",
                    "title": f"{scope} is forecast to exceed its budget",
                    "detail": (
                        f"Forecast {fmt(status.forecast.point)} (estimated, range "
                        f"{fmt(status.forecast.low)} to {fmt(status.forecast.high)}) against a "
                        f"budget of {fmt(budget.amount)}. Spent so far: {fmt(status.actual)}."
                    ),
                    "link": "/app/cost?tab=budgets",
                    "budget_id": budget.id,
                }
            )

    last_complete = today - timedelta(1)
    reviewed = {
        (r.dimension, r.key, r.day)
        for r in (
            await db.execute(
                select(AnomalyReview).where(
                    AnomalyReview.org_id == org_id,
                    AnomalyReview.day >= last_complete - timedelta(RECENT_DAYS - 1),
                )
            )
        ).scalars()
    }
    for a in anomalies(
        ledger,
        last_complete - timedelta(RECENT_DAYS - 1),
        last_complete,
        await thresholds_for(db, org_id),
    ):
        if (a.dimension, a.key, a.day) in reviewed:
            continue
        word = "spiked" if a.direction == "spike" else "dropped"
        candidates.append(
            {
                "kind": "anomaly",
                "dedup_key": f"anomaly:{a.dimension}:{a.key}:{a.day.isoformat()}"[:300],
                "severity": "warning",
                "title": f"{a.label} spend {word} on {a.day.isoformat()}"[:300],
                "detail": (
                    f"{fmt(a.actual)} against a usual {fmt(a.baseline)} a day "
                    f"(median of the previous 28 days)"
                    + (f", z = {a.z}." if a.z is not None else ".")
                ),
                "link": f"/app/cost?tab=anomalies&day={a.day.isoformat()}",
                "budget_id": None,
            }
        )

    if not candidates:
        return []
    inserted = (
        (
            await db.execute(
                insert(AlertEvent)
                .values([{"id": uuid.uuid4(), "org_id": org_id, **c} for c in candidates])
                .on_conflict_do_nothing(constraint="uq_alert_events_dedup")
                .returning(AlertEvent.id)
            )
        )
        .scalars()
        .all()
    )
    await db.commit()
    if not inserted:
        return []
    events = list(
        (await db.execute(select(AlertEvent).where(AlertEvent.id.in_(inserted)))).scalars()
    )
    recipients = [
        email
        for (email,) in await db.execute(
            select(User.email)
            .join(Membership, Membership.user_id == User.id)
            .where(Membership.org_id == org_id, Membership.role.in_(RECIPIENT_ROLES))
        )
    ]
    lines = [f"- {e.title}\n  {e.detail}\n  {base}{e.link or '/app/cost'}" for e in events]
    subject = (
        f"[Cairn] {events[0].title}" if len(events) == 1 else f"[Cairn] {len(events)} new alerts"
    )
    body = (
        f"New alerts for {org.name}:\n\n" + "\n\n".join(lines) + "\n\n"
        "Forecasts are estimates. Amounts are USD.\n"
        "You receive this because you are an owner, admin or finance member of the organization."
    )
    delivery = await send_email(recipients, subject[:200], body)
    for event in events:
        event.email_status = delivery
    await db.commit()
    return events
