"""Optimization (Phase 10): the customer's model price catalog, recommendations and settings.

Cairn ships no list prices: every catalog price is entered by the customer with its source and
the date it was checked. Recommendations record decisions only; Cairn never changes seats,
keys or models at a provider.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKeyConstraint,
    Index,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base

RULES = ("unused_seats", "duplicate_tools", "idle_keys", "model_mix", "budget_risk")
STATUSES = ("open", "accepted", "dismissed", "realized")


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


class ModelPrice(Base):
    """A list price the customer entered, USD per 1M tokens, with its source and date."""

    __tablename__ = "model_prices"
    __table_args__ = (
        UniqueConstraint("org_id", "id", name="uq_model_prices_org_id_id"),
        Index("uq_model_prices_org_model", "org_id", "provider", text("lower(model)"), unique=True),
        CheckConstraint(
            "input_per_m >= 0 AND output_per_m >= 0 AND coalesce(cache_read_per_m, 0) >= 0 "
            "AND coalesce(cache_write_per_m, 0) >= 0",
            name="prices_nonnegative",
        ),
        CheckConstraint("source_url LIKE 'https://%'", name="source_https"),
        ForeignKeyConstraint(["org_id"], ["organizations.id"], ondelete="CASCADE"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(index=True)
    provider: Mapped[str] = mapped_column(String(40))
    model: Mapped[str] = mapped_column(String(200))
    family: Mapped[str | None] = mapped_column(String(100))
    input_per_m: Mapped[Decimal] = mapped_column(Numeric(12, 4))
    output_per_m: Mapped[Decimal] = mapped_column(Numeric(12, 4))
    cache_read_per_m: Mapped[Decimal | None] = mapped_column(Numeric(12, 4))
    cache_write_per_m: Mapped[Decimal | None] = mapped_column(Numeric(12, 4))
    source_url: Mapped[str] = mapped_column(String(500))
    checked_on: Mapped[date] = mapped_column(Date)
    updated_by: Mapped[uuid.UUID | None] = mapped_column()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class Recommendation(Base):
    """One rule finding for one entity. Refreshed from the data on every read; the decision
    (status, reason, who, when) is the customer's and is kept across refreshes."""

    __tablename__ = "recommendations"
    __table_args__ = (
        UniqueConstraint("org_id", "rule_key", "entity_key", name="uq_recommendations_entity"),
        CheckConstraint(_in("rule_key", RULES), name="rule_valid"),
        CheckConstraint(_in("status", STATUSES), name="status_valid"),
        CheckConstraint("kind IN ('savings','hygiene','risk')", name="kind_valid"),
        CheckConstraint("confidence IN ('high','medium','low')", name="confidence_valid"),
        CheckConstraint("length(formula) > 0", name="formula_present"),
        ForeignKeyConstraint(["org_id"], ["organizations.id"], ondelete="CASCADE"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(index=True)
    rule_key: Mapped[str] = mapped_column(String(30))
    entity_key: Mapped[str] = mapped_column(String(300))
    team_id: Mapped[str | None] = mapped_column(String(40))
    title: Mapped[str] = mapped_column(String(300))
    kind: Mapped[str] = mapped_column(String(10))
    confidence: Mapped[str] = mapped_column(String(10))
    est_monthly_savings: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    formula: Mapped[str] = mapped_column(String(500))
    assumptions: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    evidence: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    current_monthly_cost: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    baseline_monthly_cost: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    status: Mapped[str] = mapped_column(String(10), default="open")
    still_applies: Mapped[bool] = mapped_column(Boolean, default=True)
    reason: Mapped[str | None] = mapped_column(String(500))
    realized_monthly_savings: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    decided_by: Mapped[uuid.UUID | None] = mapped_column()
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    first_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    last_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class OptimizeSettings(Base):
    __tablename__ = "optimize_settings"
    __table_args__ = (
        CheckConstraint("unused_seat_days BETWEEN 7 AND 365", name="seat_days_range"),
        CheckConstraint("idle_key_days BETWEEN 7 AND 365", name="key_days_range"),
        CheckConstraint("model_mix_min_usd >= 0", name="min_usd_nonnegative"),
        CheckConstraint("model_mix_min_pct BETWEEN 5 AND 95", name="min_pct_range"),
        ForeignKeyConstraint(["org_id"], ["organizations.id"], ondelete="CASCADE"),
    )

    org_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    unused_seat_days: Mapped[int] = mapped_column(Integer, default=30)
    idle_key_days: Mapped[int] = mapped_column(Integer, default=30)
    model_mix_min_usd: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=Decimal(100))
    model_mix_min_pct: Mapped[int] = mapped_column(Integer, default=30)
    updated_by: Mapped[uuid.UUID | None] = mapped_column()
