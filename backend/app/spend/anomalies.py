"""Anomaly detection on daily spend (docs/phase-1/04-architecture.md §7.3).

For each dimension value (a provider, a model, a project, ...) and day d:

    f(w)     = day-of-week factor: median spend on weekday w / median of all days, over the
               previous 56 days (medians, so one spike does not skew its weekday)
    adjusted = spend / f(weekday), for each of the 28 days before d
    baseline = median(adjusted) x f(weekday of d)
    MAD      = median absolute deviation of the adjusted 28 days
    z        = (spend_d / f(weekday of d) - median(adjusted)) / (1.4826 x MAD)

The weekday adjustment keeps an ordinary quiet weekend from looking like a drop (and a
busy Monday from looking like a spike) when a team's usage follows the working week.

A day is an anomaly when |z| >= z_threshold (default 3.5) AND the difference from the baseline
is at least max(min_usd, min_pct x baseline) (defaults $50 and 10%). Both conditions keep
noise and tiny amounts out. When the 28 days are perfectly flat (MAD = 0) any difference
counts as extreme, and the dollar/percent floor alone decides.

A value is only checked once it has existed (first non-zero day) for at least 28 days, so a
newly adopted model is not flagged on its first day; the change explanation's "new" bucket
covers that. Results are recomputed on request from the same inputs and parameters, so they
can always be reproduced.
"""

from __future__ import annotations

import math
import statistics
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

WINDOW = 28
SEASON_DAYS = 56
MIN_FACTOR = 0.05  # a weekday with almost no usage still divides safely
MIN_HISTORY = 28  # a full window of the value's own history
WEEKLY_PATTERN = 1.3  # busiest weekday at least 30% above the quietest
MAD_SCALE = 1.4826


@dataclass(frozen=True)
class Thresholds:
    z: float = 3.5
    min_usd: Decimal = Decimal("50")
    min_pct: Decimal = Decimal("0.10")


@dataclass(frozen=True)
class Anomaly:
    dimension: str
    key: str
    label: str
    day: date
    actual: Decimal
    baseline: Decimal
    z: float | None  # None when the baseline was perfectly flat
    direction: str  # spike | drop

    @property
    def delta(self) -> Decimal:
        return self.actual - self.baseline


_SCAN = object()  # weekday_factors: find the first non-zero day itself


def weekday_factors(
    values: dict[date, Decimal] | dict[date, float],
    as_of: date,
    first: date | object | None = _SCAN,
) -> dict[int, float]:
    """Robust day-of-week factors from the SEASON_DAYS ending at as_of. All 1.0 until there
    are four full weeks of history, and when there is no clear weekly pattern (factors
    estimated from noise would only add noise). `first` (the first non-zero day) can be
    passed in when it is already known, to save a scan of the whole series."""
    if first is _SCAN:
        first = min((d for d, v in values.items() if v), default=None)
    if not (first is None or isinstance(first, date)):
        raise TypeError("first must be a date or None")
    start = as_of - timedelta(SEASON_DAYS - 1)
    if first is None or (as_of - max(start, first)).days + 1 < MIN_HISTORY:
        return dict.fromkeys(range(7), 1.0)
    start = max(start, first)
    days = [start + timedelta(i) for i in range((as_of - start).days + 1)]
    overall = statistics.median(float(values.get(d, 0)) for d in days)
    if overall <= 0:
        return dict.fromkeys(range(7), 1.0)
    factors = {
        w: max(
            MIN_FACTOR,
            statistics.median(float(values.get(d, 0)) for d in days if d.weekday() == w) / overall,
        )
        for w in range(7)
    }
    if max(factors.values()) < WEEKLY_PATTERN * min(factors.values()):
        return dict.fromkeys(range(7), 1.0)
    return factors


def detect(
    dimension: str,
    series: dict[str, dict[date, Decimal]],
    labels: dict[str, str],
    start: date,
    end: date,
    thresholds: Thresholds = Thresholds(),
) -> list[Anomaly]:
    out: list[Anomaly] = []
    for key, raw in series.items():
        first = min((d for d, v in raw.items() if v), default=None)
        if first is None:
            continue
        values = {d: float(v) for d, v in raw.items()}  # convert once, not per day
        day = max(start, first + timedelta(MIN_HISTORY))
        while day <= end:
            factors = weekday_factors(values, day - timedelta(1), first)
            window = []
            for i in range(1, WINDOW + 1):
                d = day - timedelta(i)
                window.append(float(values.get(d, 0)) / factors[d.weekday()])
            median = statistics.median(window)
            mad = statistics.median(abs(x - median) for x in window)
            factor = factors[day.weekday()]
            actual = float(values.get(day, 0))
            baseline = median * factor
            diff = actual - baseline
            floor = max(float(thresholds.min_usd), float(thresholds.min_pct) * baseline)
            if diff != 0 and abs(diff) >= floor:
                z = (actual / factor - median) / (MAD_SCALE * mad) if mad > 0 else None
                if z is None or abs(z) >= thresholds.z:
                    out.append(
                        Anomaly(
                            dimension=dimension,
                            key=key,
                            label=labels.get(key, key),
                            day=day,
                            actual=Decimal(str(round(actual, 2))),
                            baseline=Decimal(str(round(baseline, 2))),
                            z=None if z is None or math.isinf(z) else round(z, 1),
                            direction="spike" if diff > 0 else "drop",
                        )
                    )
            day += timedelta(1)
    return sorted(out, key=lambda a: (a.day, -abs(a.delta)), reverse=True)
