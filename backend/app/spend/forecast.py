"""End-of-period forecast with a backtested range (docs/phase-1/04-architecture.md §7.2).

    forecast = actual to date
             + sum over remaining days of (run rate x day-of-week factor)
             + known fixed charges for the remaining days (subscriptions)

- Run rate: exponentially weighted mean (alpha = 2 / (14 + 1)) of the last 14 complete days,
  after dividing each day by its day-of-week factor.
- Day-of-week factor: mean spend on that weekday / mean spend, over the last 8 weeks; 1.0 for
  every day until there are 2 full weeks of history.
- Range: the method is replayed at every earlier day it could have been used ("backtest"), for
  the same number of days ahead. The 10th and 90th percentiles of its relative errors widen the
  remaining-days forecast into a low/high band. MAPE (mean absolute percentage error) of the
  same replay is reported. With fewer than 10 replays the band falls back to 1.5 standard
  deviations of daily spend, scaled by the square root of the days ahead, and says so.

Only complete days are used: a partially reported today is forecast, never counted as actual.
Everything here is an estimate and is labelled that way wherever it is shown.
"""

from __future__ import annotations

import math
import statistics
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import ROUND_HALF_EVEN, Decimal

CENT = Decimal("0.01")
EWMA_DAYS = 14
ALPHA = 2 / (EWMA_DAYS + 1)
SEASON_DAYS = 56
MIN_SEASON_DAYS = 14
MIN_ORIGIN_HISTORY = 21
MIN_ORIGINS = 10
MAX_ORIGINS = 120
METHOD = (
    "Spend to date plus a 14-day exponentially weighted daily run rate, adjusted for the "
    "day of the week, for each remaining day, corrected by the median of this method's own "
    "past errors over the same horizon. Known subscription charges are added exactly. "
    "The range is the 10th to 90th percentile of those past errors."
)


@dataclass(frozen=True)
class Backtest:
    horizon_days: int
    origins: int
    mape: float | None  # fraction, e.g. 0.083 = 8.3%
    q10: float
    q90: float
    q50: float = 0.0  # median error; the forecast is corrected by it


@dataclass(frozen=True)
class ForecastResult:
    period_start: date
    period_end: date
    data_through: date
    actual: Decimal  # complete days in the period, through data_through
    remaining_variable: Decimal  # forecast for the remaining days, usage only
    remaining_fixed: Decimal  # known subscription charges for the remaining days
    point: Decimal
    low: Decimal
    high: Decimal
    method: str = METHOD
    band: str = "backtest"  # backtest | fallback | none
    backtest: Backtest | None = None
    params: dict[str, float | int] = field(default_factory=dict)


def _cents(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_EVEN)


def _dense(series: dict[date, Decimal], start: date, end: date) -> list[float]:
    return [float(series.get(start + timedelta(i), 0)) for i in range((end - start).days + 1)]


def dow_factors(series: dict[date, Decimal], as_of: date) -> dict[int, float]:
    """Weekday factors from the SEASON_DAYS ending at as_of (inclusive)."""
    start = as_of - timedelta(SEASON_DAYS - 1)
    first = min((d for d, v in series.items() if v), default=None)
    if first is None:
        return dict.fromkeys(range(7), 1.0)
    start = max(start, first)
    if (as_of - start).days + 1 < MIN_SEASON_DAYS:
        return dict.fromkeys(range(7), 1.0)
    by_day: dict[int, list[float]] = {w: [] for w in range(7)}
    for i in range((as_of - start).days + 1):
        d = start + timedelta(i)
        by_day[d.weekday()].append(float(series.get(d, 0)))
    overall = statistics.fmean(v for vals in by_day.values() for v in vals)
    if overall <= 0:
        return dict.fromkeys(range(7), 1.0)
    return {w: (statistics.fmean(v) / overall if v else 1.0) or 1.0 for w, v in by_day.items()}


def run_rate(series: dict[date, Decimal], as_of: date, factors: dict[int, float]) -> float:
    """Deseasonalized EWMA of the last EWMA_DAYS days ending at as_of (oldest first)."""
    rate: float | None = None
    for i in range(EWMA_DAYS - 1, -1, -1):
        d = as_of - timedelta(i)
        value = float(series.get(d, 0)) / (factors[d.weekday()] or 1.0)
        rate = value if rate is None else ALPHA * value + (1 - ALPHA) * rate
    return rate or 0.0


def predict(series: dict[date, Decimal], as_of: date, horizon: int) -> float:
    """Forecast of total spend over the `horizon` days after as_of."""
    factors = dow_factors(series, as_of)
    rate = run_rate(series, as_of, factors)
    return sum(rate * factors[(as_of + timedelta(k)).weekday()] for k in range(1, horizon + 1))


def _quantile(values: list[float], q: float) -> float:
    ordered = sorted(values)
    pos = (len(ordered) - 1) * q
    lo, hi = math.floor(pos), math.ceil(pos)
    return ordered[lo] + (ordered[hi] - ordered[lo]) * (pos - lo)


def backtest(series: dict[date, Decimal], data_through: date, horizon: int) -> Backtest | None:
    """Replay the method at earlier days, `horizon` days ahead, against what happened."""
    first = min((d for d, v in series.items() if v), default=None)
    if first is None or horizon < 1:
        return None
    errors: list[float] = []
    absolute: list[float] = []
    origin = data_through - timedelta(horizon)
    earliest = first + timedelta(MIN_ORIGIN_HISTORY - 1)
    while origin >= earliest and len(errors) < MAX_ORIGINS:
        predicted = predict(series, origin, horizon)
        actual = sum(_dense(series, origin + timedelta(1), origin + timedelta(horizon)))
        if predicted > 0:
            errors.append(actual / predicted - 1)
        if actual > 0:
            absolute.append(abs(actual - predicted) / actual)
        origin -= timedelta(1)
    if len(errors) < MIN_ORIGINS:
        return None
    return Backtest(
        horizon_days=horizon,
        origins=len(errors),
        mape=statistics.fmean(absolute) if absolute else None,
        q10=_quantile(errors, 0.10),
        q90=_quantile(errors, 0.90),
        q50=_quantile(errors, 0.50),
    )


def forecast_period(
    variable: dict[date, Decimal],
    fixed: dict[date, Decimal],
    period_start: date,
    period_end: date,
    data_through: date,
) -> ForecastResult:
    """Forecast total spend for [period_start, period_end].

    `variable` is usage spend per day (any history, the more the better); `fixed` is known
    subscription spend per day, which is exact for every day of the period.
    """
    data_through = min(data_through, period_end)
    actual_end = data_through if data_through >= period_start else period_start - timedelta(1)
    actual = sum(
        (
            variable.get(d, Decimal(0)) + fixed.get(d, Decimal(0))
            for d in _days(period_start, actual_end)
        ),
        Decimal(0),
    )
    remaining_days = _days(actual_end + timedelta(1), period_end)
    horizon = len(remaining_days)
    remaining_fixed = sum((fixed.get(d, Decimal(0)) for d in remaining_days), Decimal(0))
    if horizon == 0:
        total = _cents(actual)
        return ForecastResult(
            period_start, period_end, data_through, total, Decimal(0), Decimal(0),
            total, total, total, band="none",
        )  # fmt: skip
    raw = predict(variable, actual_end, horizon) if horizon else 0.0
    point_var = raw
    bt = backtest(variable, actual_end, horizon)
    if bt is not None:
        # The errors are actual / predicted - 1 at earlier days. Correcting by their median
        # removes a steady bias (for example from growth), and q10 <= q50 <= q90 keeps the
        # corrected point inside the band.
        point_var = raw * (1 + bt.q50)
        low_var, high_var, band = raw * (1 + bt.q10), raw * (1 + bt.q90), "backtest"
    else:
        recent = _dense(variable, actual_end - timedelta(13), actual_end)
        spread = statistics.pstdev(recent) if len(recent) > 1 else 0.0
        width = 1.5 * spread * math.sqrt(horizon)
        low_var, high_var, band = point_var - width, point_var + width, "fallback"
    low_var = max(0.0, low_var)
    high_var = max(high_var, point_var)
    low_var = min(low_var, point_var)

    def money(x: float) -> Decimal:
        return Decimal(str(round(x, 6)))

    return ForecastResult(
        period_start=period_start,
        period_end=period_end,
        data_through=actual_end,
        actual=_cents(actual),
        remaining_variable=_cents(money(point_var)),
        remaining_fixed=_cents(remaining_fixed),
        point=_cents(actual + money(point_var) + remaining_fixed),
        low=_cents(actual + money(low_var) + remaining_fixed),
        high=_cents(actual + money(high_var) + remaining_fixed),
        band=band,
        backtest=bt,
        params={"ewma_days": EWMA_DAYS, "season_days": SEASON_DAYS, "min_origins": MIN_ORIGINS},
    )


def _days(start: date, end: date) -> list[date]:
    return [start + timedelta(i) for i in range(max(0, (end - start).days + 1))]
