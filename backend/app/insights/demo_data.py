"""Deterministic demo dataset for organizations flagged `is_demo`.

Everything here is invented. It exists so people can explore the product before connecting a
provider, and every response built from it is labelled `evidence: "demo"`. Model names are the
providers' real model names (checked against their model pages on 2026-12-10), so the demo reads
like a real account; the volumes, spend and blended per-token rates are invented and are not
quotes of any provider's price list.

The data is a pure function of (organization id, date, today): the same request always returns
the same numbers, and the timeline is anchored to today so the demo always looks current.
"""

from __future__ import annotations

import hashlib
import math
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import ROUND_HALF_EVEN, Decimal

CENT = Decimal("0.01")
PROVIDERS = ("OpenAI", "Anthropic", "Google")


@dataclass(frozen=True)
class DemoModel:
    key: str
    provider: str
    label: str
    price_per_mtok: Decimal  # blended USD per million tokens (illustrative)
    base_mtok_per_day: float
    growth_per_day: float  # compound daily growth of volume
    launched_days_ago: int | None = None  # None: in use for the whole history


MODELS: tuple[DemoModel, ...] = (
    DemoModel("openai-large", "OpenAI", "GPT-6.2 Sol", Decimal("6.00"), 95, 0.004),
    DemoModel("openai-mini", "OpenAI", "GPT-6 Luna", Decimal("0.45"), 420, 0.012),
    DemoModel("anthropic-large", "Anthropic", "Claude Opus 5.5", Decimal("7.50"), 60, 0.002),
    DemoModel("anthropic-fast", "Anthropic", "Claude Haiku 5.5", Decimal("1.10"), 180, 0.006),
    # Adopted 18 days ago: the "new models" effect in the spend explanation.
    DemoModel("anthropic-large-v2", "Anthropic", "Claude Fable 5.2", Decimal("7.50"), 38, 0.01, 18),
    DemoModel("google-pro", "Google", "Gemini 4 Carbon", Decimal("3.20"), 40, 0.003),
)

# Share of each model's spend by project. The remainder is unattributed.
PROJECTS: tuple[tuple[str, dict[str, float]], ...] = (
    ("Support Assistant", {"openai-large": 0.45, "openai-mini": 0.3, "anthropic-large-v2": 0.5}),
    ("Search Rerank", {"openai-mini": 0.5, "google-pro": 0.6}),
    ("Code Review Bot", {"anthropic-large": 0.7, "anthropic-large-v2": 0.4}),
    ("Docs Summarizer", {"anthropic-fast": 0.8, "openai-mini": 0.12}),
    ("Internal Chat", {"openai-large": 0.45, "google-pro": 0.3, "anthropic-large": 0.2}),
)

MONTHLY_BUDGET = Decimal("60000.00")


def _noise(seed: str, key: str, day: date) -> float:
    """Deterministic pseudo-random number in [-1, 1)."""
    digest = hashlib.sha256(f"{seed}|{key}|{day.isoformat()}".encode()).digest()
    return int.from_bytes(digest[:4], "big") / 2**31 - 1


def model_day(seed: str, model: DemoModel, day: date, today: date) -> tuple[Decimal, Decimal]:
    """(spend USD rounded to cents, tokens) for one model on one day."""
    age = (today - day).days
    if day > today or (model.launched_days_ago is not None and age > model.launched_days_ago):
        return Decimal(0), Decimal(0)
    weekday = 0.62 if day.weekday() >= 5 else 1.0
    trend = math.pow(1 + model.growth_per_day, -age)
    mtok = model.base_mtok_per_day * weekday * trend * (1 + 0.12 * _noise(seed, model.key, day))
    tokens = Decimal(round(mtok * 1_000_000))
    # A price cut on the large OpenAI model 10 days ago makes the price effect visible.
    price = model.price_per_mtok
    if model.key == "openai-large" and age < 10:
        price = price * Decimal("0.85")
    spend = (tokens / Decimal(1_000_000) * price).quantize(CENT, rounding=ROUND_HALF_EVEN)
    return spend, tokens


def days(start: date, end: date) -> list[date]:
    return [start + timedelta(n) for n in range((end - start).days + 1)]
