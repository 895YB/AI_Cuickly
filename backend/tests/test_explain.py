"""The spend change explanation: unit cases and property tests (the Phase 7 money gate)."""

from decimal import Decimal

from hypothesis import given, settings
from hypothesis import strategies as st

from app.insights.explain import ModelPeriod, explain

D = Decimal
CENT = D("0.01")


def mp(spend: str, tokens: int) -> ModelPeriod:
    return ModelPeriod(spend=D(spend), tokens=D(tokens))


def total_effects(e) -> Decimal:  # type: ignore[no-untyped-def]
    return sum(e.effects().values(), D(0))


# ---------- unit cases


def test_pure_volume_change() -> None:
    e = explain({"a": mp("100", 1000)}, {"a": mp("150", 1500)})
    assert (e.volume, e.mix, e.price, e.new, e.discontinued) == (D("50.00"), 0, 0, 0, 0)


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


def test_new_and_discontinued_models_have_their_own_buckets() -> None:
    e = explain({"old": mp("100", 100)}, {"brand-new": mp("40", 10)})
    assert e.new == D("40.00") and e.discontinued == D("-100.00")
    assert e.volume == 0 and e.mix == 0 and e.price == 0
    assert total_effects(e) == e.change == D("-60.00")


def test_token_less_charges_count_as_one_unit() -> None:
    # A web-search charge with no tokens that doubles is a price change, not a new item.
    e = explain({"search": mp("10", 0)}, {"search": mp("20", 0)})
    assert e.price == D("10.00") and e.new == 0 and e.discontinued == 0


def test_seats_split_into_count_and_price() -> None:
    # 10 seats at $1/seat-day for 30 days -> 12 seats at $1.10/seat-day.
    before = {"copilot": mp("300", 300)}
    after = {"copilot": mp("396", 360)}
    e = explain({}, {}, before, after)
    assert e.seats_count == D("60.00")  # 60 more seat-days at the old $1
    assert e.seats_price == D("36.00")  # 360 seat-days x $0.10
    assert e.volume == e.mix == e.price == 0
    assert total_effects(e) == e.change == D("96.00")


def test_started_and_ended_subscriptions_are_seat_count_changes() -> None:
    e = explain({}, {}, {"ended": mp("50", 50)}, {"started": mp("80", 40)})
    assert e.seats_count == D("30.00") and e.seats_price == 0


def test_empty_periods() -> None:
    e = explain({}, {})
    assert e.previous == e.current == 0
    assert all(v == 0 for v in e.effects().values())


# ---------- properties

money = st.decimals(min_value=D("0"), max_value=D("250000"), places=2)
volume = st.integers(min_value=0, max_value=10**10)
item = st.builds(lambda s, v: ModelPeriod(spend=s, tokens=D(v)), money, volume)
keys = st.sampled_from([f"m{i}" for i in range(8)])
period = st.dictionaries(keys, item, max_size=8)
seat_keys = st.sampled_from(["copilot", "chatgpt", "claude"])
seat_period = st.dictionaries(
    seat_keys,
    st.builds(
        lambda s, v: ModelPeriod(spend=s, tokens=D(v)),
        money,
        st.integers(min_value=0, max_value=50_000),
    ),
    max_size=3,
)


@settings(max_examples=3000, deadline=None)
@given(period, period, seat_period, seat_period)
def test_effects_always_sum_exactly_to_the_change(
    p0: dict[str, ModelPeriod],
    p1: dict[str, ModelPeriod],
    s0: dict[str, ModelPeriod],
    s1: dict[str, ModelPeriod],
) -> None:
    e = explain(p0, p1, s0, s1)
    assert total_effects(e) == e.current - e.previous  # exactly, to the cent
    for value in e.effects().values():
        assert value == value.quantize(CENT)
    # Seven effects are rounded independently: the residual is at most 7 half-cents.
    assert abs(e.rounding_residual) <= D("0.035")


@settings(max_examples=1000, deadline=None)
@given(period, seat_period)
def test_no_change_means_no_effects(p: dict[str, ModelPeriod], s: dict[str, ModelPeriod]) -> None:
    e = explain(p, p, s, s)
    assert all(v == 0 for v in e.effects().values())


tokened_period = st.dictionaries(
    keys,
    st.builds(
        lambda s, v: ModelPeriod(spend=s, tokens=D(v)),
        money,
        st.integers(min_value=1, max_value=10**10),
    ),
    max_size=8,
)


@settings(max_examples=1000, deadline=None)
@given(tokened_period, st.integers(min_value=2, max_value=9))
def test_scaling_every_item_is_pure_volume(p: dict[str, ModelPeriod], k: int) -> None:
    """Every item grows k-fold at unchanged unit prices: no mix, no price, nothing new."""
    grown = {key: ModelPeriod(spend=v.spend * k, tokens=v.tokens * k) for key, v in p.items()}
    e = explain(p, grown)
    assert e.mix == 0 and e.new == 0 and e.discontinued == 0
    assert abs(e.price) <= D("0.035")  # only rounding may land here
    assert total_effects(e) == e.change
