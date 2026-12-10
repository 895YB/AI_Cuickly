"""Async SQLAlchemy engine, sessions and tenant context.

Tenant isolation is enforced twice:
1. In the application: every tenant query runs inside an organization context that was
   checked against the caller's membership.
2. In PostgreSQL: row-level security policies compare each row's org_id with the
   transaction-local setting `app.current_org`. The API's database role cannot bypass them.

The settings are applied with `set_config(..., is_local => true)` at the start of every
transaction (SQLAlchemy `after_begin` event), so they never leak between pooled connections.
"""

import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from functools import lru_cache
from typing import Any, ClassVar

from sqlalchemy import DateTime, MetaData, event, func, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, SessionTransaction, mapped_column

from app.core.config import get_settings

NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    """Declarative base for all ORM models."""

    metadata = MetaData(naming_convention=NAMING_CONVENTION)
    type_annotation_map: ClassVar[dict[Any, Any]] = {
        dict[str, Any]: JSONB,
        uuid.UUID: UUID(as_uuid=True),
    }


@event.listens_for(Base, "init", propagate=True)
def _assign_id(target: Any, args: Any, kwargs: dict[str, Any]) -> None:
    """Give new rows their UUID at construction (not at flush), so code such as audit logging
    can reference a row's id before it is inserted."""
    table = getattr(target, "__table__", None)
    if table is not None and "id" in table.c and kwargs.get("id") is None:
        if isinstance(table.c.id.type, UUID):
            kwargs["id"] = uuid.uuid4()


def _utcnow() -> datetime:
    return datetime.now(UTC)


class TimestampMixin:
    # Set in Python too, so the value is known without a database round trip.
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, server_default=func.now(), nullable=False
    )


CONTEXT_SQL = text(
    "SELECT set_config('app.current_org', :org, true),"
    " set_config('app.current_user', :usr, true),"
    " set_config('app.invite_token_hash', :inv, true)"
)


def _context_params(session: Session) -> dict[str, str]:
    org = session.info.get("org_id")
    user = session.info.get("user_id")
    return {
        "org": str(org) if org else "",
        "usr": str(user) if user else "",
        "inv": session.info.get("invite_token_hash") or "",
    }


@event.listens_for(Session, "after_begin")
def _apply_tenant_context(
    session: Session, transaction: SessionTransaction, connection: Connection
) -> None:
    connection.execute(CONTEXT_SQL, _context_params(session))


async def set_context(
    db: AsyncSession,
    *,
    org_id: uuid.UUID | None = None,
    user_id: uuid.UUID | None = None,
    invite_token_hash: str | None = None,
) -> None:
    """Set tenant context for the current and all later transactions of this session."""
    if org_id is not None:
        db.info["org_id"] = org_id
    if user_id is not None:
        db.info["user_id"] = user_id
    if invite_token_hash is not None:
        db.info["invite_token_hash"] = invite_token_hash
    if db.in_transaction():
        await db.execute(CONTEXT_SQL, _context_params(db.sync_session))


def engine_options() -> dict[str, Any]:
    """Pool and timeout options from settings. A runaway query is cancelled by PostgreSQL
    (statement_timeout) instead of holding a pooled connection indefinitely."""
    settings = get_settings()
    server_settings = {"application_name": settings.app_name}
    if settings.db_statement_timeout_ms:
        server_settings["statement_timeout"] = str(settings.db_statement_timeout_ms)
    return {
        "pool_pre_ping": True,
        "pool_size": settings.db_pool_size,
        "max_overflow": settings.db_max_overflow,
        "pool_timeout": settings.db_pool_timeout_s,
        "pool_recycle": settings.db_pool_recycle_s,
        "connect_args": {"server_settings": server_settings},
    }


@lru_cache
def get_engine() -> AsyncEngine:
    return create_async_engine(get_settings().database_url, **engine_options())


async def dispose_engine() -> None:
    """Close pooled connections on shutdown, so PostgreSQL sees clean disconnects."""
    if get_engine.cache_info().currsize:
        await get_engine().dispose()
        get_engine.cache_clear()
        get_sessionmaker.cache_clear()


@lru_cache
def get_sessionmaker() -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(get_engine(), expire_on_commit=False)


async def get_session() -> AsyncIterator[AsyncSession]:
    """FastAPI dependency yielding a session per request. Uncommitted work is rolled back."""
    async with get_sessionmaker()() as session:
        yield session
