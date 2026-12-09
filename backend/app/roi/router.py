"""ROI API. Measured unit costs and the estimated value are separate endpoints with separate
evidence labels, so the two can never be mixed in one figure."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.audit import service as audit
from app.auth.deps import DB
from app.auth.models import User
from app.insights.overview import utc_now
from app.insights.router import End, Start, checked_range
from app.roi.models import RoiAssumptions
from app.roi.service import (
    EXAMPLE,
    FORMULA,
    UNIT_METHOD,
    Assumptions,
    SeatTool,
    TokenRate,
    demo_seat_tools,
    estimate_tool,
    seat_tools,
    token_rates,
)
from app.spend.ledger import get_ledger
from app.spend.service import usd
from app.tenancy.deps import OrgContext, require
from app.tenancy.models import Organization
from app.tenancy.permissions import Permission

router = APIRouter(prefix="/api/v1/roi", tags=["roi"])
Reader = Annotated[OrgContext, Depends(require(Permission.ORG_READ))]
Writer = Annotated[OrgContext, Depends(require(Permission.SPEND_WRITE))]
TokenDimension = Literal["provider", "model", "project", "team", "department", "token_type"]


def _money(value: Decimal | None) -> str | None:
    return usd(value) if value is not None else None


# ---------------------------------------------------------------- measured


class TokenRateOut(BaseModel):
    key: str | None
    label: str
    token_cost: str
    tokens: int
    per_million: str | None


class SeatToolOut(BaseModel):
    name: str
    subscriptions: list[str]
    seats: int
    active_users: int
    active_user_days: int
    cost: str | None
    per_seat: str | None
    per_active_user: str | None


class UnitMetricsOut(BaseModel):
    evidence: str  # measured | demo; never estimated
    currency: str = "USD"
    start: date
    end: date
    group_by: str
    all_usage: TokenRateOut
    tokens: list[TokenRateOut]
    tools: list[SeatToolOut]
    method: str


def _tool_out(t: SeatTool) -> SeatToolOut:
    return SeatToolOut(
        name=t.name,
        subscriptions=t.subscriptions,
        seats=t.seats,
        active_users=t.active_users,
        active_user_days=t.active_user_days,
        cost=_money(t.cost),
        per_seat=_money(t.per_seat),
        per_active_user=_money(t.per_active_user),
    )


async def _tools(db: DB, org: Organization, start: date, end: date, today: date) -> list[SeatTool]:
    if org.is_demo:
        return demo_seat_tools(str(org.id), start, end, today)
    return await seat_tools(db, org.id, start, end, today)


@router.get("/unit-metrics", response_model=UnitMetricsOut)
async def unit_metrics(
    ctx: Reader, db: DB, start: Start, end: End, group_by: TokenDimension = "model"
) -> UnitMetricsOut:
    today = utc_now().date()
    start, end = checked_range(start, end, today)
    org = await db.get_one(Organization, ctx.org_id)
    ledger = (await get_ledger(db, org.id, org.is_demo, start, end, today)).scoped(ctx.teams)
    total, rows = token_rates(ledger, group_by, start, end)

    def out(r: TokenRate) -> TokenRateOut:
        return TokenRateOut(
            key=r.key,
            label=r.label,
            token_cost=usd(r.token_cost),
            tokens=r.tokens,
            per_million=_money(r.per_million),
        )

    return UnitMetricsOut(
        evidence=ledger.evidence,
        start=start,
        end=end,
        group_by=group_by,
        all_usage=out(total),
        tokens=[out(r) for r in rows],
        tools=[]
        if ctx.scoped  # seat tools are organization-wide
        else [_tool_out(t) for t in await _tools(db, org, start, end, today)],
        method=UNIT_METHOD,
    )


# ---------------------------------------------------------------- assumptions


class AssumptionsOut(BaseModel):
    version: int | None  # None: the demo's example inputs
    example: bool
    minutes_saved_per_active_day: str
    loaded_hourly_cost_usd: str
    note: str | None
    created_at: datetime | None
    created_by: str | None  # email


class AssumptionsHistory(BaseModel):
    current: AssumptionsOut | None
    history: list[AssumptionsOut]


class AssumptionsIn(BaseModel):
    minutes_saved_per_active_day: Decimal = Field(ge=0, le=480, max_digits=4, decimal_places=1)
    loaded_hourly_cost_usd: Decimal = Field(gt=0, le=10_000, max_digits=7, decimal_places=2)
    note: str | None = Field(default=None, max_length=500)


EXAMPLE_OUT = AssumptionsOut(
    version=None,
    example=True,
    minutes_saved_per_active_day=f"{EXAMPLE['minutes']:.1f}",
    loaded_hourly_cost_usd=usd(EXAMPLE["rate"]),
    note="Example inputs for the demo workspace, not a benchmark. Enter your own to replace them.",
    created_at=None,
    created_by=None,
)


async def _history(db: DB, org_id: uuid.UUID) -> list[AssumptionsOut]:
    rows = await db.execute(
        select(RoiAssumptions, User.email)
        .outerjoin(User, User.id == RoiAssumptions.created_by)
        .where(RoiAssumptions.org_id == org_id)
        .order_by(RoiAssumptions.version.desc())
        .limit(20)
    )
    return [
        AssumptionsOut(
            version=a.version,
            example=False,
            minutes_saved_per_active_day=f"{a.minutes_saved_per_active_day:.1f}",
            loaded_hourly_cost_usd=usd(a.loaded_hourly_cost_usd),
            note=a.note,
            created_at=a.created_at,
            created_by=email,
        )
        for a, email in rows
    ]


async def _current(db: DB, org: Organization) -> tuple[Assumptions | None, AssumptionsOut | None]:
    history = await _history(db, org.id)
    if history:
        h = history[0]
        return (
            Assumptions(
                Decimal(h.minutes_saved_per_active_day),
                Decimal(h.loaded_hourly_cost_usd),
                h.version,
            ),
            h,
        )
    if org.is_demo:
        return Assumptions(EXAMPLE["minutes"], EXAMPLE["rate"], None, example=True), EXAMPLE_OUT
    return None, None


@router.get("/assumptions", response_model=AssumptionsHistory)
async def get_assumptions(ctx: Reader, db: DB) -> AssumptionsHistory:
    org = await db.get_one(Organization, ctx.org_id)
    _, current = await _current(db, org)
    return AssumptionsHistory(current=current, history=await _history(db, org.id))


@router.put("/assumptions", response_model=AssumptionsOut)
async def put_assumptions(
    body: AssumptionsIn, ctx: Writer, db: DB, request: Request
) -> AssumptionsOut:
    """Saves a new version. Earlier versions stay, so past estimates can be reproduced."""
    latest = (
        await db.execute(
            select(func.coalesce(func.max(RoiAssumptions.version), 0)).where(
                RoiAssumptions.org_id == ctx.org_id
            )
        )
    ).scalar_one()
    row = RoiAssumptions(
        org_id=ctx.org_id,
        version=int(latest) + 1,
        minutes_saved_per_active_day=body.minutes_saved_per_active_day,
        loaded_hourly_cost_usd=body.loaded_hourly_cost_usd,
        note=(body.note or "").strip() or None,
        created_by=ctx.user.id,
    )
    db.add(row)
    audit.record(
        db,
        org_id=ctx.org_id,
        actor_user_id=ctx.user.id,
        action="roi.assumptions_changed",
        target_type="roi_assumptions",
        target_id=str(row.version),
        after={
            "version": row.version,
            "minutes_saved_per_active_day": f"{body.minutes_saved_per_active_day:.1f}",
            "loaded_hourly_cost_usd": usd(body.loaded_hourly_cost_usd),
            "note": row.note,
        },
        request=request,
    )
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Someone saved the assumptions at the same time. Try again."
        ) from exc
    return (await _history(db, ctx.org_id))[0]


# ---------------------------------------------------------------- estimated


class InputOut(BaseModel):
    name: str
    value: str
    source: Literal["measured", "assumed", "entered"]  # entered: prices the customer entered


class ToolEstimateOut(BaseModel):
    name: str
    inputs: list[InputOut]
    hours_saved: str
    value: str
    cost: str | None
    net: str | None
    break_even_minutes: str | None


class EstimateOut(BaseModel):
    evidence: Literal["estimated"] = "estimated"
    data: str  # measured | demo: where the measured inputs come from
    currency: str = "USD"
    start: date
    end: date
    assumptions: AssumptionsOut | None
    formula: str = FORMULA
    tools: list[ToolEstimateOut]
    total_value: str | None
    total_cost: str | None
    scope: str


SCOPE = (
    "Covers seat-based tools with daily usage reports (GitHub Copilot today). API usage has "
    "no per-person activity, so it is not part of the estimate."
)


@router.get("/estimate", response_model=EstimateOut)
async def estimate(ctx: Reader, db: DB, start: Start, end: End) -> EstimateOut:
    today = utc_now().date()
    start, end = checked_range(start, end, today)
    org = await db.get_one(Organization, ctx.org_id)
    a, a_out = await _current(db, org)
    tools = [] if ctx.scoped else await _tools(db, org, start, end, today)
    data = "demo" if org.is_demo else "measured"
    if a is None:
        return EstimateOut(
            data=data,
            start=start,
            end=end,
            assumptions=None,
            tools=[],
            total_value=None,
            total_cost=None,
            scope=SCOPE,
        )
    estimates = [estimate_tool(t, a) for t in tools]
    out = []
    for e in estimates:
        t = e.tool
        inputs = [
            InputOut(name="Active user-days", value=str(t.active_user_days), source="measured"),
            InputOut(
                name="Minutes saved per active day", value=f"{a.minutes:.1f}", source="assumed"
            ),
            InputOut(name="Loaded hourly cost", value=usd(a.rate), source="assumed"),
        ]
        if t.cost is not None:
            inputs.append(InputOut(name="Tool cost", value=usd(t.cost), source="entered"))
        out.append(
            ToolEstimateOut(
                name=t.name,
                inputs=inputs,
                hours_saved=f"{e.hours_saved:.1f}",
                value=usd(e.value),
                cost=_money(t.cost),
                net=_money(e.net),
                break_even_minutes=f"{e.break_even_minutes:.1f}"
                if e.break_even_minutes is not None
                else None,
            )
        )
    costs = [e.tool.cost for e in estimates if e.tool.cost is not None]
    return EstimateOut(
        data=data,
        start=start,
        end=end,
        assumptions=a_out,
        tools=out,
        total_value=usd(sum((e.value for e in estimates), Decimal(0))) if estimates else None,
        total_cost=usd(sum(costs, Decimal(0))) if costs else None,
        scope=SCOPE,
    )
