"""Forecast and anomaly rules (pure functions, no database)."""

import random
from datetime import date, timedelta
from decimal import Decimal

from app.spend.anomalies import Thresholds, detect
from app.spend.forecast import forecast_period, predict

D = Decimal
START = date(2026, 6, 1)


def series(days: int, value, start: date = START) -> dict[date, Decimal]:  # type: ignore[no-untyped-def]
    return {start + timedelta(i): D(str(value(start + timedelta(i)))) for i in range(days)}


# ---------- forecast


def test_flat_spend_is_forecast_exactly_with_a_tight_band() -> None:
    history = series(120, lambda d: 100)
    through = START + timedelta(119)  # Sep 28
    f = forecast_period(history, {}, date(2026, 9, 1), date(2026, 9, 30), through)
    assert f.actual == D("2800.00") and f.point == D("3000.00")
    assert f.band == "backtest" and f.low == f.high == f.point
    assert f.backtest is not None and f.backtest.mape == 0


def test_weekends_are_respected() -> None:
    history = series(120, lambda d: 40 if d.weekday() >= 5 else 100)
    as_of = START + timedelta(119)
    days = 7
    expected = sum(40 if (as_of + timedelta(k)).weekday() >= 5 else 100 for k in range(1, days + 1))
    assert abs(predict(history, as_of, days) - expected) < 0.01


def test_fixed_subscription_charges_are_added_exactly() -> None:
    history = series(120, lambda d: 100)
    fixed = {date(2026, 9, 1) + timedelta(i): D("10") for i in range(30)}
    f = forecast_period(history, fixed, date(2026, 9, 1), date(2026, 9, 30), date(2026, 9, 28))
    assert f.remaining_fixed == D("20.00") and f.point == D("3300.00")


def test_short_history_uses_a_labelled_fallback_band() -> None:
    history = series(10, lambda d: 100 + (d.day % 3) * 10)
    f = forecast_period(history, {}, START, date(2026, 6, 30), START + timedelta(9))
    assert f.band == "fallback" and f.backtest is None
    assert f.low < f.point < f.high


def test_a_finished_period_is_just_the_actual() -> None:
    history = series(40, lambda d: 50)
    f = forecast_period(history, {}, START, date(2026, 6, 30), date(2026, 7, 9))
    assert f.point == f.low == f.high == f.actual == D("1500.00") and f.band == "none"


def test_no_spend_forecasts_zero() -> None:
    f = forecast_period({}, {}, START, date(2026, 6, 30), START + timedelta(9))
    assert f.point == f.low == f.high == 0


def test_backtest_band_covers_noisy_months_most_of_the_time() -> None:
    """Calibration: on a noisy, trending series the 10-90 band should contain the real month
    total roughly 80% of the time. Reported in the Phase 7 gate; asserted loosely here."""
    rng = random.Random(7)  # noqa: S311 - reproducible test data
    values = {}
    for i in range(500):
        d = START + timedelta(i)
        weekday = 0.6 if d.weekday() >= 5 else 1.0
        values[d] = D(str(round(200 * (1.002**i) * weekday * rng.uniform(0.8, 1.2), 2)))
    hits = trials = 0
    month = date(2027, 1, 1)
    while month < date(2027, 9, 1):
        nxt = (month + timedelta(32)).replace(day=1)
        end = nxt - timedelta(1)
        actual = sum(v for d, v in values.items() if month <= d <= end)
        f = forecast_period(values, {}, month, end, month + timedelta(9))
        trials += 1
        hits += f.low <= actual <= f.high
        month = nxt
    assert trials == 8 and hits >= 5


# ---------- anomalies


def test_a_spike_is_flagged_with_its_z_score() -> None:
    rng = random.Random(3)  # noqa: S311 - reproducible test data
    values = {START + timedelta(i): D(str(round(rng.uniform(900, 1100), 2))) for i in range(60)}
    spike = START + timedelta(50)
    values[spike] = D("2500")
    found = detect("model", {"gpt": values}, {"gpt": "GPT"}, START, START + timedelta(59))
    assert [(a.day, a.direction, a.label) for a in found] == [(spike, "spike", "GPT")]
    assert found[0].z is not None and found[0].z > 3.5
    assert found[0].baseline > 900


def test_small_amounts_are_not_anomalies() -> None:
    values = {START + timedelta(i): D("10") for i in range(60)}
    values[START + timedelta(50)] = D("45")  # 4.5x, but only $35 above the baseline
    assert detect("model", {"m": values}, {}, START, START + timedelta(59)) == []


def test_flat_baseline_then_a_drop() -> None:
    values = {START + timedelta(i): D("400") for i in range(60)}
    drop = START + timedelta(55)
    values[drop] = D("0")
    found = detect("provider", {"openai": values}, {}, START, START + timedelta(59))
    assert [(a.day, a.direction, a.z) for a in found] == [(drop, "drop", None)]


def test_new_items_are_not_flagged_on_their_first_days() -> None:
    first = START + timedelta(40)
    values = {first + timedelta(i): D("900") for i in range(20)}
    assert detect("model", {"new": values}, {}, START, START + timedelta(59)) == []


def test_thresholds_are_configurable() -> None:
    values = {START + timedelta(i): D("10") for i in range(60)}
    values[START + timedelta(50)] = D("45")
    loose = Thresholds(z=3.5, min_usd=D("20"), min_pct=D("0.1"))
    assert len(detect("model", {"m": values}, {}, START, START + timedelta(59), loose)) == 1


def test_backtest_report_labels_every_series_as_demo_or_synthetic() -> None:
    from app.spend.backtest_report import report

    text = report(date(2026, 12, 9))
    rows = [line for line in text.splitlines() if line.startswith("| ") and "---" not in line][1:]
    assert len(rows) == 8
    assert all(" | demo | " in r or " | synthetic | " in r for r in rows)
    assert "None is customer data" in text and "₹" not in text


def test_quiet_weekends_are_not_anomalies() -> None:
    rng = random.Random(7)  # noqa: S311 - reproducible test data
    values = {}
    for i in range(90):
        day = START + timedelta(i)
        base = 1000 if day.weekday() < 5 else 300
        values[day] = D(str(round(base * rng.uniform(0.92, 1.08), 2)))
    assert detect("provider", {"p": values}, {}, START, START + timedelta(89)) == []
    monday = next(
        START + timedelta(i) for i in range(70, 80) if (START + timedelta(i)).weekday() == 0
    )
    values[monday] = D("300")  # a weekend-sized Monday is a real drop
    found = detect("provider", {"p": values}, {}, START, START + timedelta(89))
    assert [(a.day, a.direction) for a in found] == [(monday, "drop")]
