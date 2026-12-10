import secrets
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import delete, func, select

from app.auth.deps import DB, CurrentAuth
from app.auth.models import User
from app.auth.sessions import (
    clear_session_cookie,
    create_session,
    revoke_session,
    set_session_cookie,
)
from app.auth.workos import Screen, WorkOSClient, WorkOSError, WorkOSUser
from app.core.config import Settings, get_settings
from app.core.db import set_context
from app.core.logging import get_logger
from app.core.ratelimit import enforce_rate_limit, enforce_total_limit
from app.core.security import sign, unsign
from app.tenancy.models import Membership, Organization
from app.tenancy.permissions import Role
from app.tenancy.router import DEMO_ORG_NAME, create_organization

router = APIRouter(prefix="/api/v1", tags=["auth"])
log = get_logger("auth")

SettingsDep = Annotated[Settings, Depends(get_settings)]
STATE_COOKIE = "cairn_oauth_state"
STATE_MAX_AGE_S = 600


def get_workos_client(settings: SettingsDep) -> WorkOSClient:
    if settings.auth_provider != "workos" or not (
        settings.workos_client_id and settings.workos_api_key
    ):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "WorkOS sign-in is not configured.")
    return WorkOSClient(settings.workos_client_id, settings.workos_api_key.get_secret_value())


def safe_return_path(value: str | None) -> str:
    """Only same-site relative paths; blocks open redirects like //evil.com or /\\evil.com."""
    if not value or not value.startswith("/") or value.startswith("//") or "\\" in value:
        return "/app"
    return value


class AuthConfig(BaseModel):
    provider: Literal["workos", "dev", "guest"]
    # Public demo only: how long a guest workspace lasts.
    guest_ttl_hours: int | None = None


class GuestOut(BaseModel):
    org_id: str
    expires_in_hours: int


class DevLoginRequest(BaseModel):
    email: EmailStr
    name: str | None = Field(default=None, max_length=200)


class MembershipOut(BaseModel):
    org_id: str
    org_name: str
    org_slug: str
    role: str
    is_demo: bool


class MeOut(BaseModel):
    id: str
    email: str
    name: str | None
    memberships: list[MembershipOut]


async def _find_or_create_user(
    db: DB, *, email: str, name: str | None, workos_id: str | None
) -> User:
    user: User | None = None
    if workos_id:
        user = (
            await db.execute(select(User).where(User.workos_user_id == workos_id))
        ).scalar_one_or_none()
    if user is None:
        user = (
            await db.execute(select(User).where(func.lower(User.email) == email.lower()))
        ).scalar_one_or_none()
        if user is not None and workos_id:
            user.workos_user_id = workos_id
    if user is None:
        user = User(email=email, name=name, workos_user_id=workos_id)
        db.add(user)
        await db.flush()
    elif name and not user.name:
        user.name = name
    return user


@router.get("/auth/config", response_model=AuthConfig)
async def auth_config(settings: SettingsDep) -> AuthConfig:
    guest = settings.auth_provider == "guest"
    return AuthConfig(
        provider=settings.auth_provider,
        guest_ttl_hours=settings.demo_guest_ttl_hours if guest else None,
    )


@router.post("/auth/guest", response_model=GuestOut, status_code=status.HTTP_201_CREATED)
async def guest_login(
    request: Request, response: Response, db: DB, settings: SettingsDep
) -> GuestOut:
    """Public demo: a temporary account that owns one demo workspace of labelled sample data.
    No email, no password. The account, its session and its workspace are deleted after
    DEMO_GUEST_TTL_HOURS (cairn.purge_guests). Guests cannot create real organizations or
    connect providers, and see no one else's workspace."""
    if settings.auth_provider != "guest":
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found.")
    await enforce_rate_limit(request, "guest", settings.demo_guest_limit_per_ip_per_hour, 3600)
    await enforce_total_limit("guest", settings.demo_guest_limit_per_hour, 3600)
    user = User(
        email=f"guest-{secrets.token_hex(8)}@guest.invalid", name="Demo guest", is_guest=True
    )
    db.add(user)
    await db.flush()
    org = await create_organization(db, user.id, request, DEMO_ORG_NAME, is_demo=True)
    ttl = settings.demo_guest_ttl_hours
    token = await create_session(db, user, request, settings, ttl_hours=ttl)
    await db.commit()
    set_session_cookie(response, token, settings, ttl_hours=ttl)
    log.info("guest.created", user_id=str(user.id), org_id=org.id)
    return GuestOut(org_id=org.id, expires_in_hours=ttl)


@router.get("/auth/login")
async def login(
    request: Request,
    settings: SettingsDep,
    client: Annotated[WorkOSClient, Depends(get_workos_client)],
    return_to: Annotated[str | None, Query(max_length=500)] = None,
    screen: Screen = "sign-in",
) -> RedirectResponse:
    state = secrets.token_urlsafe(24)
    url = client.authorization_url(
        redirect_uri=settings.workos_redirect_uri, state=state, screen=screen
    )
    response = RedirectResponse(url, status_code=status.HTTP_302_FOUND)
    signed = sign(
        f"{state}|{safe_return_path(return_to)}", settings.session_secret.get_secret_value()
    )
    response.set_cookie(
        STATE_COOKIE,
        signed,
        max_age=STATE_MAX_AGE_S,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/api/v1/auth",
    )
    return response


@router.get("/auth/callback")
async def callback(
    request: Request,
    db: DB,
    settings: SettingsDep,
    client: Annotated[WorkOSClient, Depends(get_workos_client)],
    code: Annotated[str, Query(max_length=500)],
    state: Annotated[str, Query(max_length=200)],
) -> RedirectResponse:
    await enforce_rate_limit(request, "auth-callback", limit=30, window_s=60)
    stored = request.cookies.get(STATE_COOKIE)
    value = (
        unsign(stored, settings.session_secret.get_secret_value(), max_age_s=STATE_MAX_AGE_S)
        if stored
        else None
    )
    expected_state, _, return_to = (value or "").partition("|")
    if not value or not secrets.compare_digest(expected_state, state):
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, "Sign-in expired or was tampered with. Try again."
        )

    try:
        profile: WorkOSUser = await client.authenticate_with_code(code)
    except WorkOSError as exc:
        log.warning("workos_code_exchange_failed", reason=str(exc))
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Sign-in failed. Try again.") from exc
    if not profile.email_verified:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, "Verify your email address, then sign in again."
        )

    user = await _find_or_create_user(
        db, email=profile.email, name=profile.full_name, workos_id=profile.id
    )
    token = await create_session(db, user, request, settings)
    await db.commit()

    response = RedirectResponse(
        settings.frontend_url.rstrip("/") + safe_return_path(return_to),
        status_code=status.HTTP_302_FOUND,
    )
    response.delete_cookie(STATE_COOKIE, path="/api/v1/auth")
    set_session_cookie(response, token, settings)
    return response


@router.post("/auth/dev-login", status_code=status.HTTP_204_NO_CONTENT)
async def dev_login(
    body: DevLoginRequest, request: Request, response: Response, db: DB, settings: SettingsDep
) -> None:
    # Settings validation already refuses AUTH_PROVIDER=dev outside local/test; checked again here.
    if settings.auth_provider != "dev" or settings.app_env not in ("local", "test"):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found.")
    await enforce_rate_limit(request, "dev-login", limit=60, window_s=60)
    user = await _find_or_create_user(db, email=str(body.email), name=body.name, workos_id=None)
    token = await create_session(db, user, request, settings)
    await db.commit()
    set_session_cookie(response, token, settings)


@router.post("/auth/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(request: Request, response: Response, db: DB, settings: SettingsDep) -> None:
    token = request.cookies.get(settings.session_cookie_name)
    if token:
        await revoke_session(db, token)
        await db.commit()
    clear_session_cookie(response, settings)


@router.get("/me", response_model=MeOut)
async def me(auth: CurrentAuth, db: DB) -> MeOut:
    # RLS lets a user read their own memberships and those organizations, nothing else.
    rows = (
        await db.execute(
            select(Membership, Organization)
            .join(Organization, Organization.id == Membership.org_id)
            .where(Membership.user_id == auth.user.id)
            .order_by(Organization.name)
        )
    ).all()
    await db.commit()  # persists the last_seen_at refresh, if any
    return MeOut(
        id=str(auth.user.id),
        email=auth.user.email,
        name=auth.user.name,
        memberships=[
            MembershipOut(
                org_id=str(o.id), org_name=o.name, org_slug=o.slug, role=m.role, is_demo=o.is_demo
            )
            for m, o in rows
        ],
    )


@router.delete("/me", status_code=status.HTTP_204_NO_CONTENT)
async def delete_me(auth: CurrentAuth, db: DB, response: Response, settings: SettingsDep) -> None:
    """Deletes the signed-in user's Cairn account: their profile, sessions, memberships and
    team scopes. Audit entries they made stay, with the actor removed. Refused while they are
    the only owner of an organization, so no organization is left without an owner: they
    make someone else an owner, or delete the organization, first."""
    owned = (
        await db.execute(
            select(Organization.id, Organization.name)
            .join(Membership, Membership.org_id == Organization.id)
            .where(Membership.user_id == auth.user.id, Membership.role == Role.OWNER)
            .order_by(Organization.name)
        )
    ).all()
    sole: list[str] = []
    for org_id, name in owned:
        await set_context(db, org_id=org_id)  # counting other members needs the org's context
        owners = (
            await db.execute(
                select(func.count())
                .select_from(Membership)
                .where(Membership.org_id == org_id, Membership.role == Role.OWNER)
            )
        ).scalar_one()
        if owners <= 1:
            sole.append(name)
    if sole:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"You are the only owner of {', '.join(sole)}. Make another member an owner, or "
            "delete the organization, before deleting your account.",
        )
    await db.execute(delete(User).where(User.id == auth.user.id))
    await db.commit()
    clear_session_cookie(response, settings)
    log.info("user.deleted", user_id=str(auth.user.id))
