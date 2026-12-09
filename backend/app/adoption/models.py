"""Adoption: AI tool seats, per-user daily activity, and links from provider identities
(for example GitHub logins) to people in the directory.

Tenant-scoped and protected by row-level security (migration 0005). Composite foreign keys on
(org_id, id) keep every reference inside one organization.
"""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKeyConstraint,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, TimestampMixin


class Seat(TimestampMixin, Base):
    """A paid seat for an AI tool, as the provider reports it (GitHub Copilot today).

    Seats the provider stops listing are kept with status 'removed', so history stays
    explainable."""

    __tablename__ = "seats"
    __table_args__ = (
        UniqueConstraint("org_id", "id", name="uq_seats_org_id_id"),
        UniqueConstraint("integration_id", "external_user_id", name="uq_seats_natural"),
        ForeignKeyConstraint(
            ["org_id", "integration_id"],
            ["integrations.org_id", "integrations.id"],
            ondelete="CASCADE",
            name="fk_seats_integration",
        ),
        CheckConstraint("status IN ('active','removed')", name="status_valid"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(index=True)
    integration_id: Mapped[uuid.UUID] = mapped_column()
    provider: Mapped[str] = mapped_column(String(20))
    external_user_id: Mapped[str] = mapped_column(String(100))
    user_login: Mapped[str] = mapped_column(String(100))
    plan_type: Mapped[str | None] = mapped_column(String(40))
    assigned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_activity_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_activity_editor: Mapped[str | None] = mapped_column(String(200))
    last_authenticated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    pending_cancellation_date: Mapped[date | None] = mapped_column(Date)
    assigning_team: Mapped[str | None] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(20), default="active", server_default="active")
    last_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class UserActivityDaily(Base):
    """One user's use of an AI tool on one UTC day, normalized from the provider's report."""

    __tablename__ = "user_activity_daily"
    __table_args__ = (
        UniqueConstraint(
            "integration_id", "day", "external_user_id", name="uq_user_activity_daily_natural"
        ),
        ForeignKeyConstraint(
            ["org_id", "integration_id"],
            ["integrations.org_id", "integrations.id"],
            ondelete="CASCADE",
            name="fk_user_activity_integration",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    org_id: Mapped[uuid.UUID] = mapped_column(index=True)
    integration_id: Mapped[uuid.UUID] = mapped_column()
    provider: Mapped[str] = mapped_column(String(20))
    day: Mapped[date] = mapped_column(Date, index=True)
    external_user_id: Mapped[str] = mapped_column(String(100))
    user_login: Mapped[str] = mapped_column(String(100))
    active: Mapped[bool] = mapped_column()
    interactions: Mapped[int] = mapped_column(Integer, default=0)
    code_generations: Mapped[int] = mapped_column(Integer, default=0)
    code_acceptances: Mapped[int] = mapped_column(Integer, default=0)
    loc_suggested: Mapped[int] = mapped_column(Integer, default=0)
    loc_added: Mapped[int] = mapped_column(Integer, default=0)
    used_chat: Mapped[bool] = mapped_column(default=False)
    used_agent: Mapped[bool] = mapped_column(default=False)
    used_cli: Mapped[bool] = mapped_column(default=False)
    # {name: activity count} for features, editors and models used that day.
    features: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    ides: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    models: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    ai_credits: Mapped[Decimal | None] = mapped_column(Numeric(20, 6))


class IdentityLink(TimestampMixin, Base):
    """A manual link from a provider identity (a GitHub login) to a person in the directory.

    Without a link, a login matches a person only when the person's external ID is exactly
    that login (case-insensitive). Cairn never guesses from names or email addresses."""

    __tablename__ = "identity_links"
    __table_args__ = (
        UniqueConstraint("org_id", "id", name="uq_identity_links_org_id_id"),
        UniqueConstraint(
            "org_id", "provider", "external_user_id", name="uq_identity_links_natural"
        ),
        ForeignKeyConstraint(["org_id"], ["organizations.id"], ondelete="CASCADE"),
        ForeignKeyConstraint(
            ["org_id", "person_id"],
            ["people.org_id", "people.id"],
            ondelete="CASCADE",
            name="fk_identity_links_person",
        ),
        CheckConstraint("provider IN ('github')", name="provider_valid"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(index=True)
    provider: Mapped[str] = mapped_column(String(20))
    external_user_id: Mapped[str] = mapped_column(String(100))
    user_login: Mapped[str] = mapped_column(String(100))
    person_id: Mapped[uuid.UUID] = mapped_column()
    created_by: Mapped[uuid.UUID | None] = mapped_column()
