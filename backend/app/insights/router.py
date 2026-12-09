from datetime import date, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.deps import DB
from app.insights.demo_assets import demo_graph, demo_inventory
from app.insights.inventory import GraphOut, InventoryOut, asset_graph, inventory
from app.insights.measured import measured_overview
from app.insights.overview import OverviewOut, demo_overview, utc_now
from app.spend.overview_align import align
from app.tenancy.deps import OrgContext, require
from app.tenancy.models import Organization
from app.tenancy.permissions import Permission

router = APIRouter(prefix="/api/v1", tags=["insights"])
MAX_RANGE_DAYS = 366
Reader = Annotated[OrgContext, Depends(require(Permission.ORG_READ))]
Start = Annotated[date, Query(description="First day, inclusive (UTC)")]
End = Annotated[date, Query(description="Last day, inclusive (UTC)")]


def checked_range(start: date, end: date, today: date) -> tuple[date, date]:
    if end < start:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "end must be on or after start.")
    if (end - start).days + 1 > MAX_RANGE_DAYS:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "The range can be at most 366 days.")
    if start > today:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "The range starts in the future.")
    return start, min(end, today)


@router.get("/overview", response_model=OverviewOut)
async def overview(ctx: Reader, db: DB, start: Start, end: End) -> OverviewOut:
    now = utc_now()
    today = now.date()
    start, end = checked_range(start, end, today)
    org = await db.get_one(Organization, ctx.org_id)
    if not org.is_demo:
        out = await measured_overview(db, ctx.org_id, start, end, today, now)
    else:
        if start < today - timedelta(days=730):
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Demo data covers the last two years.")
        out = demo_overview(str(org.id), start, end, today, now)
    return await align(db, org, out, today, ctx.teams)


@router.get("/inventory", response_model=InventoryOut)
async def get_inventory(ctx: Reader, db: DB, start: Start, end: End) -> InventoryOut:
    today = utc_now().date()
    start, end = checked_range(start, end, today)
    _whole_org_only(ctx)
    if await _demo(db, ctx, start, today):
        return demo_inventory(str(ctx.org_id), start, end, today)
    return await inventory(db, ctx.org_id, start, end)


@router.get("/asset-graph", response_model=GraphOut)
async def get_asset_graph(ctx: Reader, db: DB, start: Start, end: End) -> GraphOut:
    today = utc_now().date()
    start, end = checked_range(start, end, today)
    _whole_org_only(ctx)
    if await _demo(db, ctx, start, today):
        return demo_graph(str(ctx.org_id), start, end, today)
    return await asset_graph(db, ctx.org_id, start, end)


async def _demo(db: AsyncSession, ctx: OrgContext, start: date, today: date) -> bool:
    """Demo workspaces get invented data (labelled DEMO), covering the last two years."""
    org = await db.get_one(Organization, ctx.org_id)
    if org.is_demo and start < today - timedelta(days=730):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Demo data covers the last two years.")
    return org.is_demo


def _whole_org_only(ctx: OrgContext) -> None:
    """The inventory and asset graph show every key and project with its spend. A team lead
    sees spend only for their own teams, so these organization-wide views are closed to them."""
    if ctx.scoped:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "This view covers the whole organization. Team leads see their teams' spend in "
            "Cost, ROI and the Overview.",
        )
