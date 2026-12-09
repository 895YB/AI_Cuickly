"""Alert evaluation: budget thresholds, budgets at risk, spend anomalies, spend on apps that
are not approved, and failing integrations.

Runs after every sync of a real organization. Each event has a dedup key, so it fires once:

    budget threshold     budget:{id}:{period start}:{threshold}
    budget at risk       budget-forecast:{id}:{period start}
    anomaly              anomaly:{dimension}:{key}:{day}
    unapproved app       unapproved-app:{app id}:{month}
    integration failing  integration-failing:{id}:{day of the failed attempt}

Alert rules (Control) decide which kinds fire and who is emailed. Team leads are emailed
only about budgets for their own teams. Demo organizations are never evaluated.
"""

from __future__ import annotations

import uuid
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.models import User
from app.control.models import AiApp, TeamScope
from app.control.rules import (
    TEAM_LEAD_KINDS,
    app_sources,
    budget_team,
    rules_for,
    source_spend,
)
from app.core.config import get_settings
from app.core.db import set_context
from app.core.email import send_email
from app.integrations.models import Integration
from app.spend.anomalies import Thresholds
from app.spend.ledger import Ledger, load_ledger
from app.spend.models import AlertEvent, AnomalyReview, Budget, SpendSettings
from app.spend.service import (
    HISTORY_DAYS,
    anomalies,
    budget_period,
    budget_status,
    fmt,
)
from app.tenancy.models import Membership, Organization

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
    rules = await rules_for(db, org_id)
    budgets = list((await db.execute(select(Budget).where(Budget.org_id == org_id))).scalars())
    periods = [budget_period(b, today) for b in budgets]
    start = min([p[0] for p in periods] + [today.replace(day=1)]) - timedelta(HISTORY_DAYS)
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
                    "link": "/app/control?tab=budgets",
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
                    "link": "/app/control?tab=budgets",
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

    candidates += await _app_candidates(db, org_id, ledger, today)
    candidates += await _integration_candidates(db, org_id)
    candidates = [c for c in candidates if rules[str(c["kind"])].enabled]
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
    members = [
        (user_id, email, role)
        for user_id, email, role in await db.execute(
            select(User.id, User.email, Membership.role)
            .join(Membership, Membership.user_id == User.id)
            .where(Membership.org_id == org_id)
        )
    ]
    lead_teams: dict[uuid.UUID, set[str]] = {}
    for user_id, team_id in await db.execute(
        select(TeamScope.user_id, TeamScope.team_id).where(TeamScope.org_id == org_id)
    ):
        lead_teams.setdefault(user_id, set()).add(str(team_id))
    by_id = {b.id: b for b in budgets}

    # Who is emailed about each event, then one email per group of identical recipients.
    groups: dict[tuple[str, ...], list[AlertEvent]] = {}
    for event in events:
        rule = rules[event.kind]
        if not rule.email:
            event.email_status = "off"
            continue
        team = None
        if event.budget_id and event.budget_id in by_id:
            team = budget_team(by_id[event.budget_id], ledger.directory)
        recipients = sorted(
            {
                email
                for user_id, email, role in members
                if role in rule.roles
                and (
                    role != "team_lead"
                    or (
                        event.kind in TEAM_LEAD_KINDS
                        and team is not None
                        and team in lead_teams.get(user_id, set())
                    )
                )
            }
        )
        groups.setdefault(tuple(recipients), []).append(event)
    for to, group in groups.items():
        lines = [f"- {e.title}\n  {e.detail}\n  {base}{e.link or '/app'}" for e in group]
        subject = (
            f"[Cairn] {group[0].title}" if len(group) == 1 else f"[Cairn] {len(group)} new alerts"
        )
        body = (
            f"New alerts for {org.name}:\n\n" + "\n\n".join(lines) + "\n\n"
            "Forecasts are estimates. Amounts are USD.\n"
            "You receive this because an alert rule in Cairn (Control, Alert rules) emails "
            "your role in the organization."
        )
        delivery = await send_email(list(to), subject[:200], body)
        for event in group:
            event.email_status = delivery
    await db.commit()
    return events


async def _app_candidates(
    db: AsyncSession, org_id: uuid.UUID, ledger: Ledger, today: date
) -> list[dict[str, object]]:
    """Apps marked Not approved that have spend this month."""
    month = today.replace(day=1)
    this_month = Ledger(
        month,
        today,
        [x for x in ledger.lines if month <= x.day <= today],
        [],
        ledger.directory,
        ledger.evidence,
    )
    sources = await app_sources(db, org_id)
    out: list[dict[str, object]] = []
    for app in (
        await db.execute(
            select(AiApp).where(AiApp.org_id == org_id, AiApp.status == "not_approved")
        )
    ).scalars():
        spend = sum(
            (source_spend(this_month, s.kind, s.ref) for s in sources.get(app.id, [])),
            Decimal(0),
        )
        if spend <= 0:
            continue
        out.append(
            {
                "kind": "unapproved_app",
                "dedup_key": f"unapproved-app:{app.id}:{month:%Y-%m}",
                "severity": "serious",
                "title": f"{app.name} is not approved but has spend this month"[:300],
                "detail": (
                    f"{fmt(spend)} so far in {month:%B %Y} on {app.name} ({app.vendor}), which "
                    "the app registry marks Not approved. Cairn does not block it; review it "
                    "with its owner."
                )[:1000],
                "link": "/app/control?tab=apps",
                "budget_id": None,
            }
        )
    return out


async def _integration_candidates(db: AsyncSession, org_id: uuid.UUID) -> list[dict[str, object]]:
    """Integrations whose latest sync attempt failed (paused ones are not checked)."""
    out: list[dict[str, object]] = []
    for i in (
        await db.execute(
            select(Integration).where(
                Integration.org_id == org_id,
                Integration.status != "paused",
                Integration.last_error.is_not(None),
            )
        )
    ).scalars():
        attempt = i.last_attempt_at
        if attempt is None or (i.last_success_at is not None and attempt <= i.last_success_at):
            continue
        out.append(
            {
                "kind": "integration_failing",
                "dedup_key": f"integration-failing:{i.id}:{attempt.date().isoformat()}",
                "severity": "serious",
                "title": f"The {i.name} integration is failing"[:300],
                "detail": (
                    f"Its latest sync failed: {i.last_error}. Data from it may be out of date "
                    "until the next successful sync."
                )[:1000],
                "link": "/app/integrations",
                "budget_id": None,
            }
        )
    return out
