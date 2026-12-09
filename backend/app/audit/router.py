import uuid
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy import select, tuple_

from app.audit.models import AuditLog
from app.auth.deps import DB
from app.auth.models import User
from app.tenancy.deps import OrgContext, require
from app.tenancy.permissions import Permission

router = APIRouter(prefix="/api/v1", tags=["audit"])


class AuditOut(BaseModel):
    id: str
    created_at: datetime
    actor_email: str | None
    action: str
    target_type: str
    target_id: str | None
    before: dict[str, Any] | None
    after: dict[str, Any] | None
    ip: str | None


class AuditPage(BaseModel):
    items: list[AuditOut]
    next_cursor: str | None


@router.get("/audit-logs", response_model=AuditPage)
async def list_audit_logs(
    ctx: Annotated[OrgContext, Depends(require(Permission.AUDIT_READ))],
    db: DB,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    cursor: Annotated[str | None, Query(description="next_cursor from the previous page")] = None,
    action: Annotated[str | None, Query(max_length=80)] = None,
) -> AuditPage:
    stmt = (
        select(AuditLog, User.email)
        .outerjoin(User, User.id == AuditLog.actor_user_id)
        .where(AuditLog.org_id == ctx.org_id)
    )
    if action:
        stmt = stmt.where(AuditLog.action == action)
    if cursor:
        created, _, last_id = cursor.partition("_")
        try:
            position = (datetime.fromisoformat(created), uuid.UUID(last_id))
        except ValueError as exc:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Invalid cursor.") from exc
        stmt = stmt.where(tuple_(AuditLog.created_at, AuditLog.id) < position)
    rows = (
        await db.execute(
            stmt.order_by(AuditLog.created_at.desc(), AuditLog.id.desc()).limit(limit + 1)
        )
    ).all()
    items = [
        AuditOut(
            id=str(log.id),
            created_at=log.created_at,
            actor_email=email,
            action=log.action,
            target_type=log.target_type,
            target_id=log.target_id,
            before=log.before,
            after=log.after,
            ip=log.ip,
        )
        for log, email in rows[:limit]
    ]
    last = rows[limit - 1][0] if len(rows) > limit else None
    return AuditPage(
        items=items, next_cursor=f"{last.created_at.isoformat()}_{last.id}" if last else None
    )
