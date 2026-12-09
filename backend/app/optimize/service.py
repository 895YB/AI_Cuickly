"""Gathers the organization's data for the Optimization rules, runs them, and stores the
findings so each recommendation keeps its decision (status, reason, who, when).

Recommendations are computed organization-wide and refreshed on read. The window is the
last 30 complete days. Seat prices come from subscriptions linked to the seat tool; model
prices from the customer's catalog, or else from measured cost per token type.
"""

from __future__ import annotations

import uuid
from collections import defaultdict
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.adoption.demo import demo_adoption
from app.adoption.models import Seat
from app.control.models import AiApp
from app.control.rules import app_sources, budget_team, source_spend
from app.integrations.connectors import PROVIDER_NAMES, SEAT_PROVIDERS
from app.integrations.models import ExternalEntity, Integration, SyncRun, UsageFact
from app.optimize.models import ModelPrice, OptimizeSettings, Recommendation
from app.optimize.rules import (
    MIN_MEASURED_TOKENS,
    PRICED_TYPES,
    AppSpend,
    BudgetRisk,
    Finding,
    Inputs,
    KeyGroup,
    KeyInfo,
    Rate,
    SeatInfo,
    SeatTool,
    Workload,
    cents,
    run_rules,
    synced_text,
)
from app.spend.forecast import METHOD
from app.spend.ledger import Ledger, demo_subscriptions, get_ledger
from app.spend.models import Budget, Subscription, SubscriptionTerm
from app.spend.service import HISTORY_DAYS, budget_period, budget_status
from app.tenancy.models import Organization

WINDOW_DAYS = 30
DEFAULTS: dict[str, Any] = {
    "unused_seat_days": 30,
    "idle_key_days": 30,
    "model_mix_min_usd": Decimal(100),
    "model_mix_min_pct": 30,
}
SEAT_CATEGORY = {"github_copilot": "coding_assistant", "cursor": "coding_assistant"}


def window(today: date) -> tuple[date, date]:
    return today - timedelta(WINDOW_DAYS), today - timedelta(1)


async def settings_for(db: AsyncSession, org_id: uuid.UUID) -> dict[str, Any]:
    row = await db.get(OptimizeSettings, org_id)
    if row is None:
        return dict(DEFAULTS)
    return {
        "unused_seat_days": row.unused_seat_days,
        "idle_key_days": row.idle_key_days,
        "model_mix_min_usd": row.model_mix_min_usd,
        "model_mix_min_pct": row.model_mix_min_pct,
    }


def _day(value: datetime | None) -> date | None:
    return value.astimezone(UTC).date() if value else None


def _monthly_price(term: SubscriptionTerm, billing_period: str) -> Decimal:
    return term.unit_price / 12 if billing_period == "annual" else term.unit_price


def _current(terms: list[SubscriptionTerm], today: date) -> SubscriptionTerm | None:
    started = [t for t in terms if t.effective_from <= today]
    return max(started, key=lambda t: t.effective_from) if started else None


def _seat_price(
    subs: list[tuple[Subscription, list[SubscriptionTerm]]], today: date, demo: bool
) -> tuple[Decimal | None, str, Decimal | None]:
    """(lowest current monthly seat price, its source, monthly cost of all linked subs)."""
    priced = []
    total = Decimal(0)
    for sub, terms in subs:
        if sub.end_date is not None and sub.end_date < today:
            continue
        term = _current(terms, today)
        if term is None:
            continue
        price = _monthly_price(term, sub.billing_period)
        priced.append((price, sub.name))
        total += price * term.quantity
    if not priced:
        return (
            None,
            "No subscription is linked to this tool: add one under Cost, Subscriptions",
            None,
        )
    price, name = min(priced)
    where = "demo data" if demo else "entered"
    extra = f"; lowest of {len(priced)} linked subscriptions" if len(priced) > 1 else ""
    return price, f"Subscription “{name}” ({where}{extra})", cents(total)


async def _last_sync(db: AsyncSession, integration_id: uuid.UUID) -> datetime | None:
    return (
        await db.execute(
            select(func.max(SyncRun.finished_at)).where(
                SyncRun.integration_id == integration_id, SyncRun.status == "succeeded"
            )
        )
    ).scalar_one_or_none()


async def _seat_tools(
    db: AsyncSession, org: Organization, today: date, categories: dict[str, str]
) -> list[SeatTool]:
    if org.is_demo:
        adoption = demo_adoption(str(org.id), today - timedelta(WINDOW_DAYS), today, today)
        sub, terms = demo_subscriptions(today)[0]  # the demo's coding assistant
        price, source, cost = _seat_price([(sub, terms)], today, demo=True)
        return [
            SeatTool(
                key="demo",
                name="GitHub Copilot (demo)",
                category="coding_assistant",
                seats=[
                    SeatInfo(
                        r.login,
                        r.last_used_on,
                        _day(r.assigned_at),
                    )
                    for r in adoption.idle_seats or []
                ],
                seat_price=price,
                price_source=source,
                synced="demo data",
                monthly_cost=cost,
            )
        ]
    out = []
    integrations = (
        await db.execute(
            select(Integration).where(
                Integration.org_id == org.id, Integration.provider.in_(SEAT_PROVIDERS)
            )
        )
    ).scalars()
    for integration in integrations:
        seats = (
            await db.execute(
                select(Seat).where(Seat.integration_id == integration.id, Seat.status == "active")
            )
        ).scalars()
        subs = []
        for sub in (
            await db.execute(
                select(Subscription).where(
                    Subscription.org_id == org.id,
                    Subscription.integration_id == integration.id,
                )
            )
        ).scalars():
            terms = list(
                (
                    await db.execute(
                        select(SubscriptionTerm).where(SubscriptionTerm.subscription_id == sub.id)
                    )
                ).scalars()
            )
            subs.append((sub, terms))
        price, source, cost = _seat_price(subs, today, demo=False)
        out.append(
            SeatTool(
                key=str(integration.id),
                name=f"{PROVIDER_NAMES.get(integration.provider, integration.provider)} · "
                f"{integration.name}",
                category=categories.get(
                    str(integration.id), SEAT_CATEGORY.get(integration.provider, "other")
                ),
                seats=[
                    SeatInfo(s.user_login, _day(s.last_activity_at), _day(s.assigned_at))
                    for s in seats
                ],
                seat_price=price,
                price_source=source,
                synced=synced_text(await _last_sync(db, integration.id)),
                monthly_cost=cost,
            )
        )
    return out


async def _key_groups(
    db: AsyncSession, org: Organization, days: int, today: date
) -> list[KeyGroup]:
    if org.is_demo:
        return []  # the demo has no key inventory
    cutoff = today - timedelta(days)
    out = []
    integrations = (
        await db.execute(select(Integration).where(Integration.org_id == org.id))
    ).scalars()
    for integration in integrations:
        if integration.provider in SEAT_PROVIDERS:
            continue
        last_used = dict(
            (
                await db.execute(
                    select(UsageFact.api_key_entity_id, func.max(UsageFact.day))
                    .where(
                        UsageFact.integration_id == integration.id,
                        UsageFact.api_key_entity_id.is_not(None),
                    )
                    .group_by(UsageFact.api_key_entity_id)
                )
            ).all()
        )
        if not last_used:
            continue  # usage is not reported per key here, so idle keys cannot be told apart
        keys = []
        for e in (
            await db.execute(
                select(ExternalEntity).where(
                    ExternalEntity.integration_id == integration.id,
                    ExternalEntity.kind == "api_key",
                )
            )
        ).scalars():
            if e.status not in (None, "active"):
                continue
            used = last_used.get(e.id)
            first_seen = _day(e.created_at)
            if used is None and first_seen is not None and first_seen >= cutoff:
                continue  # first seen recently: too soon to call it idle
            keys.append(KeyInfo(e.name, used))
        out.append(
            KeyGroup(
                key=str(integration.id),
                name=f"{PROVIDER_NAMES.get(integration.provider, integration.provider)} · "
                f"{integration.name}",
                keys=keys,
                synced=synced_text(await _last_sync(db, integration.id)),
            )
        )
    return out


def workloads(ledger: Ledger) -> list[Workload]:
    tokens: dict[tuple[str | None, str, str], dict[str, int]] = defaultdict(
        lambda: defaultdict(int)
    )
    team: dict[tuple[str | None, str, str], str | None] = {}
    for t in ledger.tokens:
        k = (t.project_id, t.provider, t.model)
        tokens[k][t.token_type] += t.tokens
        team[k] = t.team_id
    cost: dict[tuple[str | None, str, str], Decimal] = defaultdict(Decimal)
    for x in ledger.lines:
        if x.source == "usage" and x.model and x.token_type in PRICED_TYPES:
            cost[(x.project_id, x.provider, x.model)] += x.cost
    out = []
    for k, c in cost.items():
        project, provider, model = k
        out.append(
            Workload(
                project_key=project,
                project_label=ledger.label("project", project)
                if project
                else "usage with no project",
                team_id=team.get(k),
                provider=provider,
                provider_label=PROVIDER_NAMES.get(provider, provider),
                model=model,
                cost=c,
                tokens={t: n for t, n in tokens.get(k, {}).items() if t in PRICED_TYPES},
            )
        )
    return out


def measured_rates(ledger: Ledger) -> dict[tuple[str, str], Rate]:
    """Cost per 1M tokens of each type, for models with enough measured tokens of that type."""
    cost: dict[tuple[str, str, str], Decimal] = defaultdict(Decimal)
    tokens: dict[tuple[str, str, str], int] = defaultdict(int)
    names: dict[tuple[str, str], str] = {}
    for x in ledger.lines:
        if x.source == "usage" and x.model and x.token_type in PRICED_TYPES:
            cost[(x.provider, x.model, x.token_type)] += x.cost
    for t in ledger.tokens:
        if t.token_type in PRICED_TYPES:
            tokens[(t.provider, t.model, t.token_type)] += t.tokens
    per: dict[tuple[str, str], dict[str, Decimal]] = defaultdict(dict)
    for (provider, model, kind), n in tokens.items():
        if n >= MIN_MEASURED_TOKENS and cost[(provider, model, kind)] > 0:
            per[(provider, model.lower())][kind] = cost[(provider, model, kind)] / n * 1_000_000
            names[(provider, model.lower())] = model
    return {
        k: Rate(
            label=names[k],
            per_m=v,
            source=f"Your measured cost on {names[k]}, last {WINDOW_DAYS} days "
            "(no catalog price entered)",
            catalog=False,
        )
        for k, v in per.items()
    }


def catalog_rates(prices: list[ModelPrice]) -> dict[tuple[str, str], Rate]:
    out = {}
    for p in prices:
        per = {"input": p.input_per_m, "output": p.output_per_m}
        if p.cache_read_per_m is not None:
            per["cache_read"] = p.cache_read_per_m
        if p.cache_write_per_m is not None:
            per["cache_write"] = p.cache_write_per_m
        out[(p.provider, p.model.lower())] = Rate(
            label=p.model,
            per_m=per,
            source=f"Price catalog (entered; {p.source_url}, checked {p.checked_on.isoformat()})",
            catalog=True,
            family=p.family.lower() if p.family else None,
        )
    return out


async def _budgets(
    db: AsyncSession, org: Organization, today: date
) -> tuple[list[BudgetRisk], Ledger | None]:
    budgets = list((await db.execute(select(Budget).where(Budget.org_id == org.id))).scalars())
    if not budgets:
        return [], None
    periods = [budget_period(b, today) for b in budgets]
    ledger = await get_ledger(
        db,
        org.id,
        org.is_demo,
        min(p[0] for p in periods) - timedelta(HISTORY_DAYS),
        max(p[1] for p in periods),
        today,
    )
    out = []
    for b in budgets:
        s = budget_status(ledger, b, today)
        out.append(
            BudgetRisk(
                budget_id=str(b.id),
                name=b.name,
                amount=b.amount,
                period_start=s.period[0],
                period_end=s.period[1],
                actual=s.actual,
                point=s.forecast.point,
                low=s.forecast.low,
                high=s.forecast.high,
                method=s.forecast.method or METHOD,
                team_id=budget_team(b, ledger.directory),
            )
        )
    return out, ledger


async def gather(db: AsyncSession, org: Organization, today: date) -> tuple[Inputs, Ledger]:
    settings = await settings_for(db, org.id)
    start, end = window(today)
    ledger = await get_ledger(db, org.id, org.is_demo, start, end, today)
    # The registry: categories for seat tools, and app spend for overlapping tools.
    linked = await app_sources(db, org.id)
    categories: dict[str, str] = {}
    apps = []
    for a in (await db.execute(select(AiApp).where(AiApp.org_id == org.id))).scalars():
        spend = Decimal(0)
        for s in linked.get(a.id, []):
            spend += source_spend(ledger, s.kind, s.ref)
            if s.kind == "integration":
                categories[s.ref] = a.category
        apps.append(AppSpend(str(a.id), a.name, a.category, a.status, cents(spend)))
    prices = list(
        (await db.execute(select(ModelPrice).where(ModelPrice.org_id == org.id))).scalars()
    )
    rates = measured_rates(ledger)
    rates.update(catalog_rates(prices))  # an entered price wins over the measured rate
    budgets, _ = await _budgets(db, org, today)
    inputs = Inputs(
        today=today,
        seat_tools=await _seat_tools(db, org, today, categories),
        apps=apps,
        key_groups=await _key_groups(db, org, settings["idle_key_days"], today),
        workloads=workloads(ledger),
        rates=rates,
        budgets=budgets,
        window_days=WINDOW_DAYS,
        settings=settings,
    )
    return inputs, ledger


def trackers(inputs: Inputs) -> dict[str, Decimal]:
    """Current monthly cost behind each recommendation that can be measured afterwards:
    a seat tool's subscriptions, and a project's usage cost with one provider."""
    out: dict[str, Decimal] = {}
    for t in inputs.seat_tools:
        if t.monthly_cost is not None:
            out[f"seat-tool:{t.key}"] = t.monthly_cost
    by_project: dict[tuple[str, str], Decimal] = defaultdict(Decimal)
    for w in inputs.workloads:
        by_project[(w.project_key or "unattributed", w.provider)] += w.cost
    for w in inputs.workloads:
        key = (w.project_key or "unattributed", w.provider)
        out[f"model-mix:{key[0]}:{w.provider}:{w.model}"] = cents(
            by_project[key] * 30 / inputs.window_days
        )
    return out


def tracker_for(entity_key: str, rule_key: str, tracked: dict[str, Decimal]) -> Decimal | None:
    if rule_key == "model_mix":
        # The project's cost with the provider, whichever model it now uses.
        _, project, provider, _model = entity_key.split(":", 3)
        prefix = f"model-mix:{project}:{provider}:"
        values = [v for k, v in tracked.items() if k.startswith(prefix)]
        # Each model's key holds the same project total; no usage left means $0.
        return values[0] if values else Decimal(0)
    return tracked.get(entity_key)


async def refresh(db: AsyncSession, org: Organization, today: date) -> list[Recommendation]:
    inputs, _ = await gather(db, org, today)
    findings: list[Finding] = run_rules(inputs)
    tracked = trackers(inputs)
    now = datetime.now(UTC)
    seen: set[tuple[str, str]] = set()
    for f in findings:
        seen.add((f.rule_key, f.entity_key))
        current = (
            tracker_for(f.entity_key, f.rule_key, tracked)
            if f.rule_key in ("unused_seats", "model_mix")
            else f.current_monthly_cost
        )
        content = {
            "team_id": f.team_id,
            "title": f.title,
            "kind": f.kind,
            "confidence": f.confidence,
            "est_monthly_savings": f.savings,
            "formula": f.formula,
            "assumptions": f.assumptions,
            "evidence": [{**e, "person": f.people_evidence} for e in f.evidence],
            "current_monthly_cost": current,
            "still_applies": True,
            "last_seen_at": now,
        }
        stmt = insert(Recommendation).values(
            id=uuid.uuid4(),
            org_id=org.id,
            rule_key=f.rule_key,
            entity_key=f.entity_key,
            status="open",
            baseline_monthly_cost=current,
            first_seen_at=now,
            **content,
        )
        await db.execute(
            stmt.on_conflict_do_update(constraint="uq_recommendations_entity", set_=content)
        )
    rows = list(
        (await db.execute(select(Recommendation).where(Recommendation.org_id == org.id))).scalars()
    )
    for r in rows:
        if (r.rule_key, r.entity_key) not in seen:
            r.still_applies = False
            if r.rule_key in ("unused_seats", "model_mix"):
                r.current_monthly_cost = tracker_for(r.entity_key, r.rule_key, tracked)
    await db.commit()
    for r in rows:
        await db.refresh(r)
    return rows
