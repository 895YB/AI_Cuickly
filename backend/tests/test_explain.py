"""Unit tests for the volume / mix / price / new decomposition (no database)."""

import random
from decimal import Decimal

from app.insights.explain import ModelPeriod, explain

D = Decimal


def mp(spend: str, tokens: int) -> ModelPeriod:
    return ModelPeriod(spend=D(spend), tokens=D(tokens))


def test_pure_volume_change() -> None:
    e = explain({"a": mp("100", 1000)}, {"a": mp("150", 1500)})
    assert (e.volume, e.mix, e.price, e.new) == (D("50.00"), D("0.00"), D("0.00"), D("0.00"))


def test_pure_price_change() -> None:
    e = explain({"a": mp("100", 1000)}, {"a": mp("80", 1000)})
    assert e.volume == 0 and e.mix == 0 and e.new == 0
    assert e.price == D("-20.00")


def test_mix_shift_to_cheaper_model() -> None:
    # Same total tokens, moved from an expensive to a cheap model, same unit prices.
    previous = {"big": mp("100", 100), "small": mp("10", 100)}
    current = {"big": mp("50", 50), "small": mp("15", 150)}
    e = explain(previous, current)
    assert e.volume == 0 and e.price == 0 and e.new == 0
    assert e.mix == D("-45.00")


def test_new_model_and_dropped_model() -> None:
    e = explain({"old": mp("100", 100)}, {"brand-new": mp("40", 10)})
    assert e.new == D("40.00")
    assert e.volume == D("-100.00")
    assert e.volume + e.mix + e.price + e.new == e.change


def test_effects_always_sum_exactly_to_the_change() -> None:
    rng = random.Random(1234)  # noqa: S311 - reproducible test data
    for _ in range(500):
        keys = [f"m{i}" for i in range(rng.randint(1, 6))]

        def period(keys: list[str]) -> dict[str, ModelPeriod]:
            return {
                k: mp(f"{rng.uniform(0.01, 5000):.2f}", rng.randint(1, 10**8))
                for k in keys
                if rng.random() > 0.2
            }

        e = explain(period(keys), period(keys))
        assert e.volume + e.mix + e.price + e.new == e.current - e.previous
        assert abs(e.rounding_residual) <= D("0.02")
        for value in (e.volume, e.mix, e.price, e.new):
            assert value == value.quantize(D("0.01"))


def test_empty_periods() -> None:
    e = explain({}, {})
    assert (e.previous, e.current, e.volume, e.mix, e.price, e.new) == (0, 0, 0, 0, 0, 0)
