"""Integrations: connections to providers, their sync runs, the raw data they return, the
entities they discover, attribution rules, and the daily facts the product reads.

Every table here is tenant-scoped and protected by row-level security (migration 0004).
Composite foreign keys on (org_id, id) keep every reference inside one organization.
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
    Index,
    Integer,
    LargeBinary,
    Numeric,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, TimestampMixin

PROVIDERS = (
    "openai",
    "anthropic",
    "github_copilot",
    "cursor",
    "azure_openai",
    "aws_bedrock",
    "google_vertex",
    "google_workspace",
)


class OrgDataKey(TimestampMixin, Base):
    """The organization's data key, wrapped by the master key. One per organization."""

    __tablename__ = "org_data_keys"
    __table_args__ = (ForeignKeyConstraint(["org_id"], ["organizations.id"], ondelete="CASCADE"),)

    org_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    wrapped_key: Mapped[bytes] = mapped_column(LargeBinary)
    key_version: Mapped[int] = mapped_column(Integer)


class Integration(TimestampMixin, Base):
    __tablename__ = "integrations"
    __table_args__ = (
        UniqueConstraint("org_id", "id", name="uq_integrations_org_id_id"),
        ForeignKeyConstraint(["org_id"], ["organizations.id"], ondelete="CASCADE"),
        CheckConstraint(
            "provider IN ('openai','anthropic','github_copilot','cursor','azure_openai',"
            "'aws_bedrock','google_vertex','google_workspace')",
            name="provider_valid",
        ),
        CheckConstraint("status IN ('active','paused')", name="status_valid"),
        Index("uq_integrations_org_name", "org_id", text("lower(name)"), unique=True),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(index=True)
    provider: Mapped[str] = mapped_column(String(20))
    name: Mapped[str] = mapped_column(String(120))
    # The provider-side account the credential is used for (the GitHub organization login).
    account: Mapped[str | None] = mapped_column(String(100))
    # Non-secret connection settings (Azure scope, BigQuery table, Workspace admin, ...).
    # Secrets never go here: they are in `credential`, encrypted.
    config: Mapped[dict[str, str]] = mapped_column(
        JSONB, default=dict, server_default=text("'{}'::jsonb")
    )
    status: Mapped[str] = mapped_column(String(20), default="active", server_default="active")
    credential: Mapped[bytes] = mapped_column(LargeBinary)
    credential_hint: Mapped[str] = mapped_column(String(8), default="", server_default="")
    created_by: Mapped[uuid.UUID | None] = mapped_column()
    sync_from: Mapped[date] = mapped_column(Date)
    data_through: Mapped[date | None] = mapped_column(Date)
    last_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_success_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(String(1000))
    provider_refreshed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class SyncRun(TimestampMixin, Base):
    __tablename__ = "sync_runs"
    __table_args__ = (
        ForeignKeyConstraint(
            ["org_id", "integration_id"],
            ["integrations.org_id", "integrations.id"],
            ondelete="CASCADE",
            name="fk_sync_runs_integration",
        ),
        CheckConstraint("status IN ('running','succeeded','failed')", name="status_valid"),
        CheckConstraint("trigger IN ('initial','schedule','manual')", name="trigger_valid"),
        Index("ix_sync_runs_integration_created", "integration_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(index=True)
    integration_id: Mapped[uuid.UUID] = mapped_column()
    trigger: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(20), default="running", server_default="running")
    window_start: Mapped[date] = mapped_column(Date)
    window_end: Mapped[date] = mapped_column(Date)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    raw_records: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    fact_rows: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    held_out_rows: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    # Reconciliation: the provider's own total for the window, and Cairn's total from facts.
    provider_total_usd: Mapped[Decimal | None] = mapped_column(Numeric(20, 8))
    cairn_total_usd: Mapped[Decimal | None] = mapped_column(Numeric(20, 8))
    error_class: Mapped[str | None] = mapped_column(String(40))
    error_message: Mapped[str | None] = mapped_column(String(1000))


class RawRecord(Base):
    """Provider rows exactly as returned. Facts are always rebuilt from these, so changing an
    attribution rule never needs another call to the provider."""

    __tablename__ = "raw_usage_records"
    __table_args__ = (
        ForeignKeyConstraint(
            ["org_id", "integration_id"],
            ["integrations.org_id", "integrations.id"],
            ondelete="CASCADE",
            name="fk_raw_usage_records_integration",
        ),
        UniqueConstraint("integration_id", "record_hash", name="uq_raw_usage_records_hash"),
        Index("ix_raw_usage_records_window", "integration_id", "kind", "day"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    org_id: Mapped[uuid.UUID] = mapped_column()
    integration_id: Mapped[uuid.UUID] = mapped_column()
    kind: Mapped[str] = mapped_column(String(20))  # cost | usage
    day: Mapped[date] = mapped_column(Date)
    record_hash: Mapped[str] = mapped_column(String(64))
    payload: Mapped[dict[str, Any]] = mapped_column()
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ExternalEntity(TimestampMixin, Base):
    """Something a provider knows about: an OpenAI project, an Anthropic workspace, an API key."""

    __tablename__ = "external_entities"
    __table_args__ = (
        UniqueConstraint("org_id", "id", name="uq_external_entities_org_id_id"),
        UniqueConstraint(
            "integration_id", "kind", "external_id", name="uq_external_entities_natural"
        ),
        ForeignKeyConstraint(
            ["org_id", "integration_id"],
            ["integrations.org_id", "integrations.id"],
            ondelete="CASCADE",
            name="fk_external_entities_integration",
        ),
        CheckConstraint("kind IN ('project','workspace','api_key')", name="kind_valid"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(index=True)
    integration_id: Mapped[uuid.UUID] = mapped_column()
    kind: Mapped[str] = mapped_column(String(20))
    external_id: Mapped[str] = mapped_column(String(200))
    name: Mapped[str] = mapped_column(String(300))
    parent_external_id: Mapped[str | None] = mapped_column(String(200))
    status: Mapped[str | None] = mapped_column(String(20))
    hint: Mapped[str | None] = mapped_column(String(40))
    discovered: Mapped[bool] = mapped_column(default=False, server_default="false")
    last_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class AttributionRule(TimestampMixin, Base):
    """Maps provider entities to a Cairn project. Lower priority numbers win."""

    __tablename__ = "attribution_rules"
    __table_args__ = (
        ForeignKeyConstraint(["org_id"], ["organizations.id"], ondelete="CASCADE"),
        ForeignKeyConstraint(
            ["org_id", "project_id"],
            ["projects.org_id", "projects.id"],
            ondelete="CASCADE",
            name="fk_attribution_rules_project",
        ),
        ForeignKeyConstraint(
            ["org_id", "entity_id"],
            ["external_entities.org_id", "external_entities.id"],
            ondelete="CASCADE",
            name="fk_attribution_rules_entity",
        ),
        CheckConstraint(
            "(match_type = 'entity' AND entity_id IS NOT NULL AND pattern IS NULL)"
            " OR (match_type = 'name_contains' AND entity_id IS NULL AND pattern IS NOT NULL)",
            name="match_valid",
        ),
        CheckConstraint("entity_kind IN ('project','workspace','api_key')", name="kind_valid"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(index=True)
    priority: Mapped[int] = mapped_column(Integer, default=100, server_default="100")
    entity_kind: Mapped[str] = mapped_column(String(20))
    match_type: Mapped[str] = mapped_column(String(20))
    entity_id: Mapped[uuid.UUID | None] = mapped_column()
    pattern: Mapped[str | None] = mapped_column(String(200))
    project_id: Mapped[uuid.UUID] = mapped_column()
    created_by: Mapped[uuid.UUID | None] = mapped_column()


class UsageFact(Base):
    """One day of cost or token usage for one combination of provider dimensions.

    `kind = 'cost'` rows carry `cost_usd` (as the provider reported it: evidence 'measured').
    `kind = 'usage'` rows carry token and request counts.
    """

    __tablename__ = "usage_facts_daily"
    __table_args__ = (
        ForeignKeyConstraint(
            ["org_id", "integration_id"],
            ["integrations.org_id", "integrations.id"],
            ondelete="CASCADE",
            name="fk_usage_facts_daily_integration",
        ),
        ForeignKeyConstraint(
            ["org_id", "scope_entity_id"],
            ["external_entities.org_id", "external_entities.id"],
            ondelete="SET NULL (scope_entity_id)",
            name="fk_usage_facts_daily_scope",
        ),
        ForeignKeyConstraint(
            ["org_id", "api_key_entity_id"],
            ["external_entities.org_id", "external_entities.id"],
            ondelete="SET NULL (api_key_entity_id)",
            name="fk_usage_facts_daily_key",
        ),
        ForeignKeyConstraint(
            ["org_id", "project_id"],
            ["projects.org_id", "projects.id"],
            ondelete="SET NULL (project_id)",
            name="fk_usage_facts_daily_project",
        ),
        CheckConstraint("kind IN ('cost','usage')", name="kind_valid"),
        CheckConstraint("evidence IN ('measured','estimated')", name="evidence_valid"),
        Index("ix_usage_facts_daily_org_day", "org_id", "day"),
        Index("ix_usage_facts_daily_integration_day", "integration_id", "day"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    org_id: Mapped[uuid.UUID] = mapped_column()
    integration_id: Mapped[uuid.UUID] = mapped_column()
    provider: Mapped[str] = mapped_column(String(20))
    day: Mapped[date] = mapped_column(Date)
    kind: Mapped[str] = mapped_column(String(10))
    scope_entity_id: Mapped[uuid.UUID | None] = mapped_column()
    api_key_entity_id: Mapped[uuid.UUID | None] = mapped_column()
    model: Mapped[str | None] = mapped_column(String(200))
    line_item: Mapped[str | None] = mapped_column(String(200))
    cost_usd: Mapped[Decimal | None] = mapped_column(Numeric(20, 8))
    input_tokens: Mapped[int] = mapped_column(BigInteger, default=0, server_default="0")
    output_tokens: Mapped[int] = mapped_column(BigInteger, default=0, server_default="0")
    cache_read_tokens: Mapped[int] = mapped_column(BigInteger, default=0, server_default="0")
    cache_write_tokens: Mapped[int] = mapped_column(BigInteger, default=0, server_default="0")
    requests: Mapped[int] = mapped_column(BigInteger, default=0, server_default="0")
    evidence: Mapped[str] = mapped_column(String(10), default="measured")
    project_id: Mapped[uuid.UUID | None] = mapped_column()
