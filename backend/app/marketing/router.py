from typing import Literal

from fastapi import APIRouter, Request, status
from pydantic import BaseModel, EmailStr, Field

from app.auth.deps import DB
from app.core.ratelimit import client_ip, enforce_rate_limit
from app.marketing.models import DemoRequest

router = APIRouter(prefix="/api/v1", tags=["marketing"])

SpendBand = Literal["under_10k", "10k_50k", "50k_250k", "250k_plus", "not_sure"]


class DemoRequestIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    email: EmailStr
    company: str = Field(min_length=1, max_length=160)
    role: str = Field(min_length=1, max_length=120)
    monthly_ai_spend: SpendBand
    # Honeypot: hidden from people, filled by naive bots. Accepted but not stored.
    website: str = Field(default="", max_length=200)


@router.post("/demo-requests", status_code=status.HTTP_202_ACCEPTED)
async def create_demo_request(body: DemoRequestIn, request: Request, db: DB) -> dict[str, str]:
    await enforce_rate_limit(request, "demo-request", limit=5, window_s=3600)
    if body.website:
        return {"status": "received"}
    db.add(
        DemoRequest(
            name=body.name.strip(),
            email=str(body.email).lower(),
            company=body.company.strip(),
            role=body.role.strip(),
            monthly_ai_spend=body.monthly_ai_spend,
            ip=client_ip(request),
        )
    )
    await db.commit()
    return {"status": "received"}
