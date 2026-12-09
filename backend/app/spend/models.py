"""Cost workspace tables: budgets, alert events, anomaly reviews, anomaly settings, and
manually entered subscriptions with effective-dated terms.

All are tenant-scoped and protected by row-level security (migration 0006). Amounts are USD.
"""

import uuid
from datetime import date, datetime
from decimal import Decimal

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
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, TimestampMixin

SCOPES = ("org", "department", "team", "project", "provider", "model")


class Budget(TimestampMixin, Base):
    """A spending budget for one scope and period. Budgets alert; they never block spend."""

    __tablename__ = "budgets"
    __table_args__ = (
        UniqueConstraint("org_id", "id", name="uq_budgets_org_id_id"),
        CheckConstraint(
            "scope_type IN ('org','department','team','project','provider','model')",
            name="scope_valid",
        ),
        CheckConstraint("(scope_type = 'org') = (scope_ref IS NULL)", name="scope_ref_matches"),
        CheckConstraint("period IN ('monthly','quarterly')", name="period_valid"),
        CheckConstraint("amount > 0", name="amount_positive"),
        ForeignKeyConstraint(["org_id"], ["organizations.id"], ondelete="CASCADE"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(index=True)
    name: Mapped[str] = mapped_column(String(120))
    scope_type: Mapped[str] = mapped_column(String(20))
    # Directory scopes: the id as text; provider: the provider key; model: the model name.
    scope_ref: Mapped[str | None] = mapped_column(String(200))
    period: Mapped[str] = mapped_column(String(20), default="monthly")
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    thresholds: Mapped[list[int]] = mapped_column(
        ARRAY(Integer), default=lambda: [50, 80, 100], server_default=text("'{50,80,100}'")
    )
    alert_on_forecast: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    created_by: Mapped[uuid.UUID | None] = mapped_column()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class AlertEvent(TimestampMixin, Base):
    """Something an admin should know about: a budget threshold, a budget at risk, an anomaly.

    `dedup_key` makes each event fire once (per budget, period and threshold; per anomaly)."""

    __tablename__ = "alert_events"
    __table_args__ = (
        UniqueConstraint("org_id", "dedup_key", name="uq_alert_events_dedup"),
        CheckConstraint(
            "kind IN ('budget_threshold','budget_forecast','anomaly','unapproved_app',"
            "'integration_failing')",
            name="kind_valid",
        ),
        CheckConstraint(
            "severity IN ('info','warning','serious','critical')", name="severity_valid"
        ),
        ForeignKeyConstraint(["org_id"], ["organizations.id"], ondelete="CASCADE"),
        Index("ix_alert_events_org_created", "org_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column()
    kind: Mapped[str] = mapped_column(String(30))
    dedup_key: Mapped[str] = mapped_column(String(300))
    severity: Mapped[str] = mapped_column(String(10))
    title: Mapped[str] = mapped_column(String(300))
    detail: Mapped[str] = mapped_column(String(1000))
    link: Mapped[str | None] = mapped_column(String(500))
    budget_id: Mapped[uuid.UUID | None] = mapped_column()
    email_status: Mapped[str] = mapped_column(String(20), default="pending")
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    acknowledged_by: Mapped[uuid.UUID | None] = mapped_column()


class AnomalyReview(TimestampMixin, Base):
    """A person's verdict on one detected anomaly (detection itself is recomputed)."""

    __tablename__ = "anomaly_reviews"
    __table_args__ = (
        UniqueConstraint("org_id", "dimension", "key", "day", name="uq_anomaly_reviews_natural"),
        CheckConstraint("status IN ('acknowledged','dismissed')", name="status_valid"),
        ForeignKeyConstraint(["org_id"], ["organizations.id"], ondelete="CASCADE"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(index=True)
    dimension: Mapped[str] = mapped_column(String(20))
    key: Mapped[str] = mapped_column(String(300))
    day: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(20))
    reason: Mapped[str | None] = mapped_column(String(500))
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column()


class SpendSettings(Base):
    """Per-organization anomaly thresholds (defaults from the architecture document)."""

    __tablename__ = "spend_settings"
    __table_args__ = (
        ForeignKeyConstraint(["org_id"], ["organizations.id"], ondelete="CASCADE"),
        CheckConstraint("anomaly_z >= 2 AND anomaly_z <= 10", name="z_range"),
        CheckConstraint("anomaly_min_usd >= 0", name="min_usd_range"),
        CheckConstraint("anomaly_min_pct >= 0 AND anomaly_min_pct <= 10", name="min_pct_range"),
    )

    org_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    anomaly_z: Mapped[Decimal] = mapped_column(Numeric(4, 1), default=Decimal("3.5"))
    anomaly_min_usd: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=Decimal("50"))
    anomaly_min_pct: Mapped[Decimal] = mapped_column(Numeric(6, 4), default=Decimal("0.10"))
    updated_by: Mapped[uuid.UUID | None] = mapped_column()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class Subscription(TimestampMixin, Base):
    """A seat-based or flat AI subscription entered by the customer (ChatGPT Team, Claude for
    Work, Copilot, ...). Its cost is spread evenly over each billing period's days."""

    __tablename__ = "subscriptions"
    __table_args__ = (
        UniqueConstraint("org_id", "id", name="uq_subscriptions_org_id_id"),
        CheckConstraint("billing_period IN ('monthly','annual')", name="billing_period_valid"),
        CheckConstraint("end_date IS NULL OR end_date >= start_date", name="dates_ordered"),
        ForeignKeyConstraint(["org_id"], ["organizations.id"], ondelete="CASCADE"),
        ForeignKeyConstraint(
            ["org_id", "department_id"],
            ["departments.org_id", "departments.id"],
            ondelete="SET NULL (department_id)",
            name="fk_subscriptions_department",
        ),
        ForeignKeyConstraint(
            ["org_id", "team_id"],
            ["teams.org_id", "teams.id"],
            ondelete="SET NULL (team_id)",
            name="fk_subscriptions_team",
        ),
        ForeignKeyConstraint(
            ["org_id", "project_id"],
            ["projects.org_id", "projects.id"],
            ondelete="SET NULL (project_id)",
            name="fk_subscriptions_project",
        ),
        ForeignKeyConstraint(
            ["org_id", "integration_id"],
            ["integrations.org_id", "integrations.id"],
            ondelete="SET NULL (integration_id)",
            name="fk_subscriptions_integration",
        ),
        Index("uq_subscriptions_org_name", "org_id", text("lower(name)"), unique=True),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(index=True)
    name: Mapped[str] = mapped_column(String(120))
    vendor: Mapped[str] = mapped_column(String(120))
    plan: Mapped[str | None] = mapped_column(String(120))
    billing_period: Mapped[str] = mapped_column(String(10), default="monthly")
    start_date: Mapped[date] = mapped_column(Date)
    end_date: Mapped[date | None] = mapped_column(Date)
    renewal_date: Mapped[date | None] = mapped_column(Date)
    department_id: Mapped[uuid.UUID | None] = mapped_column()
    team_id: Mapped[uuid.UUID | None] = mapped_column()
    project_id: Mapped[uuid.UUID | None] = mapped_column()
    integration_id: Mapped[uuid.UUID | None] = mapped_column()  # seats come from this tool
    notes: Mapped[str | None] = mapped_column(String(1000))
    created_by: Mapped[uuid.UUID | None] = mapped_column()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class SubscriptionTerm(TimestampMixin, Base):
    """Price and quantity in force from `effective_from` until the next term."""

    __tablename__ = "subscription_terms"
    __table_args__ = (
        UniqueConstraint("subscription_id", "effective_from", name="uq_subscription_terms_natural"),
        CheckConstraint("unit_price >= 0", name="unit_price_valid"),
        CheckConstraint("quantity >= 0", name="quantity_valid"),
        ForeignKeyConstraint(
            ["org_id", "subscription_id"],
            ["subscriptions.org_id", "subscriptions.id"],
            ondelete="CASCADE",
            name="fk_subscription_terms_subscription",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(index=True)
    subscription_id: Mapped[uuid.UUID] = mapped_column()
    effective_from: Mapped[date] = mapped_column(Date)
    unit_price: Mapped[Decimal] = mapped_column(Numeric(14, 2))  # USD per seat per period
    quantity: Mapped[int] = mapped_column(Integer)
    created_by: Mapped[uuid.UUID | None] = mapped_column()
