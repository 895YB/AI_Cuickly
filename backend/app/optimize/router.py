"""Optimization API: recommendations with their assumptions, the decision lifecycle, the
model price catalog and the model comparison lab.

Actions record decisions only. Cairn never changes seats, keys or models at a provider.
"""

from __future__ import annotations

import uuid
from collections import defaultdict
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from pydantic import BaseModel, Field, HttpUrl, field_validator, model_validator
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.audit import service as audit
from app.auth.deps import DB
from app.auth.models import User
from app.insights.overview import utc_now
from app.integrations.connectors import PROVIDER_NAMES
from app.optimize import service
from app.optimize.models import RULES, ModelPrice, OptimizeSettings, Recommendation
from app.optimize.rules import PRICED_TYPES, cents, workload_cost
from app.spend.ledger import get_ledger
from app.spend.service import usd
from app.tenancy.deps import OrgContext, require
from app.tenancy.models import Membership, Organization
from app.tenancy.permissions import Permission

router = APIRouter(prefix="/api/v1", tags=["optimization"])
Reader = Annotated[OrgContext, Depends(require(Permission.ORG_READ))]
Writer = Annotated[OrgContext, Depends(require(Permission.SPEND_WRITE))]

RuleKey = Literal["unused_seats", "duplicate_tools", "idle_keys", "model_mix", "budget_risk"]
Status = Literal["open", "accepted", "dismissed", "realized"]
Confidence = Literal["high", "medium", "low"]
assert set(RuleKey.__args__) == set(RULES)  # type: ignore[attr-defined]

RULE_LABELS = {
    "unused_seats": "Unused seats",
    "duplicate_tools": "Duplicate tools",
    "idle_keys": "Idle API keys",
    "model_mix": "Cheaper model candidates",
    "budget_risk": "Budget risk",
}
TRACKED = ("unused_seats", "model_mix")


# ---------------------------------------------------------------- recommendations


class InputOut(BaseModel):
    name: str
    value: str
    source: str


class EvidenceOut(BaseModel):
    label: str
    detail: str


class RecommendationOut(BaseModel):
    id: uuid.UUID
    rule: RuleKey
    rule_label: str
    title: str
    kind: Literal["savings", "hygiene", "risk"]
    confidence: Confidence
    est_monthly_savings: str | None  # estimated
    formula: str
    assumptions: list[InputOut]
    evidence: list[EvidenceOut]
    evidence_hidden: int  # people rows hidden from roles that cannot see members
    status: Status
    still_applies: bool
    reason: str | None
    baseline_monthly_cost: str | None
    current_monthly_cost: str | None
    measured_change: str | None  # baseline − current, measured from your data
    realized_monthly_savings: str | None
    trackable: bool
    decided_by: str | None
    decided_at: datetime | None
    first_seen_at: datetime


class Totals(BaseModel):
    open_savings: str  # estimated, open and still applying, high or medium confidence
    open_savings_low: str  # estimated, low-confidence candidates, kept out of the headline
    open_count: int
    accepted_savings: str  # estimated
    realized_savings: str  # measured
    unpriced: int  # open savings items with no estimate


class RecommendationsOut(BaseModel):
    evidence: Literal["measured", "demo"]
    window_start: date
    window_end: date
    totals: Totals
    counts: dict[str, int]
    items: list[RecommendationOut]


def _money(value: Decimal | None) -> str | None:
    return usd(value) if value is not None else None


def _change(r: Recommendation) -> Decimal | None:
    if r.baseline_monthly_cost is None or r.current_monthly_cost is None:
        return None
    return cents(r.baseline_monthly_cost - r.current_monthly_cost)


def _visible(ctx: OrgContext, r: Recommendation) -> bool:
    return ctx.teams is None or (r.team_id is not None and r.team_id in ctx.teams)


def _out(ctx: OrgContext, r: Recommendation, emails: dict[uuid.UUID, str]) -> RecommendationOut:
    people = Permission.MEMBERS_READ in ctx.permissions
    shown = [e for e in r.evidence if people or not e.get("person")]
    return RecommendationOut(
        id=r.id,
        rule=r.rule_key,
        rule_label=RULE_LABELS[r.rule_key],
        title=r.title,
        kind=r.kind,
        confidence=r.confidence,
        est_monthly_savings=_money(r.est_monthly_savings),
        formula=r.formula,
        assumptions=[InputOut(**a) for a in r.assumptions],
        evidence=[EvidenceOut(label=e["label"], detail=e["detail"]) for e in shown],
        evidence_hidden=len(r.evidence) - len(shown),
        status=r.status,
        still_applies=r.still_applies,
        reason=r.reason,
        baseline_monthly_cost=_money(r.baseline_monthly_cost),
        current_monthly_cost=_money(r.current_monthly_cost),
        measured_change=_money(_change(r)),
        realized_monthly_savings=_money(r.realized_monthly_savings),
        trackable=r.rule_key in TRACKED,
        decided_by=emails.get(r.decided_by) if r.decided_by else None,
        decided_at=r.decided_at,
        first_seen_at=r.first_seen_at,
    )


async def _emails(db: DB, org_id: uuid.UUID) -> dict[uuid.UUID, str]:
    return dict(
        (
            await db.execute(
                select(User.id, User.email)
                .join(Membership, Membership.user_id == User.id)
                .where(Membership.org_id == org_id)
            )
        ).all()
    )


def _sort_key(r: Recommendation) -> tuple[int, int, int, Decimal, str]:
    order = {"open": 0, "accepted": 1, "realized": 2, "dismissed": 3}
    return (
        order[r.status] + (0 if r.still_applies or r.status != "open" else 4),
        {"high": 0, "medium": 1, "low": 2}[r.confidence],
        {"savings": 0, "risk": 1, "hygiene": 2}[r.kind],
        -(r.est_monthly_savings or Decimal(-1)),
        r.title,
    )


@router.get("/recommendations", response_model=RecommendationsOut)
async def list_recommendations(
    ctx: Reader,
    db: DB,
    status_: Annotated[Status | None, Query(alias="status")] = None,
    rule: RuleKey | None = None,
    confidence: Confidence | None = None,
) -> RecommendationsOut:
    today = utc_now().date()
    org = await db.get_one(Organization, ctx.org_id)
    rows = [r for r in await service.refresh(db, org, today) if _visible(ctx, r)]
    emails = await _emails(db, org.id)
    live = [r for r in rows if r.status == "open" and r.still_applies]

    def total(items: list[Recommendation], field: str) -> str:
        return usd(sum((getattr(r, field) or Decimal(0) for r in items), Decimal(0)))

    totals = Totals(
        open_savings=total(
            [r for r in live if r.kind == "savings" and r.confidence != "low"],
            "est_monthly_savings",
        ),
        open_savings_low=total(
            [r for r in live if r.kind == "savings" and r.confidence == "low"],
            "est_monthly_savings",
        ),
        open_count=len(live),
        accepted_savings=total([r for r in rows if r.status == "accepted"], "est_monthly_savings"),
        realized_savings=total(
            [r for r in rows if r.status == "realized"], "realized_monthly_savings"
        ),
        unpriced=sum(1 for r in live if r.kind == "savings" and r.est_monthly_savings is None),
    )
    counts: dict[str, int] = defaultdict(int)
    for r in rows:
        counts[r.status if r.still_applies or r.status != "open" else "resolved"] += 1
    picked = [
        r
        for r in rows
        if (status_ is None or r.status == status_)
        and (rule is None or r.rule_key == rule)
        and (confidence is None or r.confidence == confidence)
    ]
    start, end = service.window(today)
    return RecommendationsOut(
        evidence="demo" if org.is_demo else "measured",
        window_start=start,
        window_end=end,
        totals=totals,
        counts=dict(counts),
        items=[_out(ctx, r, emails) for r in sorted(picked, key=_sort_key)],
    )


async def _get(db: DB, ctx: OrgContext, rec_id: uuid.UUID) -> Recommendation:
    r = await db.get(Recommendation, rec_id)
    if r is None or r.org_id != ctx.org_id or not _visible(ctx, r):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Recommendation not found.")
    return r


@router.get("/recommendations/{rec_id}", response_model=RecommendationOut)
async def get_recommendation(rec_id: uuid.UUID, ctx: Reader, db: DB) -> RecommendationOut:
    return _out(ctx, await _get(db, ctx, rec_id), await _emails(db, ctx.org_id))


Action = Literal["accept", "dismiss", "mark_realized", "reopen"]
ALLOWED: dict[str, tuple[str, ...]] = {
    "accept": ("open",),
    "dismiss": ("open", "accepted"),
    "mark_realized": ("accepted",),
    "reopen": ("accepted", "dismissed", "realized"),
}
TARGET = {
    "accept": "accepted",
    "dismiss": "dismissed",
    "mark_realized": "realized",
    "reopen": "open",
}


class ActionIn(BaseModel):
    action: Action
    reason: str | None = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def _reason(self) -> ActionIn:
        if self.reason is not None:
            self.reason = self.reason.strip() or None
        if self.action == "dismiss" and not self.reason:
            raise ValueError("Say why you are dismissing it.")
        return self


@router.post("/recommendations/{rec_id}/actions", response_model=RecommendationOut)
async def act(
    rec_id: uuid.UUID, body: ActionIn, ctx: Writer, db: DB, request: Request
) -> RecommendationOut:
    """Records a decision only. Never changes anything at a provider."""
    r = await _get(db, ctx, rec_id)
    if r.status not in ALLOWED[body.action]:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"A recommendation that is {r.status} cannot be changed with “{body.action}”.",
        )
    before = {"status": r.status, "reason": r.reason}
    r.status = TARGET[body.action]
    r.reason = body.reason
    r.decided_by = ctx.user.id
    r.decided_at = utc_now()
    if body.action == "mark_realized":
        change = _change(r) if r.rule_key in TRACKED else None
        r.realized_monthly_savings = max(change, Decimal(0)) if change is not None else None
    elif body.action == "reopen":
        r.realized_monthly_savings = None
    audit.record(
        db,
        org_id=ctx.org_id,
        actor_user_id=ctx.user.id,
        action=f"recommendation.{TARGET[body.action]}"
        if body.action != "reopen"
        else "recommendation.reopened",
        target_type="recommendation",
        target_id=r.id,
        before=before,
        after={
            "status": r.status,
            "reason": r.reason,
            "title": r.title,
            "est_monthly_savings": str(r.est_monthly_savings)
            if r.est_monthly_savings is not None
            else None,
            "realized_monthly_savings": str(r.realized_monthly_savings)
            if r.realized_monthly_savings is not None
            else None,
        },
        request=request,
    )
    await db.commit()
    await db.refresh(r)
    return _out(ctx, r, await _emails(db, ctx.org_id))


# ---------------------------------------------------------------- settings


class SettingsIO(BaseModel):
    unused_seat_days: int = Field(ge=7, le=365)
    idle_key_days: int = Field(ge=7, le=365)
    model_mix_min_usd: Decimal = Field(ge=0, le=1_000_000, decimal_places=2)
    model_mix_min_pct: int = Field(ge=5, le=95)


@router.get("/optimization/settings", response_model=SettingsIO)
async def get_settings(ctx: Reader, db: DB) -> SettingsIO:
    return SettingsIO(**await service.settings_for(db, ctx.org_id))


@router.put("/optimization/settings", response_model=SettingsIO)
async def put_settings(body: SettingsIO, ctx: Writer, db: DB, request: Request) -> SettingsIO:
    before = await service.settings_for(db, ctx.org_id)
    row = await db.get(OptimizeSettings, ctx.org_id)
    if row is None:
        row = OptimizeSettings(org_id=ctx.org_id)
        db.add(row)
    for k, v in body.model_dump().items():
        setattr(row, k, v)
    row.updated_by = ctx.user.id
    audit.record(
        db,
        org_id=ctx.org_id,
        actor_user_id=ctx.user.id,
        action="optimization.settings_changed",
        target_type="optimize_settings",
        target_id=ctx.org_id,
        before={k: str(v) for k, v in before.items()},
        after={k: str(v) for k, v in body.model_dump().items()},
        request=request,
    )
    await db.commit()
    return body


# ---------------------------------------------------------------- price catalog

PerM = Annotated[Decimal, Field(ge=0, le=100_000, decimal_places=4)]


class PriceIn(BaseModel):
    provider: str = Field(min_length=1, max_length=40, pattern=r"^[a-z0-9_]+$")
    model: str = Field(min_length=1, max_length=200)
    family: str | None = Field(default=None, max_length=100)
    input_per_m: PerM
    output_per_m: PerM
    cache_read_per_m: PerM | None = None
    cache_write_per_m: PerM | None = None
    source_url: HttpUrl
    checked_on: date

    @field_validator("model", "family")
    @classmethod
    def _strip(cls, v: str | None) -> str | None:
        return v.strip() or None if v is not None else None

    @field_validator("source_url")
    @classmethod
    def _https(cls, v: HttpUrl) -> HttpUrl:
        if v.scheme != "https":
            raise ValueError("Use the https:// link of the page the price comes from.")
        return v

    @field_validator("checked_on")
    @classmethod
    def _past(cls, v: date) -> date:
        if v > utc_now().date():
            raise ValueError("The date checked cannot be in the future.")
        return v


class PriceOut(BaseModel):
    id: uuid.UUID
    provider: str
    provider_label: str
    model: str
    family: str | None
    input_per_m: str
    output_per_m: str
    cache_read_per_m: str | None
    cache_write_per_m: str | None
    source_url: str
    checked_on: date
    age_days: int
    updated_by: str | None
    updated_at: datetime


def _rate(v: Decimal | None) -> str | None:
    """USD per 1M tokens with at least two decimals and no trailing zeros past them."""
    if v is None:
        return None
    whole, _, frac = f"{v:.4f}".partition(".")
    return f"${int(whole):,}.{frac.rstrip('0').ljust(2, '0')}"


def _price_out(p: ModelPrice, emails: dict[uuid.UUID, str]) -> PriceOut:
    return PriceOut(
        id=p.id,
        provider=p.provider,
        provider_label=PROVIDER_NAMES.get(p.provider, p.provider),
        model=p.model,
        family=p.family,
        input_per_m=_rate(p.input_per_m) or "",
        output_per_m=_rate(p.output_per_m) or "",
        cache_read_per_m=_rate(p.cache_read_per_m),
        cache_write_per_m=_rate(p.cache_write_per_m),
        source_url=p.source_url,
        checked_on=p.checked_on,
        age_days=(utc_now().date() - p.checked_on).days,
        updated_by=emails.get(p.updated_by) if p.updated_by else None,
        updated_at=p.updated_at,
    )


def _snapshot(p: ModelPrice) -> dict[str, Any]:
    return {
        "provider": p.provider,
        "model": p.model,
        "family": p.family,
        "input_per_m": str(p.input_per_m),
        "output_per_m": str(p.output_per_m),
        "cache_read_per_m": str(p.cache_read_per_m) if p.cache_read_per_m is not None else None,
        "cache_write_per_m": str(p.cache_write_per_m) if p.cache_write_per_m is not None else None,
        "source_url": p.source_url,
        "checked_on": p.checked_on.isoformat(),
    }


def _apply(p: ModelPrice, body: PriceIn, ctx: OrgContext) -> None:
    data = body.model_dump()
    data["source_url"] = str(body.source_url)
    for k, v in data.items():
        setattr(p, k, v)
    p.updated_by = ctx.user.id


async def _commit(db: DB) -> None:
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(
            status.HTTP_409_CONFLICT, "That model already has a price in the catalog."
        ) from exc


@router.get("/model-prices", response_model=list[PriceOut])
async def list_prices(ctx: Reader, db: DB) -> list[PriceOut]:
    rows = (
        await db.execute(
            select(ModelPrice)
            .where(ModelPrice.org_id == ctx.org_id)
            .order_by(ModelPrice.provider, func.lower(ModelPrice.model))
        )
    ).scalars()
    emails = await _emails(db, ctx.org_id)
    return [_price_out(p, emails) for p in rows]


@router.post("/model-prices", response_model=PriceOut, status_code=status.HTTP_201_CREATED)
async def create_price(body: PriceIn, ctx: Writer, db: DB, request: Request) -> PriceOut:
    p = ModelPrice(id=uuid.uuid4(), org_id=ctx.org_id)
    _apply(p, body, ctx)
    db.add(p)
    audit.record(
        db,
        org_id=ctx.org_id,
        actor_user_id=ctx.user.id,
        action="model_price.created",
        target_type="model_price",
        target_id=p.id,
        after=_snapshot(p),
        request=request,
    )
    await _commit(db)
    await db.refresh(p)
    return _price_out(p, await _emails(db, ctx.org_id))


async def _get_price(db: DB, ctx: OrgContext, price_id: uuid.UUID) -> ModelPrice:
    p = await db.get(ModelPrice, price_id)
    if p is None or p.org_id != ctx.org_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Price not found.")
    return p


@router.put("/model-prices/{price_id}", response_model=PriceOut)
async def update_price(
    price_id: uuid.UUID, body: PriceIn, ctx: Writer, db: DB, request: Request
) -> PriceOut:
    p = await _get_price(db, ctx, price_id)
    before = _snapshot(p)
    _apply(p, body, ctx)
    audit.record(
        db,
        org_id=ctx.org_id,
        actor_user_id=ctx.user.id,
        action="model_price.updated",
        target_type="model_price",
        target_id=p.id,
        before=before,
        after=_snapshot(p),
        request=request,
    )
    await _commit(db)
    await db.refresh(p)
    return _price_out(p, await _emails(db, ctx.org_id))


@router.delete("/model-prices/{price_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_price(price_id: uuid.UUID, ctx: Writer, db: DB, request: Request) -> Response:
    p = await _get_price(db, ctx, price_id)
    audit.record(
        db,
        org_id=ctx.org_id,
        actor_user_id=ctx.user.id,
        action="model_price.deleted",
        target_type="model_price",
        target_id=p.id,
        before=_snapshot(p),
        request=request,
    )
    await db.delete(p)
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ---------------------------------------------------------------- model comparison lab


class LabRow(BaseModel):
    provider: str
    provider_label: str
    model: str
    in_use: bool
    tokens: dict[str, int]
    measured_cost: str | None  # last 30 days, measured
    measured_per_m: dict[str, str]  # by token type, measured
    catalog: PriceOut | None
    catalog_cost: str | None  # the same tokens at the catalog price (computed)
    catalog_gap: str | None  # measured − catalog cost


class LabOut(BaseModel):
    evidence: Literal["measured", "demo"]
    window_start: date
    window_end: date
    rows: list[LabRow]
    quality: str
    latency: str


@router.get("/optimization/models", response_model=LabOut)
async def model_lab(ctx: Reader, db: DB) -> LabOut:
    today = utc_now().date()
    org = await db.get_one(Organization, ctx.org_id)
    start, end = service.window(today)
    ledger = (await get_ledger(db, org.id, org.is_demo, start, end, today)).scoped(ctx.teams)
    tokens: dict[tuple[str, str], dict[str, int]] = defaultdict(lambda: defaultdict(int))
    cost: dict[tuple[str, str], dict[str, Decimal]] = defaultdict(lambda: defaultdict(Decimal))
    for t in ledger.tokens:
        if t.token_type in PRICED_TYPES:
            tokens[(t.provider, t.model)][t.token_type] += t.tokens
    for x in ledger.lines:
        if x.source == "usage" and x.model and x.token_type in PRICED_TYPES:
            cost[(x.provider, x.model)][x.token_type] += x.cost
    emails = await _emails(db, org.id)
    prices = {
        (p.provider, p.model.lower()): p
        for p in (await db.execute(select(ModelPrice).where(ModelPrice.org_id == org.id))).scalars()
    }
    catalog = service.catalog_rates(list(prices.values()))
    rows = []
    for key in sorted(set(tokens) | set(cost), key=lambda k: -sum(cost[k].values())):
        provider, model = key
        used = {k: v for k, v in tokens[key].items() if v}
        c = cost[key]
        price = prices.pop((provider, model.lower()), None)
        rate = catalog.get((provider, model.lower()))
        cat_cost = workload_cost(used, rate) if rate and used else None
        measured = sum(c.values(), Decimal(0))
        rows.append(
            LabRow(
                provider=provider,
                provider_label=PROVIDER_NAMES.get(provider, provider),
                model=model,
                in_use=True,
                tokens=used,
                measured_cost=usd(measured),
                measured_per_m={
                    k: usd(c[k] / n * 1_000_000) for k, n in used.items() if n and c.get(k)
                },
                catalog=_price_out(price, emails) if price else None,
                catalog_cost=usd(cat_cost) if cat_cost is not None else None,
                catalog_gap=usd(measured - cat_cost) if cat_cost is not None else None,
            )
        )
    for p in sorted(prices.values(), key=lambda p: (p.provider, p.model.lower())):
        rows.append(
            LabRow(
                provider=p.provider,
                provider_label=PROVIDER_NAMES.get(p.provider, p.provider),
                model=p.model,
                in_use=False,
                tokens={},
                measured_cost=None,
                measured_per_m={},
                catalog=_price_out(p, emails),
                catalog_cost=None,
                catalog_gap=None,
            )
        )
    return LabOut(
        evidence="demo" if org.is_demo else "measured",
        window_start=start,
        window_end=end,
        rows=rows,
        quality="Not measured. Connect evaluations to compare quality.",
        latency="Not measured. Connect OpenTelemetry traces to compare latency.",
    )
