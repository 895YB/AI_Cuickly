"""Why did spend change? Volume / mix / price / new decomposition.

Given spend and token volume per model for two periods, the change in spend splits into
four effects that always sum exactly to the change:

    volume = (V1_old - V0) * avg0            more or fewer tokens at the old average price
    mix    = sum_old(V1_m * p0_m) - V1_old * avg0
                                             the same tokens spread differently across models
    price  = sum_old(V1_m * (p1_m - p0_m))   the same models got cheaper or dearer per token
    new    = spend on models with no spend in the previous period

where V is token volume, p_m is spend per token for model m, avg0 is the previous period's
average price, and "old" models are those with spend in the previous period.

Rounding: each effect is computed exactly, then rounded to cents. Rounding can leave a few
cents unexplained; that residual is added to the price effect, so the four effects always
sum exactly to (current - previous). The residual is reported so it is never hidden.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_HALF_EVEN, Decimal

CENT = Decimal("0.01")


@dataclass(frozen=True)
class ModelPeriod:
    spend: Decimal  # USD
    tokens: Decimal


@dataclass(frozen=True)
class Explanation:
    previous: Decimal
    current: Decimal
    volume: Decimal
    mix: Decimal
    price: Decimal
    new: Decimal
    rounding_residual: Decimal

    @property
    def change(self) -> Decimal:
        return self.current - self.previous


def _cents(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_EVEN)


def explain(previous: dict[str, ModelPeriod], current: dict[str, ModelPeriod]) -> Explanation:
    prev_total = _cents(sum((m.spend for m in previous.values()), Decimal(0)))
    curr_total = _cents(sum((m.spend for m in current.values()), Decimal(0)))

    old = {k: v for k, v in previous.items() if v.spend > 0 and v.tokens > 0}
    v0 = sum((m.tokens for m in old.values()), Decimal(0))
    avg0 = (sum((m.spend for m in old.values()), Decimal(0)) / v0) if v0 else Decimal(0)

    v1_old = Decimal(0)
    at_old_prices = Decimal(0)
    price_exact = Decimal(0)
    new_exact = Decimal(0)
    for key, cur in current.items():
        before = old.get(key)
        if before is None:
            new_exact += cur.spend
            continue
        p0 = before.spend / before.tokens
        p1 = cur.spend / cur.tokens if cur.tokens else Decimal(0)
        v1_old += cur.tokens
        at_old_prices += cur.tokens * p0
        price_exact += cur.tokens * (p1 - p0)

    volume = _cents((v1_old - v0) * avg0)
    mix = _cents(at_old_prices - v1_old * avg0)
    new = _cents(new_exact)
    price_rounded = _cents(price_exact)
    # Whatever the rounded effects leave unexplained goes to price (see module docstring).
    price = (curr_total - prev_total) - volume - mix - new
    return Explanation(
        previous=prev_total,
        current=curr_total,
        volume=volume,
        mix=mix,
        price=price,
        new=new,
        rounding_residual=price - price_rounded,
    )
