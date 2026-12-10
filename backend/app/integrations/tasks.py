"""Background syncs.

`cairn.sync_due` runs every 15 minutes (Celery beat) and queues a sync for each active
integration whose last attempt is older than the sync interval. Listing due integrations
crosses organizations, so it goes through the SECURITY DEFINER function
`cairn_due_integrations()`, which returns only IDs. Each sync then runs inside its own
organization's row-level-security context.
"""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime

import structlog
from redis.asyncio import Redis
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

import app.models  # noqa: F401  (registers every table, so foreign keys resolve in the worker)
from app.core.config import get_settings
from app.integrations.sync import run_sync
from app.spend.alerts import evaluate as evaluate_alerts
from app.worker.celery_app import celery_app

log = structlog.get_logger(__name__)
LOCK_TTL_S = 30 * 60


@asynccontextmanager
async def _session() -> AsyncIterator[AsyncSession]:
    # Each task runs in a fresh event loop (asyncio.run), so pooled connections from another
    # loop must never be reused: NullPool opens and closes a connection per checkout.
    engine = create_async_engine(get_settings().database_url, poolclass=NullPool)
    try:
        async with async_sessionmaker(engine, expire_on_commit=False)() as session:
            yield session
    finally:
        await engine.dispose()


async def _sync(org_id: str, integration_id: str, trigger: str) -> str:
    redis = Redis.from_url(get_settings().redis_url)
    lock = f"cairn:sync-lock:{integration_id}"
    try:
        if not await redis.set(lock, "1", nx=True, ex=LOCK_TTL_S):
            return "skipped: already running"
        try:
            async with _session() as db:
                run = await run_sync(db, uuid.UUID(org_id), uuid.UUID(integration_id), trigger)
                if run is not None and run.status in ("succeeded", "failed"):
                    # New data or a failure: check alert rules. Never fails the sync.
                    try:
                        await evaluate_alerts(db, uuid.UUID(org_id), datetime.now(UTC).date())
                    except Exception:
                        log.exception("alert evaluation failed", org_id=org_id)
            return run.status if run else "skipped: not active"
        finally:
            await redis.delete(lock)
    finally:
        await redis.aclose()


async def _due() -> list[tuple[str, str]]:
    async with _session() as db:
        rows = (
            await db.execute(
                text("SELECT org_id, id FROM cairn_due_integrations(:minutes)"),
                {"minutes": get_settings().sync_interval_minutes},
            )
        ).all()
    return [(str(org), str(integration)) for org, integration in rows]


@celery_app.task(name="cairn.sync_integration", acks_late=True)  # type: ignore[untyped-decorator]
def sync_integration(org_id: str, integration_id: str, trigger: str = "schedule") -> str:
    return asyncio.run(_sync(org_id, integration_id, trigger))


@celery_app.task(name="cairn.sync_due")  # type: ignore[untyped-decorator]
def sync_due() -> int:
    due = asyncio.run(_due())
    for org_id, integration_id in due:
        sync_integration.delay(org_id, integration_id, "schedule")
    log.info("sync.due_queued", count=len(due))
    return len(due)


async def _purge() -> dict[str, int]:
    async with _session() as db:
        raw, demo, sessions = (
            await db.execute(
                text("SELECT raw_records, demo_requests, sessions FROM cairn_purge_expired(:days)"),
                {"days": get_settings().demo_request_retention_days},
            )
        ).one()
        await db.commit()
    return {"raw_records": int(raw), "demo_requests": int(demo), "sessions": int(sessions)}


@celery_app.task(name="cairn.purge_expired")  # type: ignore[untyped-decorator]
def purge_expired() -> dict[str, int]:
    """Nightly retention: raw provider records older than their organization's
    retention_days, demo requests older than DEMO_REQUEST_RETENTION_DAYS, and sessions that
    ended more than 30 days ago (they hold an IP address and user agent). Usage facts
    (the daily totals every page reads) are kept until the organization is deleted."""
    counts = asyncio.run(_purge())
    log.info("retention.purged", **counts)
    return counts


async def _purge_guests() -> dict[str, int]:
    async with _session() as db:
        orgs, users = (
            await db.execute(
                text("SELECT organizations, users FROM cairn_purge_guests(:hours)"),
                {"hours": get_settings().demo_guest_ttl_hours},
            )
        ).one()
        await db.commit()
    return {"organizations": int(orgs), "users": int(users)}


@celery_app.task(name="cairn.purge_guests")  # type: ignore[untyped-decorator]
def purge_guests() -> dict[str, int]:
    """Hourly: public-demo guest accounts older than DEMO_GUEST_TTL_HOURS, with their demo
    workspaces. Does nothing on a deployment without guests."""
    counts = asyncio.run(_purge_guests())
    if counts["users"] or counts["organizations"]:
        log.info("guests.purged", **counts)
    return counts


def enqueue_sync(org_id: uuid.UUID, integration_id: uuid.UUID, trigger: str) -> None:
    sync_integration.delay(str(org_id), str(integration_id), trigger)
