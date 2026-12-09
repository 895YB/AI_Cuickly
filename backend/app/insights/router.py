from datetime import date, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.auth.deps import DB
from app.insights.overview import OverviewOut, demo_overview, empty_overview, utc_now
from app.tenancy.deps import OrgContext, require
from app.tenancy.models import Organization
from app.tenancy.permissions import Permission

router = APIRouter(prefix="/api/v1", tags=["insights"])
MAX_RANGE_DAYS = 366


@router.get("/overview", response_model=OverviewOut)
async def overview(
    ctx: Annotated[OrgContext, Depends(require(Permission.ORG_READ))],
    db: DB,
    start: Annotated[date, Query(description="First day, inclusive (UTC)")],
    end: Annotated[date, Query(description="Last day, inclusive (UTC)")],
) -> OverviewOut:
    now = utc_now()
    today = now.date()
    if end < start:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "end must be on or after start.")
    if (end - start).days + 1 > MAX_RANGE_DAYS:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "The range can be at most 366 days.")
    if start > today:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "The range starts in the future.")
    end = min(end, today)
    org = await db.get_one(Organization, ctx.org_id)
    if not org.is_demo:
        return empty_overview(start, end)
    if start < today - timedelta(days=730):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Demo data covers the last two years.")
    return demo_overview(str(org.id), start, end, today, now)
