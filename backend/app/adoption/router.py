"""Adoption API: seats, active users, features and models, and identity links."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel
from sqlalchemy import select

from app.adoption.demo import demo_adoption
from app.adoption.models import IdentityLink, Seat
from app.adoption.service import AdoptionOut, measured_adoption
from app.audit import service as audit
from app.auth.deps import DB
from app.directory.models import Person
from app.insights.overview import utc_now
from app.insights.router import End, Start, checked_range
from app.tenancy.deps import OrgContext, require
from app.tenancy.models import Organization
from app.tenancy.permissions import Permission

router = APIRouter(prefix="/api/v1", tags=["adoption"])
Reader = Annotated[OrgContext, Depends(require(Permission.ORG_READ))]
Linker = Annotated[OrgContext, Depends(require(Permission.DIRECTORY_WRITE))]


@router.get("/adoption", response_model=AdoptionOut)
async def get_adoption(ctx: Reader, db: DB, start: Start, end: End) -> AdoptionOut:
    now = utc_now()
    today = now.date()
    start, end = checked_range(start, end, today)
    org = await db.get_one(Organization, ctx.org_id)
    if org.is_demo:
        return demo_adoption(str(org.id), start, end, today)
    # Who holds a seat and who is idle is personal data: only for roles that see members.
    show_people = Permission.MEMBERS_READ in ctx.permissions
    out = await measured_adoption(db, ctx.org_id, start, end, today, now, show_people=show_people)
    if ctx.scoped:  # API model spend is organization-wide; team leads see their teams in Cost
        out.api_models = []
    return out


class LinkCreate(BaseModel):
    external_user_id: str
    person_id: uuid.UUID


class LinkOut(BaseModel):
    id: uuid.UUID
    external_user_id: str
    login: str
    person_id: uuid.UUID


@router.post("/identity-links", response_model=LinkOut, status_code=status.HTTP_201_CREATED)
async def create_link(body: LinkCreate, ctx: Linker, db: DB, request: Request) -> LinkOut:
    seat = (
        await db.execute(
            select(Seat)
            .where(Seat.org_id == ctx.org_id, Seat.external_user_id == body.external_user_id)
            .limit(1)
        )
    ).scalar_one_or_none()
    if seat is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No seat for that GitHub user.")
    person = await db.get(Person, body.person_id)
    if person is None or person.org_id != ctx.org_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Person not found.")
    link = (
        await db.execute(
            select(IdentityLink).where(
                IdentityLink.org_id == ctx.org_id,
                IdentityLink.provider == "github",
                IdentityLink.external_user_id == body.external_user_id,
            )
        )
    ).scalar_one_or_none()
    before = {"person_id": str(link.person_id)} if link else None
    if link is None:
        link = IdentityLink(
            org_id=ctx.org_id,
            provider="github",
            external_user_id=body.external_user_id,
            user_login=seat.user_login,
            person_id=person.id,
            created_by=ctx.user.id,
        )
        db.add(link)
    link.person_id = person.id
    link.user_login = seat.user_login
    audit.record(
        db,
        org_id=ctx.org_id,
        actor_user_id=ctx.user.id,
        action="identity_link.saved",
        target_type="identity_link",
        target_id=link.id,
        before=before,
        after={"login": seat.user_login, "person_id": str(person.id)},
        request=request,
    )
    await db.commit()
    return LinkOut(
        id=link.id,
        external_user_id=link.external_user_id,
        login=link.user_login,
        person_id=link.person_id,
    )


@router.delete("/identity-links/{link_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_link(link_id: uuid.UUID, ctx: Linker, db: DB, request: Request) -> Response:
    link = await db.get(IdentityLink, link_id)
    if link is None or link.org_id != ctx.org_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Link not found.")
    audit.record(
        db,
        org_id=ctx.org_id,
        actor_user_id=ctx.user.id,
        action="identity_link.deleted",
        target_type="identity_link",
        target_id=link.id,
        before={"login": link.user_login, "person_id": str(link.person_id)},
        request=request,
    )
    await db.delete(link)
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
