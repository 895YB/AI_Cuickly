from decimal import Decimal

import pytest

from app.core.money import CurrencyError, Money, sum_money


def test_rejects_float() -> None:
    with pytest.raises(TypeError):
        Money.usd(0.1)  # type: ignore[arg-type]


def test_rejects_non_usd() -> None:
    with pytest.raises(CurrencyError):
        Money(Decimal("1"), "INR")  # type: ignore[arg-type]


def test_rejects_non_finite_and_garbage() -> None:
    with pytest.raises(ValueError):
        Money.usd("NaN")
    with pytest.raises(ValueError):
        Money.usd("12,50")


def test_exact_decimal_arithmetic() -> None:
    # The classic float failure: 0.1 + 0.2 != 0.3
    assert Money.usd("0.1") + Money.usd("0.2") == Money.usd("0.3")


def test_per_token_precision_is_preserved() -> None:
    # 1,234,567 tokens at $3.00 per 1M tokens
    per_token = Decimal("3.00") / Decimal(1_000_000)
    cost = Money.usd(per_token) * 1_234_567
    assert cost.for_storage() == Decimal("3.70370100")
    assert cost.for_display() == Decimal("3.70")


def test_bankers_rounding_at_display() -> None:
    assert Money.usd("2.345").for_display() == Decimal("2.34")
    assert Money.usd("2.355").for_display() == Decimal("2.36")


def test_sum_and_schema_serializes_amount_as_string() -> None:
    total = sum_money([Money.usd("1000.5"), Money.usd("234.06789"), -Money.usd("0.5")])
    schema = total.to_schema()
    assert schema.model_dump() == {"amount": "1234.06789000", "currency": "USD"}
    assert isinstance(schema.model_dump_json(), str)
    assert '"amount":"1234.06789000"' in schema.model_dump_json()


def test_bool_is_not_a_number() -> None:
    with pytest.raises(TypeError):
        Money.usd(True)  # type: ignore[arg-type]
