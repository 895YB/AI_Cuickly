"""ROI, thin and honest (docs/phase-1/03-product-requirements.md FR-8).

Two kinds of figures, never mixed in one response:

* **Measured unit costs** (`unit_metrics`): cost per 1M tokens, and per seat tool the cost
  per assigned seat and per active user. Inputs are measured usage, measured activity and
  the subscription prices the customer entered.
* **Estimated value** (`estimate`): active user-days (measured) x minutes saved per active
  day / 60 x loaded hourly cost (both the customer's assumptions). It also gives the
  break-even minutes: the time a tool must save per active day to pay for itself, which
  needs only the hourly cost. Every input is labelled measured or assumed.

Cairn never supplies default assumptions for a real organization: until someone enters
them, there is no estimate. The demo workspace uses example inputs, labelled as such.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import ROUND_HALF_EVEN, Decimal

from sqlalchemy import distinct, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.adoption.demo import demo_adoption
from app.adoption.models import Seat, UserActivityDaily
from app.integrations.connectors import PROVIDER_NAMES, SEAT_PROVIDERS
from app.integrations.models import Integration
from app.spend.ledger import (
    Filters,
    Ledger,
    demo_directory,
    demo_subscriptions,
    load_directory,
    subscription_lines,
)
from app.spend.models import Subscription, SubscriptionTerm
from app.spend.service import breakdown

TOKEN_PRICED = ("input", "output", "cache_read", "cache_write")
MILLION = Decimal(1_000_000)
CENT = Decimal("0.01")
EXAMPLE = {"minutes": Decimal("15"), "rate": Decimal("70.00")}  # demo only, labelled

FORMULA = (
    "Estimated value = active user-days x minutes saved per active day / 60 x loaded hourly "
    "cost. Break-even minutes = tool cost / (active user-days x loaded hourly cost / 60)."
)
UNIT_METHOD = (
    "Cost per 1M tokens uses only token-priced cost (input, output and cache tokens) from the "
    "providers' cost line items, divided by the tokens the providers reported. Seat-tool cost "
    "comes from the subscriptions linked to that tool's integration (prices you entered, "
    "spread evenly over each billing period); active users and active user-days come from "
    "the tool's daily usage reports."
)


def cents(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_EVEN)


@dataclass
class TokenRate:
    key: str | None
    label: str
    token_cost: Decimal
    tokens: int

    @property
    def per_million(self) -> Decimal | None:
        return self.token_cost / self.tokens * MILLION if self.tokens else None


@dataclass
class SeatTool:
    name: str
    integration_id: uuid.UUID | None
    seats: int
    active_users: int
    active_user_days: int
    cost: Decimal | None  # None when no subscription is linked to the tool
    subscriptions: list[str] = field(default_factory=list)

    @property
    def per_seat(self) -> Decimal | None:
        return self.cost / self.seats if self.cost is not None and self.seats else None

    @property
    def per_active_user(self) -> Decimal | None:
        if self.cost is None or not self.active_users:
            return None
        return self.cost / self.active_users


def token_rates(
    ledger: Ledger, dimension: str, start: date, end: date
) -> tuple[TokenRate, list[TokenRate]]:
    # No comparison period: an empty one (start after end).
    none = (end + timedelta(1), start)
    rows = breakdown(ledger, dimension, Filters(source="usage"), start, end, *none)
    out = []
    for r in rows:
        priced = sum((r.split.get(t, Decimal(0)) for t in TOKEN_PRICED), Decimal(0))
        if priced or r.tokens:
            out.append(TokenRate(r.key, r.label, priced, r.tokens))
    total = TokenRate(
        None,
        "All usage",
        sum((r.token_cost for r in out), Decimal(0)),
        sum(r.tokens for r in out),
    )
    if dimension == "token_type":  # the split itself; the "All" row still sums everything
        out = [r for r in out if r.key in TOKEN_PRICED]
    return total, sorted(out, key=lambda r: -r.token_cost)


async def seat_tools(
    db: AsyncSession, org_id: uuid.UUID, start: date, end: date, today: date
) -> list[SeatTool]:
    integrations = list(
        (
            await db.execute(
                select(Integration)
                .where(Integration.org_id == org_id, Integration.provider.in_(SEAT_PROVIDERS))
                .order_by(Integration.created_at)
            )
        ).scalars()
    )
    if not integrations:
        return []
    directory = await load_directory(db, org_id)
    last = min(end, today)
    out = []
    for integration in integrations:
        seats = (
            await db.execute(
                select(func.count()).where(
                    Seat.integration_id == integration.id, Seat.status == "active"
                )
            )
        ).scalar_one()
        users, user_days = (
            await db.execute(
                select(
                    func.count(distinct(UserActivityDaily.external_user_id)), func.count()
                ).where(
                    UserActivityDaily.integration_id == integration.id,
                    UserActivityDaily.active.is_(True),
                    UserActivityDaily.day >= start,
                    UserActivityDaily.day <= last,
                )
            )
        ).one()
        subs = list(
            (
                await db.execute(
                    select(Subscription).where(
                        Subscription.org_id == org_id,
                        Subscription.integration_id == integration.id,
                    )
                )
            ).scalars()
        )
        cost: Decimal | None = None
        if subs:
            cost = Decimal(0)
            for sub in subs:
                terms = list(
                    (
                        await db.execute(
                            select(SubscriptionTerm).where(
                                SubscriptionTerm.subscription_id == sub.id
                            )
                        )
                    ).scalars()
                )
                lines = subscription_lines(sub, terms, start, last, directory)
                cost += sum((x.cost for x in lines), Decimal(0))
        out.append(
            SeatTool(
                name=f"{PROVIDER_NAMES[integration.provider]} · {integration.name}",
                integration_id=integration.id,
                seats=int(seats),
                active_users=int(users),
                active_user_days=int(user_days),
                cost=cost,
                subscriptions=sorted(s.name for s in subs),
            )
        )
    return out


def demo_seat_tools(org_id: str, start: date, end: date, today: date) -> list[SeatTool]:
    adoption = demo_adoption(org_id, start, end, today)
    sub, terms = demo_subscriptions(today)[0]  # the demo's coding assistant
    lines = subscription_lines(sub, terms, start, min(end, today), demo_directory())
    seats = adoption.seats
    return [
        SeatTool(
            name="GitHub Copilot (demo)",
            integration_id=None,
            seats=seats.total if seats else 0,
            active_users=seats.used_in_range if seats else 0,
            active_user_days=sum(d.active_users for d in adoption.daily if d.date <= today),
            cost=sum((x.cost for x in lines), Decimal(0)),
            subscriptions=[sub.name],
        )
    ]


@dataclass(frozen=True)
class Assumptions:
    minutes: Decimal  # saved per active user per active day
    rate: Decimal  # loaded hourly cost, USD
    version: int | None  # None for the demo's example inputs
    example: bool = False


@dataclass(frozen=True)
class ToolEstimate:
    tool: SeatTool
    hours_saved: Decimal
    value: Decimal
    break_even_minutes: Decimal | None

    @property
    def net(self) -> Decimal | None:
        return self.value - self.tool.cost if self.tool.cost is not None else None


def estimate_tool(tool: SeatTool, a: Assumptions) -> ToolEstimate:
    hours = Decimal(tool.active_user_days) * a.minutes / 60
    value = cents(hours * a.rate)
    break_even = None
    if tool.cost is not None and tool.active_user_days:
        break_even = (tool.cost / (Decimal(tool.active_user_days) * a.rate / 60)).quantize(
            Decimal("0.1"), rounding=ROUND_HALF_EVEN
        )
    return ToolEstimate(tool, hours.quantize(Decimal("0.1")), value, break_even)
