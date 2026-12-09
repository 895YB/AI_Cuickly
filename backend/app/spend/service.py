"""Cost workspace computations over the ledger: breakdowns, time series, explanation,
forecast, anomalies and budget status. Pure functions of (ledger, parameters)."""

from __future__ import annotations

import calendar
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import ROUND_HALF_EVEN, Decimal

from app.insights.explain import Explanation, ModelPeriod, explain
from app.spend.anomalies import Anomaly, Thresholds, detect
from app.spend.forecast import ForecastResult, forecast_period
from app.spend.ledger import (
    TOKEN_TYPES,
    Filters,
    Ledger,
    Line,
    TokenLine,
    daily_totals,
    key_of,
)
from app.spend.models import Budget

CENT = Decimal("0.01")
ZERO = Decimal(0)
TOP_SERIES = 6
OTHER = "__other__"


def cents(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_EVEN)


def usd(value: Decimal) -> str:
    return format(cents(value), "f")


def fmt(value: Decimal) -> str:
    sign = "-" if value < 0 else ""
    return f"{sign}${abs(cents(value)):,.2f}"


def in_range(lines: list[Line], start: date, end: date, filters: Filters) -> list[Line]:
    return [x for x in lines if start <= x.day <= end and filters.match(x)]


# ---------------------------------------------------------------- breakdown


@dataclass
class BreakdownRow:
    key: str | None
    label: str
    cost: Decimal
    previous: Decimal
    split: dict[str, Decimal]  # token type -> cost
    tokens: int


def breakdown(
    ledger: Ledger,
    dimension: str,
    filters: Filters,
    start: date,
    end: date,
    prev_start: date,
    prev_end: date,
) -> list[BreakdownRow]:
    key = key_of(dimension)
    rows: dict[str | None, BreakdownRow] = {}

    def row(k: str | None) -> BreakdownRow:
        if k not in rows:
            rows[k] = BreakdownRow(k, ledger.label(dimension, k), ZERO, ZERO, {}, 0)
        return rows[k]

    for line in in_range(ledger.lines, start, end, filters):
        r = row(key(line))
        r.cost += line.cost
        r.split[line.token_type] = r.split.get(line.token_type, ZERO) + line.cost
    for line in in_range(ledger.lines, prev_start, prev_end, filters):
        row(key(line)).previous += line.cost
    if dimension in ("provider", "model", "project", "team", "department", "token_type"):
        token_keys: dict[str, Callable[[TokenLine], str | None]] = {
            "provider": lambda t: t.provider,
            "model": lambda t: t.model,
            "project": lambda t: t.project_id,
            "team": lambda t: t.team_id,
            "department": lambda t: t.department_id,
            "token_type": lambda t: t.token_type,
        }
        token_key = token_keys[dimension]
        for t in ledger.tokens:
            if start <= t.day <= end and filters.match(t) and token_key(t) in rows:
                rows[token_key(t)].tokens += t.tokens
    return sorted(rows.values(), key=lambda r: (-r.cost, -r.previous, r.label))


# ---------------------------------------------------------------- time series


def bucket_start(day: date, interval: str) -> date:
    if interval == "week":
        return day - timedelta(day.weekday())
    if interval == "month":
        return day.replace(day=1)
    return day


def timeseries(
    ledger: Ledger, dimension: str, interval: str, filters: Filters, start: date, end: date
) -> tuple[list[tuple[str, str]], list[tuple[date, dict[str, Decimal]]]]:
    """Series (key, label) for the top values plus "Other", and points per bucket."""
    key = key_of(dimension)
    lines = in_range(ledger.lines, start, end, filters)
    totals: dict[str | None, Decimal] = defaultdict(Decimal)
    for line in lines:
        totals[key(line)] += line.cost
    ranked = [k for k, _ in sorted(totals.items(), key=lambda kv: -kv[1])]
    top = ranked[:TOP_SERIES]
    series_keys = {k: ("__none__" if k is None else k) for k in top}
    has_other = len(ranked) > len(top)
    points: dict[date, dict[str, Decimal]] = {}
    day = start
    while day <= end:
        points.setdefault(bucket_start(day, interval), {})
        day += timedelta(1)
    for line in lines:
        k = key(line)
        name = series_keys.get(k, OTHER)
        bucket = points[bucket_start(line.day, interval)]
        bucket[name] = bucket.get(name, ZERO) + line.cost
    series = [(series_keys[k], ledger.label(dimension, k)) for k in top]
    if has_other:
        series.append((OTHER, f"Other ({len(ranked) - len(top)})"))
    return series, sorted(points.items())


# ---------------------------------------------------------------- explanation


@dataclass
class ExplainResult:
    explanation: Explanation
    sentence: str
    movers: list[tuple[str, Decimal, Decimal]]  # (label, previous, current) by model or tool


def _periods(
    ledger: Ledger, filters: Filters, start: date, end: date
) -> tuple[dict[str, ModelPeriod], dict[str, ModelPeriod], dict[str, Decimal]]:
    spend: dict[str, Decimal] = defaultdict(Decimal)
    seat_spend: dict[str, Decimal] = defaultdict(Decimal)
    seat_days: dict[str, Decimal] = defaultdict(Decimal)
    by_item: dict[str, Decimal] = defaultdict(Decimal)
    for line in in_range(ledger.lines, start, end, filters):
        if line.source == "subscription":
            seat_spend[line.tool] += line.cost
            seat_days[line.tool] += line.units
            by_item[line.tool] += line.cost
            continue
        model = line.model or "Other charges"
        spend[f"{line.provider}|{model}|{line.token_type}"] += line.cost
        by_item[f"{ledger.label('provider', line.provider)} · {model}"] += line.cost
    tokens: dict[str, Decimal] = defaultdict(Decimal)
    for t in ledger.tokens:
        if start <= t.day <= end and filters.match(t):
            tokens[f"{t.provider}|{t.model}|{t.token_type}"] += t.tokens
    usage = {k: ModelPeriod(spend=v, tokens=tokens.get(k, ZERO)) for k, v in spend.items()}
    seats = {k: ModelPeriod(spend=v, tokens=seat_days[k]) for k, v in seat_spend.items()}
    return usage, seats, by_item


EFFECT_NAMES = {
    "volume": "usage volume (more or fewer tokens)",
    "mix": "a shift in which models and token types were used",
    "price": "price per token",
    "new": "models or charges that were not used before",
    "discontinued": "models or charges that are no longer used",
    "seats_count": "a change in subscription seats",
    "seats_price": "subscription price changes",
}


def sentence(e: Explanation, base: tuple[date, date], current: tuple[date, date]) -> str:
    change = e.change
    days_n = (current[1] - current[0]).days + 1
    span = (
        f"the previous {days_n} days"
        if base[1] == current[0] - timedelta(1)
        else (f"{base[0].isoformat()} to {base[1].isoformat()}")
    )
    if change == 0:
        return f"Spend was unchanged compared with {span}."
    direction = "rose" if change > 0 else "fell"
    pct = f" ({abs(change) / e.previous * 100:.1f}%)" if e.previous else ""
    effects = {k: v for k, v in e.effects().items() if v != 0}
    driver, amount = max(effects.items(), key=lambda kv: abs(kv[1]))
    signed = f"+{fmt(amount)}" if amount >= 0 else fmt(amount)
    text = (
        f"Spend {direction} {fmt(abs(change))}{pct} compared with {span}. "
        f"The largest driver was {EFFECT_NAMES[driver]} ({signed})."
    )
    rest = sorted(((k, v) for k, v in effects.items() if k != driver), key=lambda kv: -abs(kv[1]))
    if rest and abs(rest[0][1]) >= abs(change) * Decimal("0.2"):
        k, v = rest[0]
        name = EFFECT_NAMES[k][0].upper() + EFFECT_NAMES[k][1:]
        text += f" {name} added {'+' if v >= 0 else ''}{fmt(v)}."
    return text


def explain_change(
    ledger: Ledger, filters: Filters, base: tuple[date, date], current: tuple[date, date]
) -> ExplainResult:
    usage0, seats0, items0 = _periods(ledger, filters, *base)
    usage1, seats1, items1 = _periods(ledger, filters, *current)
    e = explain(usage0, usage1, seats0, seats1)
    names = set(items0) | set(items1)
    movers = sorted(
        ((n, cents(items0.get(n, ZERO)), cents(items1.get(n, ZERO))) for n in names),
        key=lambda m: -abs(m[2] - m[1]),
    )[:8]
    return ExplainResult(e, sentence(e, base, current), movers)


# ---------------------------------------------------------------- forecast


def month_bounds(day: date) -> tuple[date, date]:
    return day.replace(day=1), day.replace(day=calendar.monthrange(day.year, day.month)[1])


def quarter_bounds(day: date) -> tuple[date, date]:
    first_month = 3 * ((day.month - 1) // 3) + 1
    start = date(day.year, first_month, 1)
    end_month = first_month + 2
    return start, date(day.year, end_month, calendar.monthrange(day.year, end_month)[1])


def forecast(
    ledger: Ledger, filters: Filters, period: tuple[date, date], today: date
) -> ForecastResult:
    lines = [x for x in ledger.lines if filters.match(x)]
    variable = daily_totals(x for x in lines if x.source == "usage")
    fixed = daily_totals(x for x in lines if x.source == "subscription")
    return forecast_period(variable, fixed, period[0], period[1], today - timedelta(1))


HISTORY_DAYS = 240  # enough for the 56-day season, 21-day warm-up and the backtest replays


def forecast_window(period_start: date) -> date:
    return period_start - timedelta(HISTORY_DAYS)


# ---------------------------------------------------------------- anomalies

ANOMALY_DIMENSIONS = ("provider", "model", "project")


def anomalies(ledger: Ledger, start: date, end: date, thresholds: Thresholds) -> list[Anomaly]:
    found: list[Anomaly] = []
    usage = [x for x in ledger.lines if x.source == "usage"]
    for dimension in ANOMALY_DIMENSIONS:
        key = key_of(dimension)
        series: dict[str, dict[date, Decimal]] = defaultdict(lambda: defaultdict(Decimal))
        labels: dict[str, str] = {}
        for line in usage:
            k = key(line)
            if k is None:
                continue
            series[k][line.day] += line.cost
            labels[k] = ledger.label(dimension, k)
        found += detect(dimension, series, labels, start, end, thresholds)
    return sorted(found, key=lambda a: (a.day, abs(a.delta)), reverse=True)


# ---------------------------------------------------------------- budgets


def budget_filters(budget: Budget) -> Filters:
    ref = budget.scope_ref
    return {
        "org": Filters(),
        "department": Filters(department_id=ref),
        "team": Filters(team_id=ref),
        "project": Filters(project_id=ref),
        "provider": Filters(provider=ref),
        "model": Filters(model=ref),
    }[budget.scope_type]


def budget_period(budget: Budget, today: date) -> tuple[date, date]:
    return quarter_bounds(today) if budget.period == "quarterly" else month_bounds(today)


@dataclass
class BudgetStatus:
    period: tuple[date, date]
    actual: Decimal
    forecast: ForecastResult
    used_pct: Decimal
    forecast_pct: Decimal
    state: str  # ok | warning | over | at_risk
    crossed: list[int]  # thresholds already reached


def budget_status(ledger: Ledger, budget: Budget, today: date) -> BudgetStatus:
    period = budget_period(budget, today)
    filters = budget_filters(budget)
    f = forecast(ledger, filters, period, today)
    actual = cents(
        sum(
            (x.cost for x in in_range(ledger.lines, period[0], min(today, period[1]), filters)),
            ZERO,
        )
    )
    used = actual / budget.amount * 100 if budget.amount else ZERO
    forecast_pct = f.point / budget.amount * 100 if budget.amount else ZERO
    crossed = sorted(t for t in budget.thresholds if used >= t)
    if used >= 100:
        state = "over"
    elif forecast_pct > 100:
        state = "at_risk"
    elif crossed:
        state = "warning"
    else:
        state = "ok"
    return BudgetStatus(
        period,
        actual,
        f,
        used.quantize(Decimal("0.1")),
        forecast_pct.quantize(Decimal("0.1")),
        state,
        crossed,
    )


TOKEN_ORDER = TOKEN_TYPES
