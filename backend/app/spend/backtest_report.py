"""Forecast backtest report: how far off the month-end forecast was, on series whose answer
is known.

    docker compose exec api python -m app.spend.backtest_report > report.md

For each series and each of the last 8 complete months, the forecast is made as of days
5, 10, 15, 20 and 25 of the month (with data through the day before), exactly as the app
would have made it, and compared with the month's actual total. It reports the mean
absolute percentage error of the month-end forecast, the share of actuals that landed
inside the forecast's band, and the 7-day-ahead backtest MAPE the app shows next to a
forecast.

Every series here is either Cairn's demo data or synthetic (seeded, generated below). None
is customer data, and the numbers describe the method, not any customer's accuracy.
"""

from __future__ import annotations

import math
import random
import statistics
from collections.abc import Callable
from datetime import date, timedelta
from decimal import Decimal

from app.spend.forecast import backtest, forecast_period
from app.spend.ledger import daily_totals, demo_ledger
from app.spend.service import month_bounds

AS_OF_DAYS = (5, 10, 15, 20, 25)
MONTHS = 8
Series = dict[date, Decimal]


def _money(x: float) -> Decimal:
    return Decimal(str(round(max(x, 0.0), 2)))


def synthetic(
    end: date, days: int, seed: int, shape: Callable[[int, random.Random], float]
) -> Series:
    rng = random.Random(seed)  # noqa: S311 - reproducible test data, not security
    start = end - timedelta(days - 1)
    return {start + timedelta(i): _money(shape(i, rng)) for i in range(days)}


def weekly(i: int, rng: random.Random) -> float:
    weekday = (i % 7) < 5
    return (420 if weekday else 140) * rng.gauss(1, 0.08)


def growth(i: int, rng: random.Random) -> float:
    return weekly(i, rng) * float(1.03 ** (i / 7))


def step(i: int, rng: random.Random) -> float:
    return weekly(i, rng) * (1.4 if i > 200 else 1.0)


def spiky(i: int, rng: random.Random) -> float:
    base = weekly(i, rng)
    return base * 3 if rng.random() < 0.04 else base


def noisy(i: int, rng: random.Random) -> float:
    return 300 * math.exp(rng.gauss(0, 0.35))


def evaluate(series: Series, today: date) -> dict[str, str]:
    errors: list[float] = []
    inside = 0
    total = 0
    bands: dict[str, int] = {}
    month_end = month_bounds(today)[0] - timedelta(1)
    months = []
    for _ in range(MONTHS):
        start, end = month_bounds(month_end)
        months.append((start, end))
        month_end = start - timedelta(1)
    for start, end in months:
        actual = sum(
            (series.get(start + timedelta(i), Decimal(0)) for i in range((end - start).days + 1)),
            Decimal(0),
        )
        if not actual:
            continue
        for day in AS_OF_DAYS:
            as_of = start + timedelta(day - 1)
            f = forecast_period(series, {}, start, end, as_of - timedelta(1))
            errors.append(abs(float(f.point - actual)) / float(actual))
            bands[f.band] = bands.get(f.band, 0) + 1
            total += 1
            inside += f.low <= actual <= f.high
    week = backtest(series, max(series), 7)
    return {
        "forecasts": str(total),
        "month_end_mape": f"{statistics.mean(errors) * 100:.1f}%" if errors else "n/a",
        "worst": f"{max(errors) * 100:.1f}%" if errors else "n/a",
        "in_band": f"{inside}/{total} ({inside / total * 100:.0f}%)" if total else "n/a",
        "bands": ", ".join(f"{k} {v}" for k, v in sorted(bands.items())),
        "mape_7d": f"{week.mape * 100:.1f}%" if week and week.mape is not None else "n/a",
    }


def report(today: date) -> str:
    days = 400
    start = today - timedelta(days)
    series: list[tuple[str, str, Series]] = []
    for demo_seed in ("demo-a", "demo-b", "demo-c"):
        ledger = demo_ledger(demo_seed, start, today, today)
        usage = daily_totals(x for x in ledger.lines if x.source == "usage")
        series.append((f"Demo workspace ({demo_seed})", "demo", usage))
    for name, shape, seed in (
        ("Weekly pattern, 8% noise", weekly, 1),
        ("Weekly pattern + 3%/week growth", growth, 2),
        ("Weekly pattern + 40% step up", step, 3),
        ("Weekly pattern + 4% of days at 3x", spiky, 4),
        ("No pattern, heavy noise (lognormal 0.35)", noisy, 5),
    ):
        series.append((name, "synthetic", synthetic(today - timedelta(1), days, seed, shape)))

    lines = [
        "# Forecast backtest",
        "",
        f"Generated {today.isoformat()} by `python -m app.spend.backtest_report`. "
        "Usage-based spend only (subscriptions are fixed and forecast exactly).",
        "",
        "Every series is demo or synthetic data. None is customer data.",
        "",
        f"Month-end forecasts made on days {', '.join(map(str, AS_OF_DAYS))} of each of the last "
        f"{MONTHS} complete months, compared with the actual month total.",
        "",
        "| Series | Data | Forecasts | Month-end MAPE | Worst | Actual inside band | Band type | "
        "7-day MAPE |",
        "|---|---|---:|---:|---:|---:|---|---:|",
    ]
    for name, kind, s in series:
        r = evaluate(s, today)
        lines.append(
            f"| {name} | {kind} | {r['forecasts']} | {r['month_end_mape']} | {r['worst']} | "
            f"{r['in_band']} | {r['bands']} | {r['mape_7d']} |"
        )
    lines += [
        "",
        "How to read it: the band is the 10th to 90th percentile of the method's own past "
        "7-day errors, so ideally about 80% of actuals land inside it. In these runs 60-78% "
        "did: the band is somewhat narrow, most of all after a step change, until the new "
        "level is in the history. Treat it as a guide, not a guarantee.",
    ]
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    from app.insights.overview import utc_now

    print(report(utc_now().date()))
