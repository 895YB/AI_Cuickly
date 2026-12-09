"""The Optimization rules (docs/phase-1/04-architecture.md §7.4). Pure functions: data in,
findings out. Every finding carries its formula, every input with its value and source, and
the evidence behind it. A model switch is always a candidate to evaluate, never a promise.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_EVEN, Decimal
from typing import Any

CENT = Decimal("0.01")
MILLION = Decimal(1_000_000)
PRICED_TYPES = ("input", "output", "cache_read", "cache_write")
MIN_MEASURED_TOKENS = 100_000  # a measured rate needs at least this many tokens of a type


def cents(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_EVEN)


def money(value: Decimal) -> str:
    return f"${cents(value):,.2f}"


def per_m(value: Decimal) -> str:
    """USD per 1M tokens: at least two decimals, at most four, no trailing zeros past two."""
    whole, _, frac = f"{value:,.4f}".partition(".")
    return f"${whole}.{frac.rstrip('0').ljust(2, '0')} per 1M tokens"


@dataclass
class Finding:
    rule_key: str
    entity_key: str
    title: str
    kind: str  # savings | hygiene | risk
    confidence: str  # high | medium | low
    savings: Decimal | None
    formula: str
    assumptions: list[dict[str, str]]
    evidence: list[dict[str, str]]
    current_monthly_cost: Decimal | None = None
    team_id: str | None = None
    people_evidence: bool = False  # evidence names people: hidden from roles without members:read


def _input(name: str, value: str, source: str) -> dict[str, str]:
    return {"name": name, "value": value, "source": source}


# ---------------------------------------------------------------- seats


@dataclass
class SeatInfo:
    login: str
    last_active: date | None
    assigned: date | None


@dataclass
class SeatTool:
    key: str  # integration id, or "demo"
    name: str
    category: str  # e.g. coding_assistant
    seats: list[SeatInfo]
    seat_price: Decimal | None  # per seat per month
    price_source: str  # where the price comes from
    synced: str  # e.g. "synced 2026-12-09 06:00 UTC"
    monthly_cost: Decimal | None


def _unused(seat: SeatInfo, cutoff: date) -> bool:
    if seat.last_active is None:
        return seat.assigned is None or seat.assigned < cutoff
    return seat.last_active < cutoff


def unused_seats(tools: list[SeatTool], days: int, today: date) -> list[Finding]:
    cutoff = today - timedelta(days)
    out = []
    for tool in tools:
        idle = [s for s in tool.seats if _unused(s, cutoff)]
        if not idle:
            continue
        n = len(idle)
        savings = tool.seat_price * n if tool.seat_price is not None else None
        out.append(
            Finding(
                rule_key="unused_seats",
                entity_key=f"seat-tool:{tool.key}",
                title=f"Reclaim {n} unused {tool.name} seat{'s' if n != 1 else ''}",
                kind="savings",
                confidence="high" if savings is not None else "medium",
                savings=cents(savings) if savings is not None else None,
                formula="unused seats × seat price per month",
                assumptions=[
                    _input(
                        "Unused seats",
                        str(n),
                        f"{tool.name}: no activity for {days} days or more ({tool.synced})",
                    ),
                    _input(
                        "Seat price per month",
                        money(tool.seat_price) if tool.seat_price is not None else "Unknown",
                        tool.price_source,
                    ),
                    _input("Inactivity threshold", f"{days} days", "Optimization settings"),
                ],
                evidence=[
                    {
                        "label": s.login,
                        "detail": f"Last active {s.last_active.isoformat()}"
                        if s.last_active
                        else "No recorded activity"
                        + (f", assigned {s.assigned.isoformat()}" if s.assigned else ""),
                    }
                    for s in sorted(idle, key=lambda s: (s.last_active or date.min, s.login))
                ],
                current_monthly_cost=tool.monthly_cost,
                people_evidence=True,
            )
        )
    return out


def duplicate_seats(tools: list[SeatTool]) -> list[Finding]:
    """The same login holds active seats in two or more tools of the same category."""
    by_category: dict[str, list[SeatTool]] = defaultdict(list)
    for t in tools:
        by_category[t.category].append(t)
    out = []
    for category, group in by_category.items():
        if len(group) < 2:
            continue
        holders: dict[str, list[SeatTool]] = defaultdict(list)
        for t in group:
            for s in t.seats:
                holders[s.login.lower()].append(t)
        dupes = {login: ts for login, ts in holders.items() if len(ts) > 1}
        if not dupes:
            continue
        extra = sum(len(ts) - 1 for ts in dupes.values())
        prices = [t.seat_price for t in group]
        cheapest = min(p for p in prices if p is not None) if any(prices) else None
        savings = cheapest * extra if cheapest is not None else None
        names = ", ".join(t.name for t in group)
        out.append(
            Finding(
                rule_key="duplicate_tools",
                entity_key=f"duplicate-seats:{category}",
                title=f"{len(dupes)} people hold seats in more than one tool ({names})",
                kind="savings",
                confidence="high" if savings is not None else "medium",
                savings=cents(savings) if savings is not None else None,
                formula="duplicate seats × cheapest seat price per month",
                assumptions=[
                    _input(
                        "Duplicate seats",
                        str(extra),
                        "Same login with an active seat in each tool (seat lists from the "
                        "providers)",
                    ),
                    _input(
                        "Cheapest seat price per month",
                        money(cheapest) if cheapest is not None else "Unknown",
                        "Subscriptions linked to these tools (entered)",
                    ),
                ],
                evidence=[
                    {"label": login, "detail": ", ".join(t.name for t in ts)}
                    for login, ts in sorted(dupes.items())
                ],
                people_evidence=True,
            )
        )
    return out


@dataclass
class AppSpend:
    app_id: str
    name: str
    category: str
    status: str
    monthly_spend: Decimal


CATEGORY_LABEL = {
    "coding_assistant": "coding assistants",
    "chat_assistant": "chat assistants",
    "agent_platform": "agent platforms",
}


def overlapping_apps(apps: list[AppSpend]) -> list[Finding]:
    """Two or more apps in use in the same category. The overlap in users is unknown, so
    no saving is estimated: it is a prompt to review, with each app's cost shown."""
    by_category: dict[str, list[AppSpend]] = defaultdict(list)
    for a in apps:
        if (
            a.category in CATEGORY_LABEL
            and a.status in ("approved", "under_review")
            and a.monthly_spend > 0
        ):
            by_category[a.category].append(a)
    out = []
    for category, group in by_category.items():
        if len(group) < 2:
            continue
        group.sort(key=lambda a: -a.monthly_spend)
        names = " and ".join(a.name for a in group[:3]) + (" and more" if len(group) > 3 else "")
        out.append(
            Finding(
                rule_key="duplicate_tools",
                entity_key=f"overlap:{category}:" + ",".join(sorted(a.app_id for a in group)),
                title=f"{len(group)} {CATEGORY_LABEL[category]} in use: {names}",
                kind="savings",
                confidence="low",
                savings=None,
                formula="no estimate: consolidating saves up to the cost of the tools you stop, "
                "depending on how many people use both",
                assumptions=[
                    _input(
                        f"{a.name}, last 30 days",
                        money(a.monthly_spend),
                        "App registry: spend of its linked integrations and subscriptions",
                    )
                    for a in group
                ]
                + [_input("People using both", "Not known", "Cairn has no per-person data")],
                evidence=[
                    {
                        "label": a.name,
                        "detail": f"{a.status.replace('_', ' ')}, category "
                        f"{category.replace('_', ' ')}",
                    }
                    for a in group
                ],
                current_monthly_cost=sum((a.monthly_spend for a in group), Decimal(0)),
            )
        )
    return out


# ---------------------------------------------------------------- API keys


@dataclass
class KeyInfo:
    name: str
    last_used: date | None


@dataclass
class KeyGroup:
    key: str  # integration id
    name: str  # integration label
    keys: list[KeyInfo]
    synced: str


def idle_keys(groups: list[KeyGroup], days: int, today: date) -> list[Finding]:
    cutoff = today - timedelta(days)
    out = []
    for g in groups:
        idle = [k for k in g.keys if k.last_used is None or k.last_used < cutoff]
        if not idle:
            continue
        n = len(idle)
        out.append(
            Finding(
                rule_key="idle_keys",
                entity_key=f"idle-keys:{g.key}",
                title=f"{n} API key{'s' if n != 1 else ''} unused for {days} days in {g.name}",
                kind="hygiene",
                confidence="high",
                savings=None,
                formula="keys with no usage in the last N days (security hygiene, not a saving)",
                assumptions=[
                    _input("Idle keys", str(n), f"{g.name}: keys and usage by key ({g.synced})"),
                    _input("Idle threshold (N)", f"{days} days", "Optimization settings"),
                ],
                evidence=[
                    {
                        "label": k.name,
                        "detail": f"Last used {k.last_used.isoformat()}"
                        if k.last_used
                        else "No usage in the data Cairn has",
                    }
                    for k in sorted(idle, key=lambda k: (k.last_used or date.min, k.name))
                ],
            )
        )
    return out


# ---------------------------------------------------------------- model mix


@dataclass
class Rate:
    label: str  # the model's name as shown
    per_m: dict[str, Decimal]  # token type -> USD per 1M tokens
    source: str
    catalog: bool
    family: str | None = None


@dataclass
class Workload:
    project_key: str | None
    project_label: str
    team_id: str | None
    provider: str
    provider_label: str
    model: str
    cost: Decimal  # token-priced cost over the window
    tokens: dict[str, int]  # by token type


def workload_cost(tokens: dict[str, int], rate: Rate) -> Decimal | None:
    total = Decimal(0)
    for t, n in tokens.items():
        if not n:
            continue
        price = rate.per_m.get(t)
        if price is None:
            return None  # a token type the rate does not cover
        total += Decimal(n) * price / MILLION
    return total


def model_mix(
    workloads: list[Workload],
    rates: dict[tuple[str, str], Rate],  # keyed by (provider, lowercased model)
    min_usd: Decimal,
    min_pct: int,
    window_days: int,
) -> list[Finding]:
    out = []
    for w in workloads:
        monthly = w.cost * 30 / window_days
        if monthly < min_usd or w.cost <= 0:
            continue
        current = rates.get((w.provider, w.model.lower()))
        best: tuple[Decimal, str, Rate, Decimal] | None = None
        for (provider, model), rate in rates.items():
            if provider != w.provider or model == w.model.lower():
                continue
            if current and current.family and rate.family and current.family != rate.family:
                continue
            cost_b = workload_cost(w.tokens, rate)
            if cost_b is None:
                continue
            saving = w.cost - cost_b
            if saving <= 0 or saving * 100 < w.cost * min_pct:
                continue
            if best is None or saving > best[0]:
                best = (saving, rate.label, rate, cost_b)
        if best is None:
            continue
        saving, model_b, rate_b, cost_b = best
        catalog_both = rate_b.catalog and current is not None and current.catalog
        token_text = ", ".join(f"{t.replace('_', ' ')} {n:,}" for t, n in w.tokens.items() if n)
        assumptions = [
            _input(
                f"Tokens on {w.model}, last {window_days} days",
                token_text,
                f"{w.provider_label} usage reports (measured)",
            ),
            _input(
                f"Cost on {w.model}, last {window_days} days",
                money(w.cost),
                f"{w.provider_label} cost reports (measured)",
            ),
        ]
        assumptions += [
            _input(f"{model_b} price, {t.replace('_', ' ')}", per_m(p), rate_b.source)
            for t, p in rate_b.per_m.items()
            if w.tokens.get(t)
        ]
        assumptions.append(
            _input(
                f"Same tokens on {model_b}, last {window_days} days",
                money(cost_b),
                "Computed: tokens × price, per token type",
            )
        )
        assumptions.append(
            _input("Quality", "Not compared", "Evaluate on your own tasks before switching")
        )
        out.append(
            Finding(
                rule_key="model_mix",
                entity_key=f"model-mix:{w.project_key or 'unattributed'}:{w.provider}:{w.model}",
                title=f"Evaluate {model_b} for {w.project_label} (now {w.model})",
                kind="savings",
                confidence="medium" if catalog_both else "low",
                savings=cents(saving * 30 / window_days),
                formula=f"(cost on {w.model} − same tokens priced on {model_b}) "
                f"× 30 / {window_days}",
                assumptions=assumptions,
                evidence=[
                    {
                        "label": f"{w.project_label} · {w.model}",
                        "detail": f"{money(w.cost)} over the last {window_days} days",
                    },
                    {
                        "label": "Candidate only",
                        "detail": "A cheaper model may not do the same job. Cairn never "
                        "switches models.",
                    },
                ],
                current_monthly_cost=cents(monthly),
                team_id=w.team_id,
            )
        )
    return out


# ---------------------------------------------------------------- budgets


@dataclass
class BudgetRisk:
    budget_id: str
    name: str
    amount: Decimal
    period_start: date
    period_end: date
    actual: Decimal
    point: Decimal
    low: Decimal
    high: Decimal
    method: str
    team_id: str | None


def budget_risk(items: list[BudgetRisk]) -> list[Finding]:
    out = []
    for b in items:
        if b.point <= b.amount and b.actual <= b.amount:
            continue
        overrun = max(b.point, b.actual) - b.amount
        out.append(
            Finding(
                rule_key="budget_risk",
                entity_key=f"budget:{b.budget_id}:{b.period_start.isoformat()}",
                title=f"{b.name} is forecast to exceed its budget by {money(overrun)}",
                kind="risk",
                confidence="high" if b.low > b.amount or b.actual > b.amount else "medium",
                savings=None,
                formula="forecast for the period − budget (the forecast is an estimate)",
                assumptions=[
                    _input("Budget", money(b.amount), f"Budget “{b.name}” (entered)"),
                    _input(
                        f"Spent {b.period_start.isoformat()} to date",
                        money(b.actual),
                        "Cost ledger (measured)",
                    ),
                    _input(
                        "Forecast for the period",
                        f"{money(b.point)} (range {money(b.low)} to {money(b.high)})",
                        f"Estimated. {b.method}",
                    ),
                ],
                evidence=[
                    {
                        "label": "Period",
                        "detail": f"{b.period_start.isoformat()} to {b.period_end.isoformat()}",
                    }
                ],
                team_id=b.team_id,
            )
        )
    return out


def synced_text(when: datetime | None) -> str:
    return f"synced {when:%Y-%m-%d %H:%M} UTC" if when else "not synced yet"


@dataclass
class Inputs:
    """Everything the rules need, gathered by app.optimize.service."""

    today: date
    seat_tools: list[SeatTool] = field(default_factory=list)
    apps: list[AppSpend] = field(default_factory=list)
    key_groups: list[KeyGroup] = field(default_factory=list)
    workloads: list[Workload] = field(default_factory=list)
    rates: dict[tuple[str, str], Rate] = field(default_factory=dict)
    budgets: list[BudgetRisk] = field(default_factory=list)
    window_days: int = 30
    settings: dict[str, Any] = field(default_factory=dict)


def run_rules(i: Inputs) -> list[Finding]:
    s = i.settings
    return [
        *unused_seats(i.seat_tools, s["unused_seat_days"], i.today),
        *duplicate_seats(i.seat_tools),
        *overlapping_apps(i.apps),
        *idle_keys(i.key_groups, s["idle_key_days"], i.today),
        *model_mix(
            i.workloads, i.rates, s["model_mix_min_usd"], s["model_mix_min_pct"], i.window_days
        ),
        *budget_risk(i.budgets),
    ]
