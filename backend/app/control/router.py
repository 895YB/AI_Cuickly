"""Control API: the AI app registry, alert rules, and team access for team leads.

Cairn records decisions; it never blocks an app, revokes a key or changes a provider.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel, Field, HttpUrl
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError

from app.audit import service as audit
from app.auth.deps import DB
from app.auth.models import User
from app.control.demo import demo_apps, demo_team_leads
from app.control.models import (
    APP_CATEGORIES,
    APP_STATUSES,
    RULE_KINDS,
    AiApp,
    AiAppSource,
    AlertRule,
    TeamScope,
)
from app.control.rules import ALL_ROLES, TEAM_LEAD_KINDS, app_sources, rules_for, source_spend
from app.directory.models import Team
from app.insights.overview import utc_now
from app.insights.router import End, Start, checked_range
from app.integrations.connectors import PROVIDER_NAMES
from app.integrations.models import Integration
from app.spend.ledger import Ledger, demo_subscriptions, get_ledger
from app.spend.models import Subscription
from app.spend.service import usd
from app.tenancy.deps import OrgContext, require
from app.tenancy.models import Membership, Organization
from app.tenancy.permissions import ROLE_DESCRIPTIONS, ROLE_PERMISSIONS, Permission, Role

router = APIRouter(prefix="/api/v1", tags=["control"])
Reader = Annotated[OrgContext, Depends(require(Permission.ORG_READ))]
AppWriter = Annotated[OrgContext, Depends(require(Permission.APPS_WRITE))]
RuleWriter = Annotated[OrgContext, Depends(require(Permission.SPEND_WRITE))]
MemberReader = Annotated[OrgContext, Depends(require(Permission.MEMBERS_READ))]
MemberWriter = Annotated[OrgContext, Depends(require(Permission.MEMBERS_WRITE))]

AppStatus = Literal["approved", "under_review", "not_approved", "retired"]
AppCategory = Literal["coding_assistant", "chat_assistant", "model_api", "agent_platform", "other"]
SourceKind = Literal["integration", "subscription", "provider"]
assert set(AppStatus.__args__) == set(APP_STATUSES)  # type: ignore[attr-defined]
assert set(AppCategory.__args__) == set(APP_CATEGORIES)  # type: ignore[attr-defined]


# ---------------------------------------------------------------- app registry


class SourceRef(BaseModel):
    kind: SourceKind
    ref: str = Field(min_length=1, max_length=200)


class SourceOut(SourceRef):
    label: str
    spend: str | None  # None for team leads (registry spend is organization-wide)


class AppIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    vendor: str = Field(min_length=1, max_length=120)
    category: AppCategory = "other"
    status: AppStatus = "under_review"
    owner_team_id: uuid.UUID | None = None
    url: HttpUrl | None = None
    notes: str | None = Field(default=None, max_length=1000)
    review_by: date | None = None
    decision_note: str | None = Field(default=None, max_length=500)
    sources: list[SourceRef] = Field(default_factory=list, max_length=50)


class AppOut(BaseModel):
    id: uuid.UUID
    name: str
    vendor: str
    category: str
    status: str
    owner_team_id: uuid.UUID | None
    owner_team: str | None
    url: str | None
    notes: str | None
    review_by: date | None
    review_overdue: bool
    decision_note: str | None
    decided_by: str | None  # email
    decided_at: datetime | None
    sources: list[SourceOut]
    spend: str | None
    demo: bool = False  # invented demo row: read-only


class RegistryOut(BaseModel):
    evidence: str  # measured | demo
    currency: str = "USD"
    start: date
    end: date
    apps: list[AppOut]
    unregistered: list[SourceOut]
    counts: dict[str, int]


async def _available(
    db: DB, org: Organization, ledger: Ledger, today: date
) -> dict[tuple[str, str], str]:
    """Every source the organization's data knows about, with a label."""
    out: dict[tuple[str, str], str] = {}
    for i in (
        await db.execute(
            select(Integration).where(Integration.org_id == org.id).order_by(Integration.name)
        )
    ).scalars():
        out[("integration", str(i.id))] = f"{PROVIDER_NAMES.get(i.provider, i.provider)} · {i.name}"
    subs = list(
        (await db.execute(select(Subscription).where(Subscription.org_id == org.id))).scalars()
    )
    if org.is_demo:
        subs = [s for s, _ in demo_subscriptions(today)] + subs
        for provider in sorted({x.provider for x in ledger.lines if x.source == "usage"}):
            out[("provider", provider)] = f"API usage: {provider}"
    for s in subs:
        out[("subscription", str(s.id))] = f"Subscription: {s.name}"
    return out


@router.get("/applications", response_model=RegistryOut)
async def list_apps(ctx: Reader, db: DB, start: Start, end: End) -> RegistryOut:
    today = utc_now().date()
    start, end = checked_range(start, end, today)
    org = await db.get_one(Organization, ctx.org_id)
    ledger = await get_ledger(db, org.id, org.is_demo, start, end, today)
    available = await _available(db, org, ledger, today)
    linked = await app_sources(db, org.id)
    teams = {
        t.id: t.name
        for t in (await db.execute(select(Team).where(Team.org_id == org.id))).scalars()
    }
    emails = dict(
        (
            await db.execute(
                select(User.id, User.email)
                .join(Membership, Membership.user_id == User.id)
                .where(Membership.org_id == org.id)
            )
        ).all()
    )

    def money(value: Decimal) -> str | None:
        return None if ctx.scoped else usd(value)

    def source_out(kind: str, ref: str) -> tuple[SourceOut, Decimal]:
        spend = source_spend(ledger, kind, ref)
        label = available.get((kind, ref), f"{ref} (no longer in your data)")
        return SourceOut(kind=kind, ref=ref, label=label, spend=money(spend)), spend

    apps = []
    taken: set[tuple[str, str]] = set()
    rows = (
        await db.execute(
            select(AiApp).where(AiApp.org_id == org.id).order_by(func.lower(AiApp.name))
        )
    ).scalars()
    for a in rows:
        outs, total = [], Decimal(0)
        for s in linked.get(a.id, []):
            taken.add((s.kind, s.ref))
            o, spend = source_out(s.kind, s.ref)
            outs.append(o)
            total += spend
        apps.append(
            AppOut(
                id=a.id,
                name=a.name,
                vendor=a.vendor,
                category=a.category,
                status=a.status,
                owner_team_id=a.owner_team_id,
                owner_team=teams.get(a.owner_team_id) if a.owner_team_id else None,
                url=a.url,
                notes=a.notes,
                review_by=a.review_by,
                review_overdue=a.review_by is not None
                and a.review_by < today
                and a.status == "under_review",
                decision_note=a.decision_note,
                decided_by=emails.get(a.decided_by) if a.decided_by else None,
                decided_at=a.decided_at,
                sources=outs,
                spend=money(total),
            )
        )
    if org.is_demo:
        for d in demo_apps(today):
            outs, total = [], Decimal(0)
            for kind, ref in d.sources:
                taken.add((kind, ref))
                o, spend = source_out(kind, ref)
                outs.append(o)
                total += spend
            apps.append(
                AppOut(
                    id=d.id,
                    name=d.name,
                    vendor=d.vendor,
                    category=d.category,
                    status=d.status,
                    owner_team_id=None,
                    owner_team=d.owner_team,
                    url=None,
                    notes=d.notes,
                    review_by=d.review_by,
                    review_overdue=d.review_by is not None
                    and d.review_by < today
                    and d.status == "under_review",
                    decision_note=d.decision_note,
                    decided_by=d.decided_by,
                    decided_at=d.decided_at,
                    sources=outs,
                    spend=money(total),
                    demo=True,
                )
            )
        apps.sort(key=lambda a: a.name.lower())
    unregistered = [
        source_out(kind, ref)[0] for (kind, ref) in available if (kind, ref) not in taken
    ]
    counts = {s: sum(1 for a in apps if a.status == s) for s in APP_STATUSES}
    counts["unregistered"] = len(unregistered)
    return RegistryOut(
        evidence=ledger.evidence,
        start=start,
        end=end,
        apps=apps,
        unregistered=unregistered,
        counts=counts,
    )


async def _check(db: DB, ctx: OrgContext, body: AppIn) -> None:
    if body.owner_team_id:
        team: Any = await db.get(Team, body.owner_team_id)
        if team is None or team.org_id != ctx.org_id:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Owner team not found.")
    org = await db.get_one(Organization, ctx.org_id)
    today = utc_now().date()
    ledger = await get_ledger(db, org.id, org.is_demo, today, today, today)
    available = await _available(db, org, ledger, today)
    if org.is_demo:  # every demo provider, not just today's
        available |= {("provider", p): p for p in ("OpenAI", "Anthropic", "Google")}
    demo_rows = demo_apps(today) if org.is_demo else []
    claimed = {src for d in demo_rows for src in d.sources}
    if any(d.name.lower() == body.name.strip().lower() for d in demo_rows):
        raise HTTPException(status.HTTP_409_CONFLICT, "A demo app already has this name.")
    seen = set()
    for s in body.sources:
        key = (s.kind, s.ref)
        if key in seen:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "A source is listed twice.")
        seen.add(key)
        if key in claimed:
            raise HTTPException(status.HTTP_409_CONFLICT, f"{s.ref} already belongs to a demo app.")
        if key not in available:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                f"Unknown {s.kind}: {s.ref}. Link an integration or subscription of this "
                "organization.",
            )


def _snapshot(a: AiApp, sources: list[SourceRef]) -> dict[str, Any]:
    return {
        "name": a.name,
        "vendor": a.vendor,
        "category": a.category,
        "status": a.status,
        "owner_team_id": str(a.owner_team_id) if a.owner_team_id else None,
        "review_by": a.review_by.isoformat() if a.review_by else None,
        "decision_note": a.decision_note,
        "sources": [f"{s.kind}:{s.ref}" for s in sources],
    }


async def _save(db: DB, ctx: OrgContext, app: AiApp, body: AppIn) -> None:
    await db.execute(
        delete(AiAppSource).where(AiAppSource.org_id == ctx.org_id, AiAppSource.app_id == app.id)
    )
    for s in body.sources:
        db.add(AiAppSource(org_id=ctx.org_id, kind=s.kind, ref=s.ref, app_id=app.id))
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Another app already has this name, or one of these sources already belongs to "
            "another app.",
        ) from exc


def _apply(app: AiApp, body: AppIn, ctx: OrgContext) -> bool:
    """Copies the body onto the app; True if the decision (status) changed."""
    changed = app.status != body.status
    app.name = body.name.strip()
    app.vendor = body.vendor.strip()
    app.category = body.category
    app.status = body.status
    app.owner_team_id = body.owner_team_id
    app.url = str(body.url) if body.url else None
    app.notes = (body.notes or "").strip() or None
    app.review_by = body.review_by
    app.decision_note = (body.decision_note or "").strip() or None
    if changed or app.decided_at is None:
        app.decided_by = ctx.user.id
        app.decided_at = utc_now()
    return changed


async def _one(db: DB, ctx: OrgContext, app_id: uuid.UUID, start: date, end: date) -> AppOut:
    registry = await list_apps(ctx, db, start, end)
    return next(a for a in registry.apps if a.id == app_id)


@router.post("/applications", response_model=AppOut, status_code=status.HTTP_201_CREATED)
async def create_app(body: AppIn, ctx: AppWriter, db: DB, request: Request) -> AppOut:
    await _check(db, ctx, body)
    app = AiApp(org_id=ctx.org_id, created_by=ctx.user.id)
    _apply(app, body, ctx)
    db.add(app)
    try:
        await db.flush()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "An app with this name exists.") from exc
    audit.record(
        db,
        org_id=ctx.org_id,
        actor_user_id=ctx.user.id,
        action="app.created",
        target_type="ai_app",
        target_id=app.id,
        after=_snapshot(app, body.sources),
        request=request,
    )
    await _save(db, ctx, app, body)
    today = utc_now().date()
    return await _one(db, ctx, app.id, today.replace(day=1), today)


async def _get(db: DB, ctx: OrgContext, app_id: uuid.UUID) -> AiApp:
    app = await db.get(AiApp, app_id)
    if app is None or app.org_id != ctx.org_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "App not found.")
    return app


@router.put("/applications/{app_id}", response_model=AppOut)
async def update_app(
    app_id: uuid.UUID, body: AppIn, ctx: AppWriter, db: DB, request: Request
) -> AppOut:
    app = await _get(db, ctx, app_id)
    await _check(db, ctx, body)
    old = [
        SourceRef(kind=s.kind, ref=s.ref)
        for s in (await app_sources(db, ctx.org_id)).get(app.id, [])
    ]
    before = _snapshot(app, old)
    changed = _apply(app, body, ctx)
    audit.record(
        db,
        org_id=ctx.org_id,
        actor_user_id=ctx.user.id,
        action="app.status_changed" if changed else "app.updated",
        target_type="ai_app",
        target_id=app.id,
        before=before,
        after=_snapshot(app, body.sources),
        request=request,
    )
    await _save(db, ctx, app, body)
    today = utc_now().date()
    return await _one(db, ctx, app.id, today.replace(day=1), today)


@router.delete("/applications/{app_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_app(app_id: uuid.UUID, ctx: AppWriter, db: DB, request: Request) -> Response:
    app = await _get(db, ctx, app_id)
    audit.record(
        db,
        org_id=ctx.org_id,
        actor_user_id=ctx.user.id,
        action="app.deleted",
        target_type="ai_app",
        target_id=app.id,
        before={"name": app.name, "status": app.status},
        request=request,
    )
    await db.delete(app)
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ---------------------------------------------------------------- alert rules


class RuleOut(BaseModel):
    kind: str
    label: str
    description: str
    enabled: bool
    email: bool
    roles: list[str]
    allowed_roles: list[str]
    customized: bool


class RuleIn(BaseModel):
    enabled: bool
    email: bool
    roles: list[Literal["owner", "admin", "finance", "team_lead"]] = Field(max_length=4)


def _allowed(kind: str) -> list[str]:
    return (
        list(ALL_ROLES) if kind in TEAM_LEAD_KINDS else [r for r in ALL_ROLES if r != "team_lead"]
    )


@router.get("/alert-rules", response_model=list[RuleOut])
async def list_rules(ctx: Reader, db: DB) -> list[RuleOut]:
    rules = await rules_for(db, ctx.org_id)
    stored = set(
        (await db.execute(select(AlertRule.kind).where(AlertRule.org_id == ctx.org_id))).scalars()
    )
    return [
        RuleOut(
            kind=r.kind,
            label=r.label,
            description=r.description,
            enabled=r.enabled,
            email=r.email,
            roles=list(r.roles),
            allowed_roles=_allowed(r.kind),
            customized=r.kind in stored,
        )
        for r in rules.values()
    ]


@router.put("/alert-rules/{kind}", response_model=RuleOut)
async def put_rule(kind: str, body: RuleIn, ctx: RuleWriter, db: DB, request: Request) -> RuleOut:
    if kind not in RULE_KINDS:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Unknown alert rule.")
    roles: list[str] = sorted(set(body.roles), key=ALL_ROLES.index)
    if any(r not in _allowed(kind) for r in roles):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "Team leads can only receive budget alerts (for their own teams).",
        )
    if body.enabled and body.email and not roles:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "Choose at least one role to email."
        )
    before = (await rules_for(db, ctx.org_id))[kind]
    row = await db.get(AlertRule, (ctx.org_id, kind))
    if row is None:
        row = AlertRule(org_id=ctx.org_id, kind=kind)
        db.add(row)
    row.enabled, row.email, row.roles, row.updated_by = body.enabled, body.email, roles, ctx.user.id
    audit.record(
        db,
        org_id=ctx.org_id,
        actor_user_id=ctx.user.id,
        action="alert_rule.changed",
        target_type="alert_rule",
        target_id=kind,
        before={"enabled": before.enabled, "email": before.email, "roles": list(before.roles)},
        after={"enabled": body.enabled, "email": body.email, "roles": roles},
        request=request,
    )
    await db.commit()
    return next(r for r in await list_rules(ctx, db) if r.kind == kind)


# ---------------------------------------------------------------- access


class RoleOut(BaseModel):
    role: str
    description: str
    permissions: list[str]


class TeamRef(BaseModel):
    id: uuid.UUID
    name: str


class TeamLeadOut(BaseModel):
    user_id: uuid.UUID
    email: str
    name: str | None
    teams: list[TeamRef]
    demo: bool = False  # invented demo team lead: read-only


class AccessOut(BaseModel):
    roles: list[RoleOut]
    team_leads: list[TeamLeadOut]
    teams: list[TeamRef]


class ScopeIn(BaseModel):
    team_ids: list[uuid.UUID] = Field(max_length=500)


@router.get("/control/access", response_model=AccessOut)
async def access(ctx: MemberReader, db: DB) -> AccessOut:
    teams = {
        t.id: t.name
        for t in (
            await db.execute(select(Team).where(Team.org_id == ctx.org_id).order_by(Team.name))
        ).scalars()
    }
    scopes: dict[uuid.UUID, list[uuid.UUID]] = {}
    for user_id, team_id in await db.execute(
        select(TeamScope.user_id, TeamScope.team_id).where(TeamScope.org_id == ctx.org_id)
    ):
        scopes.setdefault(user_id, []).append(team_id)
    org = await db.get_one(Organization, ctx.org_id)
    demo_leads = (
        [
            TeamLeadOut(
                user_id=d.user_id,
                email=d.email,
                name=d.name,
                teams=[TeamRef(id=i, name=n) for i, n in d.teams],
                demo=True,
            )
            for d in demo_team_leads()
        ]
        if org.is_demo
        else []
    )
    leads = await db.execute(
        select(User.id, User.email, User.name)
        .join(Membership, Membership.user_id == User.id)
        .where(Membership.org_id == ctx.org_id, Membership.role == Role.TEAM_LEAD)
        .order_by(User.email)
    )
    return AccessOut(
        roles=[
            RoleOut(
                role=r.value,
                description=ROLE_DESCRIPTIONS[r],
                permissions=sorted(p.value for p in ROLE_PERMISSIONS[r]),
            )
            for r in Role
        ],
        team_leads=[
            TeamLeadOut(
                user_id=uid,
                email=email,
                name=name,
                teams=sorted(
                    (TeamRef(id=t, name=teams[t]) for t in scopes.get(uid, []) if t in teams),
                    key=lambda t: t.name.lower(),
                ),
            )
            for uid, email, name in leads
        ]
        + demo_leads,
        teams=[TeamRef(id=k, name=v) for k, v in teams.items()],
    )


@router.put("/control/team-scopes/{user_id}", response_model=TeamLeadOut)
async def put_scope(
    user_id: uuid.UUID, body: ScopeIn, ctx: MemberWriter, db: DB, request: Request
) -> TeamLeadOut:
    member = (
        await db.execute(
            select(Membership).where(Membership.org_id == ctx.org_id, Membership.user_id == user_id)
        )
    ).scalar_one_or_none()
    if member is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Member not found.")
    if member.role != Role.TEAM_LEAD:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "Only team leads are limited to teams."
        )
    wanted = set(body.team_ids)
    known = set(
        (
            await db.execute(select(Team.id).where(Team.org_id == ctx.org_id, Team.id.in_(wanted)))
        ).scalars()
    )
    if wanted - known:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Unknown team.")
    before = sorted(
        str(t)
        for t in (
            await db.execute(
                select(TeamScope.team_id).where(
                    TeamScope.org_id == ctx.org_id, TeamScope.user_id == user_id
                )
            )
        ).scalars()
    )
    await db.execute(
        delete(TeamScope).where(TeamScope.org_id == ctx.org_id, TeamScope.user_id == user_id)
    )
    for t in wanted:
        db.add(TeamScope(org_id=ctx.org_id, user_id=user_id, team_id=t))
    audit.record(
        db,
        org_id=ctx.org_id,
        actor_user_id=ctx.user.id,
        action="member.team_scope_changed",
        target_type="membership",
        target_id=member.id,
        before={"teams": before},
        after={"teams": sorted(str(t) for t in wanted)},
        request=request,
    )
    await db.commit()
    return next(t for t in (await access(ctx, db)).team_leads if t.user_id == user_id)
