"""Organization context for tenant-scoped routes.

Every tenant route depends on `require(permission)`. It reads the X-Org-Id header, confirms the
caller is a member of that organization, applies the PostgreSQL tenant context and checks the
permission. Non-members get the same 403 whether or not the organization exists, so the API
does not reveal which organization IDs are real.
"""

import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Header, HTTPException, status
from sqlalchemy import select

from app.auth.deps import DB, CurrentAuth
from app.auth.models import User
from app.control.models import TeamScope
from app.core.db import set_context
from app.tenancy.models import Membership
from app.tenancy.permissions import Permission, Role, permissions_for


@dataclass
class OrgContext:
    org_id: uuid.UUID
    user: User
    membership: Membership
    permissions: frozenset[Permission]
    # Teams whose spend this member may see; None means the whole organization.
    teams: frozenset[str] | None = None

    @property
    def role(self) -> str:
        return self.membership.role

    @property
    def scoped(self) -> bool:
        return self.teams is not None


async def get_org_context(
    auth: CurrentAuth,
    db: DB,
    x_org_id: Annotated[str | None, Header()] = None,
) -> OrgContext:
    if not x_org_id:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Missing X-Org-Id header.")
    try:
        org_id = uuid.UUID(x_org_id)
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "X-Org-Id must be a UUID.") from exc
    membership = (
        await db.execute(
            select(Membership).where(
                Membership.org_id == org_id, Membership.user_id == auth.user.id
            )
        )
    ).scalar_one_or_none()
    if membership is None:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "You are not a member of this organization.")
    await set_context(db, org_id=org_id)
    teams = None
    if membership.role == Role.TEAM_LEAD:
        teams = frozenset(
            str(t)
            for t in (
                await db.execute(
                    select(TeamScope.team_id).where(
                        TeamScope.org_id == org_id, TeamScope.user_id == auth.user.id
                    )
                )
            ).scalars()
        )
    return OrgContext(
        org_id=org_id,
        user=auth.user,
        membership=membership,
        permissions=permissions_for(membership.role),
        teams=teams,
    )


def require(permission: Permission) -> Callable[..., Awaitable[OrgContext]]:
    async def dependency(
        ctx: Annotated[OrgContext, Depends(get_org_context)],
    ) -> OrgContext:
        if permission not in ctx.permissions:
            raise HTTPException(
                status.HTTP_403_FORBIDDEN, f"Your role does not allow this ({permission.value})."
            )
        return ctx

    return dependency
