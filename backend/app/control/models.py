"""Control (Phase 9): team scopes for team leads, the AI app registry, and alert rules.

Cairn records decisions here; it never blocks, revokes or changes anything in a provider.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKeyConstraint,
    Index,
    PrimaryKeyConstraint,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, TimestampMixin

APP_STATUSES = ("approved", "under_review", "not_approved", "retired")
APP_CATEGORIES = ("coding_assistant", "chat_assistant", "model_api", "agent_platform", "other")
SOURCE_KINDS = ("integration", "subscription", "provider")
RULE_KINDS = (
    "budget_threshold",
    "budget_forecast",
    "anomaly",
    "unapproved_app",
    "integration_failing",
)


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


class TeamScope(Base):
    """A team a team lead may see. A team lead with no scopes sees no spend."""

    __tablename__ = "team_scopes"
    __table_args__ = (
        PrimaryKeyConstraint("org_id", "user_id", "team_id", name="pk_team_scopes"),
        ForeignKeyConstraint(["org_id"], ["organizations.id"], ondelete="CASCADE"),
        ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        ForeignKeyConstraint(
            ["org_id", "team_id"],
            ["teams.org_id", "teams.id"],
            ondelete="CASCADE",
            name="fk_team_scopes_team",
        ),
    )

    org_id: Mapped[uuid.UUID] = mapped_column()
    user_id: Mapped[uuid.UUID] = mapped_column()
    team_id: Mapped[uuid.UUID] = mapped_column()


class AiApp(TimestampMixin, Base):
    """An AI app or service the organization has made a decision about."""

    __tablename__ = "ai_apps"
    __table_args__ = (
        UniqueConstraint("org_id", "id", name="uq_ai_apps_org_id_id"),
        Index("uq_ai_apps_org_name", "org_id", text("lower(name)"), unique=True),
        CheckConstraint(_in("status", APP_STATUSES), name="status_valid"),
        CheckConstraint(_in("category", APP_CATEGORIES), name="category_valid"),
        ForeignKeyConstraint(["org_id"], ["organizations.id"], ondelete="CASCADE"),
        ForeignKeyConstraint(
            ["org_id", "owner_team_id"],
            ["teams.org_id", "teams.id"],
            ondelete="SET NULL (owner_team_id)",
            name="fk_ai_apps_owner_team",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(index=True)
    name: Mapped[str] = mapped_column(String(120))
    vendor: Mapped[str] = mapped_column(String(120))
    category: Mapped[str] = mapped_column(String(30), default="other")
    status: Mapped[str] = mapped_column(String(20), default="under_review")
    owner_team_id: Mapped[uuid.UUID | None] = mapped_column()
    url: Mapped[str | None] = mapped_column(String(500))
    notes: Mapped[str | None] = mapped_column(String(1000))
    review_by: Mapped[date | None] = mapped_column(Date)
    decision_note: Mapped[str | None] = mapped_column(String(500))
    decided_by: Mapped[uuid.UUID | None] = mapped_column()
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[uuid.UUID | None] = mapped_column()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class AiAppSource(Base):
    """Data that belongs to an app: a connected integration, a subscription, or (demo only)
    a provider. Each source belongs to at most one app."""

    __tablename__ = "ai_app_sources"
    __table_args__ = (
        PrimaryKeyConstraint("org_id", "kind", "ref", name="pk_ai_app_sources"),
        CheckConstraint(_in("kind", SOURCE_KINDS), name="kind_valid"),
        ForeignKeyConstraint(
            ["org_id", "app_id"],
            ["ai_apps.org_id", "ai_apps.id"],
            ondelete="CASCADE",
            name="fk_ai_app_sources_app",
        ),
    )

    org_id: Mapped[uuid.UUID] = mapped_column()
    kind: Mapped[str] = mapped_column(String(20))
    ref: Mapped[str] = mapped_column(String(200))
    app_id: Mapped[uuid.UUID] = mapped_column(index=True)


class AlertRule(Base):
    """Per organization and alert kind: whether it fires, and who is emailed. Without a row the
    defaults in app.control.rules apply."""

    __tablename__ = "alert_rules"
    __table_args__ = (
        PrimaryKeyConstraint("org_id", "kind", name="pk_alert_rules"),
        CheckConstraint(_in("kind", RULE_KINDS), name="kind_valid"),
        CheckConstraint(
            "roles <@ ARRAY['owner','admin','finance','team_lead']::varchar[]",
            name="roles_valid",
        ),
        ForeignKeyConstraint(["org_id"], ["organizations.id"], ondelete="CASCADE"),
    )

    org_id: Mapped[uuid.UUID] = mapped_column()
    kind: Mapped[str] = mapped_column(String(30))
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    email: Mapped[bool] = mapped_column(Boolean, default=True)
    roles: Mapped[list[str]] = mapped_column(ARRAY(String(20)))
    updated_by: Mapped[uuid.UUID | None] = mapped_column()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
