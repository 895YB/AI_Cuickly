"""Money: the only way monetary values move through the backend.

Rules (see docs/phase-1/04-architecture.md §4):
- USD only. Any other currency is rejected; nothing is ever converted automatically.
- Decimal only. Floats are rejected at construction because binary floating point cannot
  represent cents exactly.
- Full precision in storage and arithmetic (8 decimal places, matching NUMERIC(20,8));
  rounding to cents happens only for display.
- Serialized as {"amount": "<string>", "currency": "USD"} so JSON never turns it into a float.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_HALF_EVEN, Decimal, InvalidOperation
from typing import Literal

from pydantic import BaseModel, ConfigDict

Currency = Literal["USD"]
USD: Currency = "USD"

STORAGE_QUANTUM = Decimal("0.00000001")  # NUMERIC(20,8)
DISPLAY_QUANTUM = Decimal("0.01")


class CurrencyError(ValueError):
    """Raised when a non-USD currency is supplied."""


def _to_decimal(value: Decimal | int | str) -> Decimal:
    if isinstance(value, bool) or isinstance(value, float):
        raise TypeError("Money amounts must be Decimal, int or str — never float")
    if isinstance(value, Decimal):
        result = value
    else:
        try:
            result = Decimal(value)
        except (InvalidOperation, ValueError) as exc:
            raise ValueError(f"Invalid money amount: {value!r}") from exc
    if not result.is_finite():
        raise ValueError("Money amounts must be finite")
    return result


@dataclass(frozen=True, slots=True)
class Money:
    amount: Decimal
    currency: Currency = USD

    def __post_init__(self) -> None:
        if self.currency != USD:
            raise CurrencyError(f"Only USD is supported, got {self.currency!r}")
        object.__setattr__(self, "amount", _to_decimal(self.amount))

    @classmethod
    def usd(cls, amount: Decimal | int | str) -> Money:
        return cls(_to_decimal(amount), USD)

    @classmethod
    def zero(cls) -> Money:
        return cls(Decimal(0), USD)

    def __add__(self, other: Money) -> Money:
        self._check(other)
        return Money(self.amount + other.amount, USD)

    def __sub__(self, other: Money) -> Money:
        self._check(other)
        return Money(self.amount - other.amount, USD)

    def __neg__(self) -> Money:
        return Money(-self.amount, USD)

    def __mul__(self, factor: Decimal | int) -> Money:
        return Money(self.amount * _to_decimal(factor), USD)

    __rmul__ = __mul__

    def _check(self, other: object) -> None:
        if not isinstance(other, Money):
            raise TypeError("Can only combine Money with Money")
        if other.currency != self.currency:
            raise CurrencyError("Currency mismatch")

    def for_storage(self) -> Decimal:
        return self.amount.quantize(STORAGE_QUANTUM, rounding=ROUND_HALF_EVEN)

    def for_display(self) -> Decimal:
        return self.amount.quantize(DISPLAY_QUANTUM, rounding=ROUND_HALF_EVEN)

    def to_schema(self) -> MoneySchema:
        return MoneySchema(amount=format(self.for_storage(), "f"), currency=USD)


def sum_money(values: list[Money]) -> Money:
    total = Money.zero()
    for value in values:
        total = total + value
    return total


class MoneySchema(BaseModel):
    """API representation of money. `amount` is a decimal string, never a JSON number."""

    model_config = ConfigDict(frozen=True)

    amount: str
    currency: Currency = USD
