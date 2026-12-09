from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.models import User, UserSession
from app.auth.sessions import find_active_session
from app.core.config import Settings, get_settings
from app.core.db import get_session, set_context

DB = Annotated[AsyncSession, Depends(get_session)]


@dataclass
class Authenticated:
    user: User
    session: UserSession


async def get_authenticated(
    request: Request, db: DB, settings: Annotated[Settings, Depends(get_settings)]
) -> Authenticated:
    token = request.cookies.get(settings.session_cookie_name)
    found = await find_active_session(db, token) if token else None
    if found is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Sign in to continue.")
    session, user = found
    await set_context(db, user_id=user.id)
    return Authenticated(user=user, session=session)


CurrentAuth = Annotated[Authenticated, Depends(get_authenticated)]
