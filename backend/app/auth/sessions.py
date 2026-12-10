"""Server-side sessions. The browser holds an opaque random token in an HttpOnly cookie;
the database stores only its SHA-256 hash."""

from datetime import UTC, datetime, timedelta

from fastapi import Request, Response
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.models import User, UserSession
from app.core.config import Settings
from app.core.ratelimit import client_ip
from app.core.security import hash_token, new_token

LAST_SEEN_RESOLUTION = timedelta(minutes=5)


async def create_session(
    db: AsyncSession,
    user: User,
    request: Request,
    settings: Settings,
    *,
    ttl_hours: int | None = None,
) -> str:
    token = new_token()
    now = datetime.now(UTC)
    db.add(
        UserSession(
            user_id=user.id,
            token_hash=hash_token(token),
            expires_at=now + timedelta(hours=ttl_hours or settings.session_ttl_hours),
            ip=client_ip(request),
            user_agent=request.headers.get("user-agent", "")[:400] or None,
        )
    )
    user.last_login_at = now
    return token


async def find_active_session(db: AsyncSession, token: str) -> tuple[UserSession, User] | None:
    now = datetime.now(UTC)
    row = (
        await db.execute(
            select(UserSession, User)
            .join(User, User.id == UserSession.user_id)
            .where(
                UserSession.token_hash == hash_token(token),
                UserSession.revoked_at.is_(None),
                UserSession.expires_at > now,
            )
        )
    ).first()
    if row is None:
        return None
    session, user = row
    if now - session.last_seen_at > LAST_SEEN_RESOLUTION:
        session.last_seen_at = now
    return session, user


async def revoke_session(db: AsyncSession, token: str) -> None:
    await db.execute(
        update(UserSession)
        .where(UserSession.token_hash == hash_token(token), UserSession.revoked_at.is_(None))
        .values(revoked_at=datetime.now(UTC))
    )


def set_session_cookie(
    response: Response, token: str, settings: Settings, *, ttl_hours: int | None = None
) -> None:
    response.set_cookie(
        settings.session_cookie_name,
        token,
        max_age=(ttl_hours or settings.session_ttl_hours) * 3600,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/",
    )


def clear_session_cookie(response: Response, settings: Settings) -> None:
    response.delete_cookie(
        settings.session_cookie_name,
        path="/",
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
    )
