"""Why did spend change? Volume / mix / price / new / discontinued / seats decomposition.

Items are usage lines (for example "openai:gpt-5.4:output") with spend and a volume (tokens).
Between a previous period (0) and a current period (1):

    new          = spend in period 1 on items with no spend in period 0
    discontinued = -(spend in period 0 on items with no spend in period 1)

and for the items present in both ("continuing", C):

    volume = (V1 - V0) * avg0                 more or fewer units at the old average price
    mix    = sum_C(V1_i * p0_i) - V1 * avg0   the same units spread differently across items
    price  = sum_C(V1_i * (p1_i - p0_i))      the same items got cheaper or dearer per unit

where V is the continuing items' total volume, p_i = spend_i / volume_i and avg0 is the old
average price over continuing items. Seat-based subscriptions are kept apart, with volume in
seat-days:

    seats_count = change in seat-days at the old price per seat-day (new and ended
                  subscriptions count here: a seat count going from or to zero)
    seats_price = current seat-days * change in price per seat-day

Algebraically the effects sum to (current - previous). Each effect is computed exactly and then
rounded to cents; the few cents rounding can leave unexplained are added to the price effect, so
the rounded effects still sum exactly to the rounded change. That residual is reported, never
hidden.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_HALF_EVEN, Decimal

CENT = Decimal("0.01")
ZERO = Decimal(0)


@dataclass(frozen=True)
class ModelPeriod:
    spend: Decimal  # USD
    tokens: Decimal  # volume: tokens for usage lines, seat-days for seats


@dataclass(frozen=True)
class Explanation:
    previous: Decimal
    current: Decimal
    volume: Decimal
    mix: Decimal
    price: Decimal
    new: Decimal
    rounding_residual: Decimal
    discontinued: Decimal = ZERO
    seats_count: Decimal = ZERO
    seats_price: Decimal = ZERO

    @property
    def change(self) -> Decimal:
        return self.current - self.previous

    def effects(self) -> dict[str, Decimal]:
        return {
            "volume": self.volume,
            "mix": self.mix,
            "price": self.price,
            "new": self.new,
            "discontinued": self.discontinued,
            "seats_count": self.seats_count,
            "seats_price": self.seats_price,
        }


def _cents(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_EVEN)


def _usable(items: dict[str, ModelPeriod]) -> dict[str, ModelPeriod]:
    """Items that carry spend. A positive spend with no volume counts as one unit, so a change
    in a token-less charge (a tool call, a search) reads as a price change."""
    out: dict[str, ModelPeriod] = {}
    for key, item in items.items():
        if item.spend == 0:
            continue
        volume = item.tokens if item.tokens > 0 else Decimal(1)
        out[key] = ModelPeriod(spend=item.spend, tokens=volume)
    return out


def _decompose(
    previous: dict[str, ModelPeriod], current: dict[str, ModelPeriod]
) -> tuple[Decimal, Decimal, Decimal, Decimal, Decimal]:
    """Exact (volume, mix, price, new, discontinued)."""
    old, cur = _usable(previous), _usable(current)
    new = sum((v.spend for k, v in cur.items() if k not in old), ZERO)
    discontinued = -sum((v.spend for k, v in old.items() if k not in cur), ZERO)
    both = [k for k in cur if k in old]
    v0 = sum((old[k].tokens for k in both), ZERO)
    v1 = sum((cur[k].tokens for k in both), ZERO)
    s0 = sum((old[k].spend for k in both), ZERO)
    if not both or v0 == 0:
        return ZERO, ZERO, ZERO, new, discontinued
    avg0 = s0 / v0
    at_old_prices = ZERO
    price = ZERO
    for k in both:
        p0 = old[k].spend / old[k].tokens
        p1 = cur[k].spend / cur[k].tokens
        at_old_prices += cur[k].tokens * p0
        price += cur[k].tokens * (p1 - p0)
    volume = (v1 - v0) * avg0
    mix = at_old_prices - v1 * avg0
    return volume, mix, price, new, discontinued


def _seats(
    previous: dict[str, ModelPeriod], current: dict[str, ModelPeriod]
) -> tuple[Decimal, Decimal]:
    """Exact (seats_count, seats_price) over subscriptions; volume is seat-days."""
    count = ZERO
    price = ZERO
    for key in set(previous) | set(current):
        before = previous.get(key)
        after = current.get(key)
        s0 = before.spend if before else ZERO
        s1 = after.spend if after else ZERO
        q0 = before.tokens if before else ZERO
        q1 = after.tokens if after else ZERO
        if q0 == 0 or s0 == 0:  # started (or was free): all of it is a seat-count change
            count += s1 - s0
            continue
        if q1 == 0 or s1 == 0:  # ended
            count += s1 - s0
            continue
        p0, p1 = s0 / q0, s1 / q1
        count += (q1 - q0) * p0
        price += q1 * (p1 - p0)
    return count, price


def explain(
    previous: dict[str, ModelPeriod],
    current: dict[str, ModelPeriod],
    previous_seats: dict[str, ModelPeriod] | None = None,
    current_seats: dict[str, ModelPeriod] | None = None,
) -> Explanation:
    previous_seats = previous_seats or {}
    current_seats = current_seats or {}

    def total(*groups: dict[str, ModelPeriod]) -> Decimal:
        return _cents(sum((m.spend for g in groups for m in g.values()), ZERO))

    prev_total = total(previous, previous_seats)
    curr_total = total(current, current_seats)
    volume_x, mix_x, price_x, new_x, disc_x = _decompose(previous, current)
    seats_count_x, seats_price_x = _seats(previous_seats, current_seats)

    volume, mix, new, discontinued = _cents(volume_x), _cents(mix_x), _cents(new_x), _cents(disc_x)
    seats_count, seats_price = _cents(seats_count_x), _cents(seats_price_x)
    price_rounded = _cents(price_x)
    # Whatever the rounded effects leave unexplained goes to price (see module docstring).
    price = (
        (curr_total - prev_total) - volume - mix - new - discontinued - seats_count - seats_price
    )
    return Explanation(
        previous=prev_total,
        current=curr_total,
        volume=volume,
        mix=mix,
        price=price,
        new=new,
        rounding_residual=price - price_rounded,
        discontinued=discontinued,
        seats_count=seats_count,
        seats_price=seats_price,
    )
