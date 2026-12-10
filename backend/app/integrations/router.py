"""Integrations API: connect providers, see sync health, map provider entities to projects.

Credentials go in and never come out: responses carry at most the last four characters.
Every change is audited without the secret.
"""

from __future__ import annotations

import json
import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.adoption.models import Seat
from app.audit import service as audit
from app.auth.deps import DB
from app.core.config import get_settings
from app.core.ratelimit import enforce_rate_limit
from app.directory.models import Project
from app.integrations import demo, tasks
from app.integrations.connectors import (
    PROVIDER_NAMES,
    PROVIDER_STATUS,
    SEAT_PROVIDERS,
    get_connector,
)
from app.integrations.connectors.aws_bedrock import external_id as aws_external_id
from app.integrations.connectors.base import ConnectorError
from app.integrations.models import (
    AttributionRule,
    ExternalEntity,
    Integration,
    SyncRun,
    UsageFact,
)
from app.integrations.sync import reattribute
from app.integrations.vault import (
    VaultUnavailable,
    encrypt_credential,
    last_four,
    redact,
)
from app.tenancy.deps import OrgContext, require
from app.tenancy.models import Organization
from app.tenancy.permissions import Permission

router = APIRouter(prefix="/api/v1", tags=["integrations"])
Reader = Annotated[OrgContext, Depends(require(Permission.INTEGRATIONS_READ))]
Writer = Annotated[OrgContext, Depends(require(Permission.INTEGRATIONS_WRITE))]

RECONCILE_TOLERANCE = Decimal("0.005")  # ±0.5%, the Phase 5 gate
STALE_AFTER = timedelta(hours=6)


def _now() -> datetime:
    return datetime.now(UTC)


# ---------- Schemas ----------


ProviderKey = Literal[
    "openai",
    "anthropic",
    "github_copilot",
    "cursor",
    "azure_openai",
    "aws_bedrock",
    "google_vertex",
    "google_workspace",
]
# Non-secret settings each provider accepts, and the ones it requires.
CONFIG_FIELDS: dict[str, tuple[set[str], set[str]]] = {
    "azure_openai": (
        {"tenant_id", "client_id", "scope", "resource_type"},
        {"tenant_id", "client_id", "scope"},
    ),
    "google_vertex": ({"table", "project", "services", "location"}, {"table"}),
    "google_workspace": ({"admin_email"}, {"admin_email"}),
}


class IntegrationCreate(BaseModel):
    provider: ProviderKey
    name: str = Field(min_length=1, max_length=120)
    # The secret: an API key, a client secret, a role ARN or a service account JSON key.
    api_key: str = Field(min_length=8, max_length=20_000)
    config: dict[str, Annotated[str, Field(max_length=500)]] = Field(
        default_factory=dict, max_length=10
    )
    backfill_days: int = Field(default=90, ge=1, le=365)
    # GitHub organization login (GitHub Copilot only).
    account: str | None = Field(
        default=None, max_length=39, pattern=r"^[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?$"
    )

    @model_validator(mode="after")
    def _account_for_copilot(self) -> IntegrationCreate:
        if self.provider == "github_copilot" and not self.account:
            raise ValueError("Enter the GitHub organization for GitHub Copilot.")
        if self.provider != "github_copilot":
            self.account = None
        allowed, required = CONFIG_FIELDS.get(self.provider, (set(), set()))
        unknown = set(self.config) - allowed
        if unknown:
            raise ValueError(f"Unknown settings for this provider: {', '.join(sorted(unknown))}.")
        self.config = {k: v.strip() for k, v in self.config.items() if v.strip()}
        missing = required - set(self.config)
        if missing:
            raise ValueError(f"Missing settings: {', '.join(sorted(missing))}.")
        return self


class IntegrationUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    paused: bool | None = None


class CredentialUpdate(BaseModel):
    api_key: str = Field(min_length=8, max_length=20_000)


class Reconciliation(BaseModel):
    window_start: date
    window_end: date
    provider_total: str
    cairn_total: str
    difference_pct: str | None
    within_tolerance: bool


class SyncRunOut(BaseModel):
    id: uuid.UUID
    trigger: str
    status: str
    window_start: date
    window_end: date
    created_at: datetime
    finished_at: datetime | None
    raw_records: int
    fact_rows: int
    held_out_rows: int
    provider_total: str | None
    cairn_total: str | None
    error_class: str | None
    error_message: str | None


class IntegrationOut(BaseModel):
    id: uuid.UUID
    provider: str
    provider_name: str
    provider_status: str  # available | beta
    name: str
    config: dict[str, str]
    status: str  # active | paused
    health: str  # syncing | healthy | stale | failing | paused
    credential_hint: str
    sync_from: date
    data_through: date | None
    last_attempt_at: datetime | None
    last_success_at: datetime | None
    last_error: str | None
    provider_refreshed_at: datetime | None
    created_at: datetime
    account: str | None
    seats: int | None  # active seats, for seat-based tools
    reconciliation: Reconciliation | None
    spend_30d: str
    held_out_rows: int


class EntityOut(BaseModel):
    id: uuid.UUID
    integration_id: uuid.UUID
    provider: str
    kind: str
    external_id: str
    name: str
    parent_external_id: str | None
    status: str | None
    hint: str | None
    discovered: bool
    last_seen_at: datetime
    spend_30d: str
    project_id: uuid.UUID | None
    project_name: str | None


class RuleCreate(BaseModel):
    entity_kind: Literal["project", "workspace", "api_key"]
    project_id: uuid.UUID
    entity_id: uuid.UUID | None = None
    pattern: str | None = Field(default=None, min_length=1, max_length=200)
    priority: int = Field(default=100, ge=0, le=10_000)


class RuleOut(BaseModel):
    id: uuid.UUID
    priority: int
    entity_kind: str
    match_type: str
    entity_id: uuid.UUID | None
    entity_name: str | None
    pattern: str | None
    project_id: uuid.UUID
    project_name: str
    created_at: datetime


# ---------- Helpers ----------


def _usd(value: Decimal | None) -> str:
    return format((value or Decimal(0)).quantize(Decimal("0.01")), "f")


def health(integration: Integration, now: datetime) -> str:
    if integration.status == "paused":
        return "paused"
    failed_last = integration.last_error is not None and (
        integration.last_success_at is None
        or (
            integration.last_attempt_at is not None
            and integration.last_attempt_at > integration.last_success_at
        )
    )
    if failed_last:
        return "failing"
    if integration.last_success_at is None:
        return "syncing"
    if now - integration.last_success_at > STALE_AFTER:
        return "stale"
    return "healthy"


def reconciliation(run: SyncRun | None) -> Reconciliation | None:
    if run is None or run.provider_total_usd is None or run.cairn_total_usd is None:
        return None
    provider, cairn = run.provider_total_usd, run.cairn_total_usd
    if provider == 0:
        pct = None
        ok = cairn == 0
    else:
        diff = (cairn - provider) / provider
        pct = format((diff * 100).quantize(Decimal("0.001")), "f")
        ok = abs(diff) <= RECONCILE_TOLERANCE
    return Reconciliation(
        window_start=run.window_start,
        window_end=run.window_end,
        provider_total=_usd(provider),
        cairn_total=_usd(cairn),
        difference_pct=pct,
        within_tolerance=ok,
    )


async def _get(db: DB, ctx: OrgContext, integration_id: uuid.UUID) -> Integration:
    integration = await db.get(Integration, integration_id)
    if integration is None or integration.org_id != ctx.org_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Integration not found.")
    return integration


async def _validate_key(
    provider: str, secret: str, account: str | None, config: dict[str, str], org_id: uuid.UUID
) -> None:
    try:
        connector = get_connector(provider, secret, account, config, str(org_id))
    except ConnectorError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, redact(exc.message, secret)) from exc
    try:
        await connector.validate()
    except ConnectorError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, redact(exc.message, secret)) from exc
    finally:
        await connector.aclose()


def _hint(provider: str, secret: str) -> str:
    """The last characters of something that identifies the credential without exposing it."""
    if provider in ("google_vertex", "google_workspace"):
        try:
            key_id = json.loads(secret).get("private_key_id")
        except (ValueError, AttributeError):
            key_id = None
        return last_four(str(key_id)) if key_id else ""
    return last_four(secret)


async def _out(db: DB, integrations: list[Integration]) -> list[IntegrationOut]:
    now = _now()
    since = now.date() - timedelta(days=29)
    out: list[IntegrationOut] = []
    for integration in integrations:
        last_ok = (
            await db.execute(
                select(SyncRun)
                .where(SyncRun.integration_id == integration.id, SyncRun.status == "succeeded")
                .order_by(SyncRun.created_at.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
        spend = (
            await db.execute(
                select(func.sum(UsageFact.cost_usd)).where(
                    UsageFact.integration_id == integration.id,
                    UsageFact.kind == "cost",
                    UsageFact.day >= since,
                )
            )
        ).scalar_one()
        seats = None
        if integration.provider in SEAT_PROVIDERS:
            seats = (
                await db.execute(
                    select(func.count()).where(
                        Seat.integration_id == integration.id, Seat.status == "active"
                    )
                )
            ).scalar_one()
        out.append(
            IntegrationOut(
                id=integration.id,
                provider=integration.provider,
                provider_name=PROVIDER_NAMES[integration.provider],
                provider_status=PROVIDER_STATUS[integration.provider],
                name=integration.name,
                config=integration.config or {},
                status=integration.status,
                health=health(integration, now),
                credential_hint=integration.credential_hint,
                sync_from=integration.sync_from,
                data_through=integration.data_through,
                last_attempt_at=integration.last_attempt_at,
                last_success_at=integration.last_success_at,
                last_error=integration.last_error,
                provider_refreshed_at=integration.provider_refreshed_at,
                created_at=integration.created_at,
                account=integration.account,
                seats=seats,
                reconciliation=reconciliation(last_ok),
                spend_30d=_usd(spend),
                held_out_rows=last_ok.held_out_rows if last_ok else 0,
            )
        )
    return out


def _snapshot(integration: Integration) -> dict[str, object]:
    return {
        "provider": integration.provider,
        "name": integration.name,
        "account": integration.account,
        "config": integration.config,
        "status": integration.status,
        "credential_hint": integration.credential_hint,
    }


# ---------- Integrations ----------


class ProviderOut(BaseModel):
    provider: str
    name: str
    status: str  # available | beta
    usable: bool  # False when this installation lacks something the connector needs
    note: str | None
    setup: dict[str, str]  # values the customer needs for setup (AWS trust policy)


@router.get("/integrations/providers", response_model=list[ProviderOut])
async def list_providers(ctx: Reader) -> list[ProviderOut]:
    settings = get_settings()
    aws_ready = bool(settings.aws_access_key_id and settings.aws_secret_access_key)
    out = []
    for key, name in PROVIDER_NAMES.items():
        setup: dict[str, str] = {}
        usable, note = True, None
        if key == "aws_bedrock":
            setup = {"external_id": aws_external_id(str(ctx.org_id))}
            if settings.aws_principal_arn:
                setup["principal_arn"] = settings.aws_principal_arn
            if not aws_ready:
                usable = False
                note = "This Cairn installation has no AWS identity configured."
        out.append(
            ProviderOut(
                provider=key,
                name=name,
                status=PROVIDER_STATUS[key],
                usable=usable,
                note=note,
                setup=setup,
            )
        )
    return out


async def _is_demo(db: DB, ctx: OrgContext) -> bool:
    return (await db.get_one(Organization, ctx.org_id)).is_demo


@router.get("/integrations", response_model=list[IntegrationOut])
async def list_integrations(ctx: Reader, db: DB) -> list[IntegrationOut]:
    if await _is_demo(db, ctx):
        # Invented, labelled DEMO, consistent with the demo spend pages; nothing is stored.
        return [
            IntegrationOut.model_validate(i)
            for i in demo.demo_integrations(str(ctx.org_id), _now())
        ]
    rows = (
        await db.execute(
            select(Integration)
            .where(Integration.org_id == ctx.org_id)
            .order_by(Integration.created_at)
        )
    ).scalars()
    return await _out(db, list(rows))


@router.post("/integrations", response_model=IntegrationOut, status_code=status.HTTP_201_CREATED)
async def create_integration(
    body: IntegrationCreate, ctx: Writer, db: DB, request: Request
) -> IntegrationOut:
    org = await db.get_one(Organization, ctx.org_id)
    if org.is_demo:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "The demo workspace cannot connect real providers. Switch to your organization.",
        )
    await enforce_rate_limit(request, f"integration-validate:{ctx.org_id}", 20, 3600)
    secret = body.api_key.strip()
    await _validate_key(body.provider, secret, body.account, body.config, ctx.org_id)
    integration = Integration(
        org_id=ctx.org_id,
        provider=body.provider,
        name=body.name.strip(),
        account=body.account,
        config=body.config,
        credential=b"",
        credential_hint=_hint(body.provider, secret),
        created_by=ctx.user.id,
        sync_from=_now().date() - timedelta(days=body.backfill_days - 1),
    )
    try:
        integration.credential = await encrypt_credential(db, ctx.org_id, integration.id, secret)
    except VaultUnavailable as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc)) from exc
    db.add(integration)
    audit.record(
        db,
        org_id=ctx.org_id,
        actor_user_id=ctx.user.id,
        action="integration.created",
        target_type="integration",
        target_id=integration.id,
        after={**_snapshot(integration), "backfill_days": body.backfill_days},
        request=request,
    )
    try:
        await db.commit()
    except IntegrityError as exc:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "An integration with that name already exists."
        ) from exc
    tasks.enqueue_sync(ctx.org_id, integration.id, "initial")
    return (await _out(db, [integration]))[0]


@router.patch("/integrations/{integration_id}", response_model=IntegrationOut)
async def update_integration(
    integration_id: uuid.UUID, body: IntegrationUpdate, ctx: Writer, db: DB, request: Request
) -> IntegrationOut:
    integration = await _get(db, ctx, integration_id)
    before = _snapshot(integration)
    if body.name is not None:
        integration.name = body.name.strip()
    if body.paused is not None:
        integration.status = "paused" if body.paused else "active"
    audit.record(
        db,
        org_id=ctx.org_id,
        actor_user_id=ctx.user.id,
        action="integration.updated",
        target_type="integration",
        target_id=integration.id,
        before=before,
        after=_snapshot(integration),
        request=request,
    )
    try:
        await db.commit()
    except IntegrityError as exc:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "An integration with that name already exists."
        ) from exc
    return (await _out(db, [integration]))[0]


@router.put("/integrations/{integration_id}/credential", response_model=IntegrationOut)
async def rotate_credential(
    integration_id: uuid.UUID, body: CredentialUpdate, ctx: Writer, db: DB, request: Request
) -> IntegrationOut:
    integration = await _get(db, ctx, integration_id)
    await enforce_rate_limit(request, f"integration-validate:{ctx.org_id}", 20, 3600)
    secret = body.api_key.strip()
    await _validate_key(
        integration.provider, secret, integration.account, integration.config or {}, ctx.org_id
    )
    before = _snapshot(integration)
    try:
        integration.credential = await encrypt_credential(db, ctx.org_id, integration.id, secret)
    except VaultUnavailable as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc)) from exc
    integration.credential_hint = _hint(integration.provider, secret)
    integration.last_error = None
    audit.record(
        db,
        org_id=ctx.org_id,
        actor_user_id=ctx.user.id,
        action="integration.credential_rotated",
        target_type="integration",
        target_id=integration.id,
        before=before,
        after=_snapshot(integration),
        request=request,
    )
    await db.commit()
    tasks.enqueue_sync(ctx.org_id, integration.id, "manual")
    return (await _out(db, [integration]))[0]


@router.delete("/integrations/{integration_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_integration(
    integration_id: uuid.UUID, ctx: Writer, db: DB, request: Request
) -> Response:
    integration = await _get(db, ctx, integration_id)
    audit.record(
        db,
        org_id=ctx.org_id,
        actor_user_id=ctx.user.id,
        action="integration.deleted",
        target_type="integration",
        target_id=integration.id,
        before=_snapshot(integration),
        request=request,
    )
    await db.delete(integration)
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/integrations/{integration_id}/sync", status_code=status.HTTP_202_ACCEPTED)
async def sync_now(
    integration_id: uuid.UUID, ctx: Writer, db: DB, request: Request
) -> dict[str, str]:
    integration = await _get(db, ctx, integration_id)
    if integration.status != "active":
        raise HTTPException(status.HTTP_409_CONFLICT, "Resume the integration before syncing.")
    await enforce_rate_limit(request, f"integration-sync:{integration.id}", 6, 3600)
    tasks.enqueue_sync(ctx.org_id, integration.id, "manual")
    return {"status": "queued"}


@router.get("/integrations/{integration_id}/runs", response_model=list[SyncRunOut])
async def list_runs(integration_id: uuid.UUID, ctx: Reader, db: DB) -> list[SyncRunOut]:
    if await _is_demo(db, ctx):
        demo_rows = demo.demo_runs(str(ctx.org_id), integration_id, _now())
        if demo_rows is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Integration not found.")
        return [SyncRunOut.model_validate(r) for r in demo_rows]
    await _get(db, ctx, integration_id)
    runs = (
        await db.execute(
            select(SyncRun)
            .where(SyncRun.integration_id == integration_id)
            .order_by(SyncRun.created_at.desc())
            .limit(20)
        )
    ).scalars()
    return [
        SyncRunOut(
            id=r.id,
            trigger=r.trigger,
            status=r.status,
            window_start=r.window_start,
            window_end=r.window_end,
            created_at=r.created_at,
            finished_at=r.finished_at,
            raw_records=r.raw_records,
            fact_rows=r.fact_rows,
            held_out_rows=r.held_out_rows,
            provider_total=_usd(r.provider_total_usd) if r.provider_total_usd is not None else None,
            cairn_total=_usd(r.cairn_total_usd) if r.cairn_total_usd is not None else None,
            error_class=r.error_class,
            error_message=r.error_message,
        )
        for r in runs
    ]


# ---------- Entities and attribution ----------


async def entity_rows(db: DB, org_id: uuid.UUID) -> list[EntityOut]:
    since = _now().date() - timedelta(days=29)
    spend_scope = dict(
        (
            await db.execute(
                select(UsageFact.scope_entity_id, func.sum(UsageFact.cost_usd))
                .where(UsageFact.org_id == org_id, UsageFact.kind == "cost", UsageFact.day >= since)
                .group_by(UsageFact.scope_entity_id)
            )
        ).all()
    )
    spend_key = dict(
        (
            await db.execute(
                select(UsageFact.api_key_entity_id, func.sum(UsageFact.cost_usd))
                .where(UsageFact.org_id == org_id, UsageFact.kind == "cost", UsageFact.day >= since)
                .group_by(UsageFact.api_key_entity_id)
            )
        ).all()
    )
    mapped = {
        r.entity_id: (r.project_id, name)
        for r, name in (
            await db.execute(
                select(AttributionRule, Project.name)
                .join(Project, Project.id == AttributionRule.project_id)
                .where(AttributionRule.org_id == org_id, AttributionRule.match_type == "entity")
                .order_by(AttributionRule.priority.desc())
            )
        )
    }
    rows = await db.execute(
        select(ExternalEntity, Integration.provider)
        .join(Integration, Integration.id == ExternalEntity.integration_id)
        .where(ExternalEntity.org_id == org_id)
        .order_by(ExternalEntity.kind, func.lower(ExternalEntity.name))
    )
    out: list[EntityOut] = []
    for entity, provider in rows:
        spend = spend_key.get(entity.id) if entity.kind == "api_key" else spend_scope.get(entity.id)
        project = mapped.get(entity.id)
        out.append(
            EntityOut(
                id=entity.id,
                integration_id=entity.integration_id,
                provider=provider,
                kind=entity.kind,
                external_id=entity.external_id,
                name=entity.name,
                parent_external_id=entity.parent_external_id,
                status=entity.status,
                hint=entity.hint,
                discovered=entity.discovered,
                last_seen_at=entity.last_seen_at,
                spend_30d=_usd(spend),
                project_id=project[0] if project else None,
                project_name=project[1] if project else None,
            )
        )
    return out


@router.get("/external-entities", response_model=list[EntityOut])
async def list_entities(ctx: Reader, db: DB) -> list[EntityOut]:
    if await _is_demo(db, ctx):
        return [EntityOut.model_validate(e) for e in demo.demo_entities(str(ctx.org_id), _now())]
    return await entity_rows(db, ctx.org_id)


async def _rule_out(db: DB, org_id: uuid.UUID) -> list[RuleOut]:
    rows = await db.execute(
        select(AttributionRule, Project.name, ExternalEntity.name)
        .join(Project, Project.id == AttributionRule.project_id)
        .outerjoin(ExternalEntity, ExternalEntity.id == AttributionRule.entity_id)
        .where(AttributionRule.org_id == org_id)
        .order_by(AttributionRule.priority, AttributionRule.created_at)
    )
    return [
        RuleOut(
            id=rule.id,
            priority=rule.priority,
            entity_kind=rule.entity_kind,
            match_type=rule.match_type,
            entity_id=rule.entity_id,
            entity_name=entity_name,
            pattern=rule.pattern,
            project_id=rule.project_id,
            project_name=project_name,
            created_at=rule.created_at,
        )
        for rule, project_name, entity_name in rows
    ]


@router.get("/attribution-rules", response_model=list[RuleOut])
async def list_rules(ctx: Reader, db: DB) -> list[RuleOut]:
    return await _rule_out(db, ctx.org_id)


@router.post(
    "/attribution-rules", response_model=list[RuleOut], status_code=status.HTTP_201_CREATED
)
async def create_rule(body: RuleCreate, ctx: Writer, db: DB, request: Request) -> list[RuleOut]:
    if (body.entity_id is None) == (body.pattern is None):
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, "Give either an entity or a name pattern, not both."
        )
    project = await db.get(Project, body.project_id)
    if project is None or project.org_id != ctx.org_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Project not found.")
    if body.entity_id is not None:
        entity = await db.get(ExternalEntity, body.entity_id)
        if entity is None or entity.org_id != ctx.org_id:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Entity not found.")
        if entity.kind != body.entity_kind:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "The entity kind does not match.")
        # One direct mapping per entity: assigning again replaces the old mapping.
        existing = (
            await db.execute(
                select(AttributionRule).where(
                    AttributionRule.org_id == ctx.org_id,
                    AttributionRule.entity_id == entity.id,
                )
            )
        ).scalars()
        for old in existing:
            await db.delete(old)
    rule = AttributionRule(
        org_id=ctx.org_id,
        priority=body.priority,
        entity_kind=body.entity_kind,
        match_type="entity" if body.entity_id else "name_contains",
        entity_id=body.entity_id,
        pattern=body.pattern.strip() if body.pattern else None,
        project_id=body.project_id,
        created_by=ctx.user.id,
    )
    db.add(rule)
    await db.flush()
    changed = await reattribute(db, ctx.org_id)
    audit.record(
        db,
        org_id=ctx.org_id,
        actor_user_id=ctx.user.id,
        action="attribution_rule.created",
        target_type="attribution_rule",
        target_id=rule.id,
        after={
            "entity_kind": rule.entity_kind,
            "match_type": rule.match_type,
            "entity_id": rule.entity_id,
            "pattern": rule.pattern,
            "project_id": rule.project_id,
            "priority": rule.priority,
            "facts_changed": changed,
        },
        request=request,
    )
    await db.commit()
    return await _rule_out(db, ctx.org_id)


@router.delete("/attribution-rules/{rule_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_rule(rule_id: uuid.UUID, ctx: Writer, db: DB, request: Request) -> Response:
    rule = await db.get(AttributionRule, rule_id)
    if rule is None or rule.org_id != ctx.org_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Rule not found.")
    snapshot = {
        "entity_kind": rule.entity_kind,
        "match_type": rule.match_type,
        "entity_id": rule.entity_id,
        "pattern": rule.pattern,
        "project_id": rule.project_id,
    }
    await db.delete(rule)
    await db.flush()
    await reattribute(db, ctx.org_id)
    audit.record(
        db,
        org_id=ctx.org_id,
        actor_user_id=ctx.user.id,
        action="attribution_rule.deleted",
        target_type="attribution_rule",
        target_id=rule_id,
        before=snapshot,
        request=request,
    )
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
