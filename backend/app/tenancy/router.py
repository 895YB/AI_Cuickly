import re
import secrets
import uuid
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal

import structlog
from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError

from app.audit import service as audit
from app.auth.deps import DB, CurrentAuth
from app.auth.models import User
from app.control.models import TeamScope
from app.core.config import Settings, get_settings
from app.core.db import set_context
from app.core.ratelimit import enforce_rate_limit
from app.core.security import hash_token, new_token
from app.tenancy.deps import OrgContext, require
from app.tenancy.models import Invitation, Membership, Organization
from app.tenancy.permissions import (
    ROLE_DESCRIPTIONS,
    ROLE_PERMISSIONS,
    Permission,
    Role,
)

log = structlog.get_logger(__name__)
router = APIRouter(prefix="/api/v1", tags=["organizations"])
SettingsDep = Annotated[Settings, Depends(get_settings)]
RoleName = Literal["owner", "admin", "finance", "team_lead", "viewer"]


# ---------- schemas ----------


class OrgCreate(BaseModel):
    name: str = Field(min_length=2, max_length=120)


class OrgUpdate(BaseModel):
    name: str = Field(min_length=2, max_length=120)


class OrgDelete(BaseModel):
    confirm_name: str = Field(min_length=1, max_length=120)


class OrgOut(BaseModel):
    id: str
    name: str
    slug: str
    role: str
    is_demo: bool


class RoleOut(BaseModel):
    role: str
    description: str
    permissions: list[str]


class MemberOut(BaseModel):
    id: str
    user_id: str
    email: str
    name: str | None
    role: str
    created_at: datetime


class MemberUpdate(BaseModel):
    role: RoleName


class InvitationCreate(BaseModel):
    email: EmailStr
    role: RoleName = "viewer"


class InvitationOut(BaseModel):
    id: str
    email: str
    role: str
    status: str
    expires_at: datetime
    created_at: datetime


class InvitationCreated(InvitationOut):
    accept_url: str


class InvitationAccept(BaseModel):
    token: str = Field(min_length=20, max_length=100)


class InvitationLookup(BaseModel):
    org_name: str
    email: str
    role: str
    status: str


def _slugify(name: str) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:60] or "org"
    return f"{base}-{secrets.token_hex(3)}"


def _invitation_out(inv: Invitation) -> InvitationOut:
    return InvitationOut(
        id=str(inv.id),
        email=inv.email,
        role=inv.role,
        status=inv.status,
        expires_at=inv.expires_at,
        created_at=inv.created_at,
    )


# ---------- organizations ----------


@router.post("/orgs", response_model=OrgOut, status_code=status.HTTP_201_CREATED)
async def create_org(
    body: OrgCreate, auth: CurrentAuth, db: DB, request: Request, settings: SettingsDep
) -> OrgOut:
    if settings.auth_provider == "guest":
        # The public demo holds demo workspaces only, so no customer data can ever land there.
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, "The public demo cannot create organizations."
        )
    return await create_organization(db, auth.user.id, request, body.name.strip(), is_demo=False)


DEMO_ORG_NAME = "Demo workspace"


@router.post("/orgs/demo", response_model=OrgOut)
async def create_demo_org(
    auth: CurrentAuth, db: DB, request: Request, response: Response
) -> OrgOut:
    """Create (or return) the caller's demo organization. Its Overview shows invented,
    clearly labelled data so the product can be explored before connecting a provider."""
    existing = (
        await db.execute(
            select(Organization)
            .join(Membership, Membership.org_id == Organization.id)
            .where(
                Membership.user_id == auth.user.id,
                Membership.role == Role.OWNER,
                Organization.is_demo.is_(True),
            )
        )
    ).scalar_one_or_none()
    if existing is not None:
        return OrgOut(
            id=str(existing.id),
            name=existing.name,
            slug=existing.slug,
            role=Role.OWNER,
            is_demo=True,
        )
    response.status_code = status.HTTP_201_CREATED
    return await create_organization(db, auth.user.id, request, DEMO_ORG_NAME, is_demo=True)


async def create_organization(
    db: DB, user_id: uuid.UUID, request: Request, name: str, *, is_demo: bool
) -> OrgOut:
    """Create an organization owned by the user, and commit."""
    org_id = uuid.uuid4()
    # The new organization becomes the tenant context so RLS allows inserting its rows.
    await set_context(db, org_id=org_id)
    for _ in range(3):
        org = Organization(id=org_id, name=name, slug=_slugify(name), is_demo=is_demo)
        db.add(org)
        try:
            await db.flush()
            break
        except IntegrityError:
            await db.rollback()
    else:  # pragma: no cover - three random slug collisions in a row
        raise HTTPException(status.HTTP_409_CONFLICT, "Could not allocate a unique slug.")
    db.add(Membership(org_id=org_id, user_id=user_id, role=Role.OWNER))
    audit.record(
        db,
        org_id=org_id,
        actor_user_id=user_id,
        action="org.created",
        target_type="organization",
        target_id=org_id,
        after={"name": org.name, "is_demo": is_demo},
        request=request,
    )
    await db.commit()
    return OrgOut(
        id=str(org.id), name=org.name, slug=org.slug, role=Role.OWNER, is_demo=org.is_demo
    )


@router.get("/orgs/current", response_model=OrgOut)
async def get_current_org(
    ctx: Annotated[OrgContext, Depends(require(Permission.ORG_READ))], db: DB
) -> OrgOut:
    org = await db.get_one(Organization, ctx.org_id)
    return OrgOut(id=str(org.id), name=org.name, slug=org.slug, role=ctx.role, is_demo=org.is_demo)


@router.patch("/orgs/current", response_model=OrgOut)
async def update_current_org(
    body: OrgUpdate,
    ctx: Annotated[OrgContext, Depends(require(Permission.ORG_WRITE))],
    db: DB,
    request: Request,
) -> OrgOut:
    org = await db.get_one(Organization, ctx.org_id)
    before = {"name": org.name}
    org.name = body.name.strip()
    audit.record(
        db,
        org_id=ctx.org_id,
        actor_user_id=ctx.user.id,
        action="org.updated",
        target_type="organization",
        target_id=org.id,
        before=before,
        after={"name": org.name},
        request=request,
    )
    await db.commit()
    return OrgOut(id=str(org.id), name=org.name, slug=org.slug, role=ctx.role, is_demo=org.is_demo)


@router.delete("/orgs/current", status_code=status.HTTP_204_NO_CONTENT)
async def delete_current_org(
    body: OrgDelete,
    ctx: Annotated[OrgContext, Depends(require(Permission.ORG_WRITE))],
    db: DB,
) -> Response:
    """Deletes the organization and everything in it: members' access, integrations and
    their encrypted credentials (the organization's data key goes too), spend, directory,
    budgets, the registry and the audit log. Users' own accounts stay. Irreversible, so
    owners only, and the name must be typed back exactly."""
    if ctx.role != Role.OWNER:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only an owner can delete the organization.")
    org = await db.get_one(Organization, ctx.org_id)
    if body.confirm_name.strip() != org.name:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "Type the organization's name exactly as shown to confirm.",
        )
    # Every tenant table references organizations with ON DELETE CASCADE (directly, or
    # through its integration, subscription or app).
    await db.execute(delete(Organization).where(Organization.id == org.id))
    await db.commit()
    # The audit log is deleted with the organization, so the record of the deletion is
    # this log line: identifiers only.
    log.warning(
        "org.deleted", org_id=str(org.id), actor_user_id=str(ctx.user.id), is_demo=org.is_demo
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/roles", response_model=list[RoleOut])
async def list_roles() -> list[RoleOut]:
    return [
        RoleOut(
            role=role.value,
            description=ROLE_DESCRIPTIONS[role],
            permissions=sorted(p.value for p in ROLE_PERMISSIONS[role]),
        )
        for role in Role
    ]


# ---------- members ----------


async def _owner_count(db: DB) -> int:
    return (
        await db.execute(
            select(func.count()).select_from(Membership).where(Membership.role == Role.OWNER)
        )
    ).scalar_one()


@router.get("/members", response_model=list[MemberOut])
async def list_members(
    ctx: Annotated[OrgContext, Depends(require(Permission.MEMBERS_READ))], db: DB
) -> list[MemberOut]:
    rows = (
        await db.execute(
            select(Membership, User)
            .join(User, User.id == Membership.user_id)
            .where(Membership.org_id == ctx.org_id)
            .order_by(func.lower(User.email))
        )
    ).all()
    return [
        MemberOut(
            id=str(m.id),
            user_id=str(u.id),
            email=u.email,
            name=u.name,
            role=m.role,
            created_at=m.created_at,
        )
        for m, u in rows
    ]


async def _get_member(db: DB, ctx: OrgContext, member_id: uuid.UUID) -> Membership:
    member = (
        await db.execute(
            select(Membership).where(Membership.id == member_id, Membership.org_id == ctx.org_id)
        )
    ).scalar_one_or_none()
    if member is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Member not found.")
    return member


@router.patch("/members/{member_id}", response_model=MemberOut)
async def update_member(
    member_id: uuid.UUID,
    body: MemberUpdate,
    ctx: Annotated[OrgContext, Depends(require(Permission.MEMBERS_WRITE))],
    db: DB,
    request: Request,
) -> MemberOut:
    member = await _get_member(db, ctx, member_id)
    touches_owner = Role.OWNER in (member.role, body.role)
    if touches_owner and ctx.role != Role.OWNER:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, "Only owners can grant or remove the owner role."
        )
    if member.role == Role.OWNER and body.role != "owner" and await _owner_count(db) <= 1:
        raise HTTPException(status.HTTP_409_CONFLICT, "An organization needs at least one owner.")
    before = {"role": member.role}
    if body.role != "team_lead":  # team scopes only mean something for team leads
        await db.execute(
            delete(TeamScope).where(
                TeamScope.org_id == member.org_id, TeamScope.user_id == member.user_id
            )
        )
    member.role = body.role
    audit.record(
        db,
        org_id=ctx.org_id,
        actor_user_id=ctx.user.id,
        action="member.role_changed",
        target_type="membership",
        target_id=member.id,
        before=before,
        after={"role": body.role},
        request=request,
    )
    await db.commit()
    user = await db.get_one(User, member.user_id)
    return MemberOut(
        id=str(member.id),
        user_id=str(user.id),
        email=user.email,
        name=user.name,
        role=member.role,
        created_at=member.created_at,
    )


@router.delete("/members/{member_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_member(
    member_id: uuid.UUID,
    ctx: Annotated[OrgContext, Depends(require(Permission.ORG_READ))],
    db: DB,
    request: Request,
) -> Response:
    member = await _get_member(db, ctx, member_id)
    leaving_self = member.user_id == ctx.user.id
    if not leaving_self and Permission.MEMBERS_WRITE not in ctx.permissions:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, "Your role does not allow this (members:write)."
        )
    if member.role == Role.OWNER and not leaving_self and ctx.role != Role.OWNER:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only owners can remove an owner.")
    if member.role == Role.OWNER and await _owner_count(db) <= 1:
        raise HTTPException(status.HTTP_409_CONFLICT, "An organization needs at least one owner.")
    audit.record(
        db,
        org_id=ctx.org_id,
        actor_user_id=ctx.user.id,
        action="member.left" if leaving_self else "member.removed",
        target_type="membership",
        target_id=member.id,
        before={"user_id": member.user_id, "role": member.role},
        request=request,
    )
    await db.delete(member)
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ---------- invitations ----------


@router.get("/invitations", response_model=list[InvitationOut])
async def list_invitations(
    ctx: Annotated[OrgContext, Depends(require(Permission.MEMBERS_READ))], db: DB
) -> list[InvitationOut]:
    rows = (
        await db.execute(
            select(Invitation)
            .where(Invitation.org_id == ctx.org_id)
            .order_by(Invitation.created_at.desc())
            .limit(200)
        )
    ).scalars()
    return [_invitation_out(inv) for inv in rows]


@router.post("/invitations", response_model=InvitationCreated, status_code=status.HTTP_201_CREATED)
async def create_invitation(
    body: InvitationCreate,
    ctx: Annotated[OrgContext, Depends(require(Permission.MEMBERS_WRITE))],
    db: DB,
    request: Request,
    settings: SettingsDep,
) -> InvitationCreated:
    email = str(body.email)
    if body.role == "owner" and ctx.role != Role.OWNER:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only owners can invite owners.")
    already_member = (
        await db.execute(
            select(Membership.id)
            .join(User, User.id == Membership.user_id)
            .where(Membership.org_id == ctx.org_id, func.lower(User.email) == email.lower())
        )
    ).first()
    if already_member:
        raise HTTPException(status.HTTP_409_CONFLICT, "That person is already a member.")
    now = datetime.now(UTC)
    pending = (
        await db.execute(
            select(Invitation.id).where(
                Invitation.org_id == ctx.org_id,
                func.lower(Invitation.email) == email.lower(),
                Invitation.accepted_at.is_(None),
                Invitation.revoked_at.is_(None),
                Invitation.expires_at > now,
            )
        )
    ).first()
    if pending:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "A pending invitation already exists for that email."
        )

    token = new_token()
    inv = Invitation(
        org_id=ctx.org_id,
        email=email,
        role=body.role,
        token_hash=hash_token(token),
        invited_by_user_id=ctx.user.id,
        expires_at=now + timedelta(days=settings.invitation_ttl_days),
    )
    db.add(inv)
    await db.flush()
    audit.record(
        db,
        org_id=ctx.org_id,
        actor_user_id=ctx.user.id,
        action="invitation.created",
        target_type="invitation",
        target_id=inv.id,
        after={"email": email, "role": body.role},
        request=request,
    )
    await db.commit()
    await db.refresh(inv)
    # Email delivery arrives with the email provider (later phase); the admin shares this link.
    return InvitationCreated(
        **_invitation_out(inv).model_dump(),
        accept_url=f"{settings.frontend_url.rstrip('/')}/invite/{token}",
    )


@router.delete("/invitations/{invitation_id}", status_code=status.HTTP_204_NO_CONTENT)
async def revoke_invitation(
    invitation_id: uuid.UUID,
    ctx: Annotated[OrgContext, Depends(require(Permission.MEMBERS_WRITE))],
    db: DB,
    request: Request,
) -> Response:
    inv = (
        await db.execute(
            select(Invitation).where(
                Invitation.id == invitation_id, Invitation.org_id == ctx.org_id
            )
        )
    ).scalar_one_or_none()
    if inv is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Invitation not found.")
    if inv.status != "pending":
        raise HTTPException(status.HTTP_409_CONFLICT, f"Invitation is already {inv.status}.")
    inv.revoked_at = datetime.now(UTC)
    audit.record(
        db,
        org_id=ctx.org_id,
        actor_user_id=ctx.user.id,
        action="invitation.revoked",
        target_type="invitation",
        target_id=inv.id,
        before={"email": inv.email},
        request=request,
    )
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


async def _find_invitation_by_token(db: DB, token: str) -> tuple[Invitation, Organization]:
    token_hash = hash_token(token)
    await set_context(db, invite_token_hash=token_hash)
    inv = (
        await db.execute(select(Invitation).where(Invitation.token_hash == token_hash))
    ).scalar_one_or_none()
    if inv is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Invitation not found.")
    # Reading the organization's name requires its context.
    await set_context(db, org_id=inv.org_id)
    org = await db.get_one(Organization, inv.org_id)
    return inv, org


@router.post("/invitations/lookup", response_model=InvitationLookup)
async def lookup_invitation(
    body: InvitationAccept, auth: CurrentAuth, db: DB, request: Request
) -> InvitationLookup:
    await enforce_rate_limit(request, "invite", limit=30, window_s=60)
    inv, org = await _find_invitation_by_token(db, body.token)
    return InvitationLookup(org_name=org.name, email=inv.email, role=inv.role, status=inv.status)


@router.post("/invitations/accept", response_model=OrgOut)
async def accept_invitation(
    body: InvitationAccept, auth: CurrentAuth, db: DB, request: Request
) -> OrgOut:
    await enforce_rate_limit(request, "invite", limit=30, window_s=60)
    inv, org = await _find_invitation_by_token(db, body.token)
    if inv.status != "pending":
        raise HTTPException(status.HTTP_409_CONFLICT, f"This invitation is {inv.status}.")
    if inv.email.lower() != auth.user.email.lower():
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "This invitation was sent to a different email address. Sign in with that address.",
        )
    existing = (
        await db.execute(
            select(Membership).where(
                Membership.org_id == inv.org_id, Membership.user_id == auth.user.id
            )
        )
    ).scalar_one_or_none()
    role = existing.role if existing else inv.role
    if existing is None:
        db.add(Membership(org_id=inv.org_id, user_id=auth.user.id, role=inv.role))
    inv.accepted_at = datetime.now(UTC)
    inv.accepted_by_user_id = auth.user.id
    audit.record(
        db,
        org_id=inv.org_id,
        actor_user_id=auth.user.id,
        action="invitation.accepted",
        target_type="invitation",
        target_id=inv.id,
        after={"role": inv.role},
        request=request,
    )
    await db.commit()
    return OrgOut(id=str(org.id), name=org.name, slug=org.slug, role=role, is_demo=org.is_demo)
