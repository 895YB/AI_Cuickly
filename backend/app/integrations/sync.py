"""The sync pipeline for one integration.

    discover entities -> fetch raw rows for the window -> replace raw rows in that window
    -> rebuild facts from raw (normalize, resolve entities, attribute) -> reconcile -> commit

Re-running a window is idempotent: raw rows and facts for the window are replaced, never
appended. Providers revise recent figures, so every sync re-reads a few days it already has.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

import structlog
from sqlalchemy import delete, func, insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.adoption.models import Seat, UserActivityDaily
from app.core.config import get_settings
from app.core.db import set_context
from app.integrations.connectors import (
    ACTIVITY_NORMALIZERS,
    DIRECTORY_PROVIDERS,
    NORMALIZERS,
    get_connector,
)
from app.integrations.connectors.base import ConnectorError, DiscoveredEntity, RawRow, SeatRow
from app.integrations.directory_sync import upsert_directory
from app.integrations.models import (
    AttributionRule,
    ExternalEntity,
    Integration,
    RawRecord,
    SyncRun,
    UsageFact,
)
from app.integrations.vault import VaultError, VaultUnavailable, decrypt_credential, redact
from app.tenancy.models import Organization

log = structlog.get_logger(__name__)


def utc_now() -> datetime:
    return datetime.now(UTC)


def sync_window(integration: Integration, today: date) -> tuple[date, date]:
    settings = get_settings()
    if integration.data_through is None:
        start = integration.sync_from
    else:
        start = max(
            integration.sync_from,
            integration.data_through - timedelta(days=settings.sync_overlap_days),
        )
    return min(start, today), today


async def run_sync(
    db: AsyncSession, org_id: uuid.UUID, integration_id: uuid.UUID, trigger: str
) -> SyncRun | None:
    await set_context(db, org_id=org_id)
    integration = await db.get(Integration, integration_id)
    if integration is None or integration.status != "active":
        return None
    now = utc_now()
    start, end = sync_window(integration, now.date())
    run = SyncRun(
        org_id=org_id,
        integration_id=integration.id,
        trigger=trigger,
        window_start=start,
        window_end=end,
    )
    db.add(run)
    integration.last_attempt_at = now
    await db.commit()

    secret = ""
    try:
        secret = await decrypt_credential(db, org_id, integration.id, integration.credential)
        connector = get_connector(
            integration.provider,
            secret,
            integration.account,
            integration.config or {},
            str(org_id),
        )
        try:
            discovered = await connector.discover()
            seats = await connector.seats()
            people = (
                await connector.directory()  # type: ignore[attr-defined]
                if integration.provider in DIRECTORY_PROVIDERS
                else None
            )
            rows = [row async for row in connector.fetch(start, end)]
            provider_total = await connector.provider_total(start, end)
            refreshed = getattr(connector, "data_refreshed_at", None)
        finally:
            await connector.aclose()
    except ConnectorError as exc:
        return await _fail(db, integration, run, exc.error_class, redact(exc.message, secret))
    except (VaultError, VaultUnavailable) as exc:
        return await _fail(db, integration, run, "vault", str(exc))
    except Exception:
        log.exception("sync.unexpected_error", integration_id=str(integration.id))
        return await _fail(
            db, integration, run, "internal", "Cairn hit an unexpected error during this sync."
        )

    await upsert_entities(db, integration, discovered, now)
    await replace_raw(db, integration, rows, start, end)
    if seats is not None:
        await upsert_seats(db, integration, seats, now)
    fact_rows = held_out = 0
    if people is not None:
        fact_rows += await upsert_directory(db, integration.org_id, people)
    if integration.provider in ACTIVITY_NORMALIZERS:
        fact_rows += await rebuild_activity(db, integration, start, end)
    if integration.provider in NORMALIZERS:
        facts, held_out = await rebuild_facts(db, integration, start, end)
        fact_rows += facts
    cairn_total = (
        await cost_total(db, integration.id, start, end) if provider_total is not None else None
    )

    run.status = "succeeded"
    run.finished_at = utc_now()
    run.raw_records = len(rows) if people is None else len(people)
    run.fact_rows = fact_rows
    run.held_out_rows = held_out
    run.provider_total_usd = provider_total
    run.cairn_total_usd = cairn_total
    today = now.date()
    integration.data_through = (
        end if connector.includes_today or end < today else today - timedelta(days=1)
    )
    integration.last_success_at = run.finished_at
    integration.last_error = None
    if isinstance(refreshed, datetime):
        integration.provider_refreshed_at = refreshed
    await db.execute(
        update(Organization)
        .where(Organization.id == org_id)
        .values(data_version=Organization.data_version + 1)
    )
    await db.commit()
    log.info(
        "sync.succeeded",
        integration_id=str(integration.id),
        raw=len(rows),
        facts=fact_rows,
        held_out=held_out,
    )
    return run


async def _fail(
    db: AsyncSession, integration: Integration, run: SyncRun, error_class: str, message: str
) -> SyncRun:
    await db.rollback()
    run.status = "failed"
    run.finished_at = utc_now()
    run.error_class = error_class
    run.error_message = message[:1000]
    integration.last_error = message[:1000]
    db.add_all([run, integration])
    await db.commit()
    log.warning("sync.failed", integration_id=str(integration.id), error_class=error_class)
    return run


async def upsert_entities(
    db: AsyncSession,
    integration: Integration,
    discovered: Sequence[DiscoveredEntity],
    now: datetime,
) -> None:
    existing = {
        (e.kind, e.external_id): e
        for e in (
            await db.execute(
                select(ExternalEntity).where(ExternalEntity.integration_id == integration.id)
            )
        ).scalars()
    }
    for item in discovered:
        entity = existing.get((item.kind, item.external_id))
        if entity is None:
            entity = ExternalEntity(
                org_id=integration.org_id,
                integration_id=integration.id,
                kind=item.kind,
                external_id=item.external_id,
            )
            db.add(entity)
            existing[(item.kind, item.external_id)] = entity
        entity.name = item.name[:300]
        entity.parent_external_id = item.parent_external_id
        entity.status = item.status
        entity.hint = item.hint
        entity.discovered = True
        entity.last_seen_at = now
    await db.flush()


async def upsert_seats(
    db: AsyncSession, integration: Integration, seats: Sequence[SeatRow], now: datetime
) -> None:
    """Seats the provider lists become active; seats it no longer lists become 'removed'
    (kept, so past activity and idle-seat history stay explainable)."""
    existing = {
        s.external_user_id: s
        for s in (
            await db.execute(select(Seat).where(Seat.integration_id == integration.id))
        ).scalars()
    }
    listed: set[str] = set()
    for item in seats:
        listed.add(item.external_user_id)
        seat = existing.get(item.external_user_id)
        if seat is None:
            seat = Seat(
                org_id=integration.org_id,
                integration_id=integration.id,
                provider=integration.provider,
                external_user_id=item.external_user_id,
            )
            db.add(seat)
        seat.user_login = item.user_login[:100]
        seat.plan_type = item.plan_type
        seat.assigned_at = item.assigned_at
        seat.last_activity_at = item.last_activity_at
        seat.last_activity_editor = (item.last_activity_editor or "")[:200] or None
        seat.last_authenticated_at = item.last_authenticated_at
        seat.pending_cancellation_date = item.pending_cancellation_date
        seat.assigning_team = (item.assigning_team or "")[:200] or None
        seat.status = "active"
        seat.last_seen_at = now
    for external_id, seat in existing.items():
        if external_id not in listed:
            seat.status = "removed"
    await db.flush()


async def rebuild_activity(
    db: AsyncSession, integration: Integration, start: date, end: date
) -> int:
    """Replace per-user daily activity for [start, end] with rows rebuilt from raw records."""
    await db.execute(
        delete(UserActivityDaily).where(
            UserActivityDaily.integration_id == integration.id,
            UserActivityDaily.day >= start,
            UserActivityDaily.day <= end,
        )
    )
    raw = (
        await db.execute(
            select(RawRecord.day, RawRecord.payload).where(
                RawRecord.integration_id == integration.id,
                RawRecord.kind == "user_day",
                RawRecord.day >= start,
                RawRecord.day <= end,
            )
        )
    ).all()
    normalize = ACTIVITY_NORMALIZERS[integration.provider]
    rows: dict[tuple[date, str], dict[str, Any]] = {}
    for day, payload in raw:
        values = normalize(payload)
        rows[(day, values["external_user_id"])] = {
            "org_id": integration.org_id,
            "integration_id": integration.id,
            "provider": integration.provider,
            "day": day,
            **values,
        }
    if rows:
        await db.execute(insert(UserActivityDaily), list(rows.values()))
    return len(rows)


async def replace_raw(
    db: AsyncSession, integration: Integration, rows: Sequence[RawRow], start: date, end: date
) -> None:
    await db.execute(
        delete(RawRecord).where(
            RawRecord.integration_id == integration.id,
            RawRecord.day >= start,
            RawRecord.day <= end,
        )
    )
    unique: dict[str, RawRow] = {row.record_hash: row for row in rows}
    if unique:
        await db.execute(
            insert(RawRecord),
            [
                {
                    "org_id": integration.org_id,
                    "integration_id": integration.id,
                    "kind": row.kind,
                    "day": row.day,
                    "record_hash": digest,
                    "payload": row.payload,
                }
                for digest, row in unique.items()
            ],
        )


@dataclass
class _Rules:
    rules: list[AttributionRule]

    def project_for(
        self, scope: ExternalEntity | None, key: ExternalEntity | None
    ) -> uuid.UUID | None:
        for rule in self.rules:
            target = key if rule.entity_kind == "api_key" else scope
            if target is None or target.kind != rule.entity_kind:
                continue
            if rule.match_type == "entity" and rule.entity_id == target.id:
                return rule.project_id
            if (
                rule.match_type == "name_contains"
                and rule.pattern
                and rule.pattern.lower() in target.name.lower()
            ):
                return rule.project_id
        return None


async def load_rules(db: AsyncSession, org_id: uuid.UUID) -> _Rules:
    rules = (
        await db.execute(
            select(AttributionRule)
            .where(AttributionRule.org_id == org_id)
            .order_by(AttributionRule.priority, AttributionRule.created_at)
        )
    ).scalars()
    # Precedence: API-key rules before project/workspace rules, direct mappings before name
    # rules, then priority and age. The first match wins.
    ordered = sorted(
        rules,
        key=lambda r: (
            r.entity_kind != "api_key",
            r.match_type != "entity",
            r.priority,
            r.created_at,
        ),
    )
    return _Rules(ordered)


async def rebuild_facts(
    db: AsyncSession, integration: Integration, start: date, end: date
) -> tuple[int, int]:
    """Replace the integration's facts for [start, end] with facts rebuilt from raw rows."""
    await db.execute(
        delete(UsageFact).where(
            UsageFact.integration_id == integration.id,
            UsageFact.day >= start,
            UsageFact.day <= end,
        )
    )
    raw = (
        await db.execute(
            select(RawRecord.kind, RawRecord.day, RawRecord.payload).where(
                RawRecord.integration_id == integration.id,
                RawRecord.kind.in_(("cost", "usage")),  # per-user activity is rebuilt apart
                RawRecord.day >= start,
                RawRecord.day <= end,
            )
        )
    ).all()
    entities = {
        (e.kind, e.external_id): e
        for e in (
            await db.execute(
                select(ExternalEntity).where(ExternalEntity.integration_id == integration.id)
            )
        ).scalars()
    }
    rules = await load_rules(db, integration.org_id)
    normalize = NORMALIZERS[integration.provider]

    def resolve(kind: str | None, external_id: str | None) -> ExternalEntity | None:
        if not kind or not external_id:
            return None
        entity = entities.get((kind, external_id))
        if entity is None:
            # Seen in usage but not listed by the provider (for example a deleted key).
            entity = ExternalEntity(
                org_id=integration.org_id,
                integration_id=integration.id,
                kind=kind,
                external_id=external_id,
                name=external_id,
                discovered=False,
            )
            db.add(entity)
            entities[(kind, external_id)] = entity
        return entity

    values: list[dict[str, Any]] = []
    held_out = 0
    pending: list[tuple[dict[str, Any], ExternalEntity | None, ExternalEntity | None]] = []
    for kind, day, payload in raw:
        fact = normalize(kind, day, payload)
        if not fact.usd:
            held_out += 1
            continue
        scope = resolve(fact.scope_kind, fact.scope_id)
        key = resolve("api_key" if fact.api_key_id else None, fact.api_key_id)
        pending.append(
            (
                {
                    "org_id": integration.org_id,
                    "integration_id": integration.id,
                    "provider": integration.provider,
                    "day": fact.day,
                    "kind": fact.kind,
                    "model": fact.model,
                    "line_item": fact.line_item,
                    "cost_usd": fact.cost_usd,
                    "input_tokens": fact.input_tokens,
                    "output_tokens": fact.output_tokens,
                    "cache_read_tokens": fact.cache_read_tokens,
                    "cache_write_tokens": fact.cache_write_tokens,
                    "requests": fact.requests,
                    "evidence": "measured",
                },
                scope,
                key,
            )
        )
    await db.flush()  # new entities get their ids
    for row, scope, key in pending:
        row["scope_entity_id"] = scope.id if scope else None
        row["api_key_entity_id"] = key.id if key else None
        row["project_id"] = rules.project_for(scope, key)
        values.append(row)
    if values:
        await db.execute(insert(UsageFact), values)
    return len(values), held_out


async def cost_total(
    db: AsyncSession, integration_id: uuid.UUID, start: date, end: date
) -> Decimal:
    total = (
        await db.execute(
            select(func.coalesce(func.sum(UsageFact.cost_usd), 0)).where(
                UsageFact.integration_id == integration_id,
                UsageFact.kind == "cost",
                UsageFact.day >= start,
                UsageFact.day <= end,
            )
        )
    ).scalar_one()
    return Decimal(total)


async def reattribute(db: AsyncSession, org_id: uuid.UUID) -> int:
    """Re-apply attribution rules to every fact of the organization. Returns rows changed."""
    rules = await load_rules(db, org_id)
    entities = {
        e.id: e
        for e in (
            await db.execute(select(ExternalEntity).where(ExternalEntity.org_id == org_id))
        ).scalars()
    }
    combos = (
        await db.execute(
            select(UsageFact.scope_entity_id, UsageFact.api_key_entity_id)
            .where(UsageFact.org_id == org_id)
            .distinct()
        )
    ).all()
    changed = 0
    for scope_id, key_id in combos:
        project = rules.project_for(
            entities.get(scope_id) if scope_id else None, entities.get(key_id) if key_id else None
        )
        result = await db.execute(
            update(UsageFact)
            .where(
                UsageFact.org_id == org_id,
                UsageFact.scope_entity_id.is_not_distinct_from(scope_id),
                UsageFact.api_key_entity_id.is_not_distinct_from(key_id),
                UsageFact.project_id.is_distinct_from(project),
            )
            .values(project_id=project)
        )
        changed += result.rowcount or 0  # type: ignore[attr-defined]
    await db.execute(
        update(Organization)
        .where(Organization.id == org_id)
        .values(data_version=Organization.data_version + 1)
    )
    return changed
