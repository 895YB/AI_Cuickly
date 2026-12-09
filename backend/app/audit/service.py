"""Write audit entries in the same transaction as the change they describe."""

import uuid
from typing import Any

from fastapi import Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.models import AuditLog
from app.core.ratelimit import client_ip

# Never stored in before/after snapshots.
REDACTED_KEYS = {"token", "token_hash", "password", "secret", "api_key"}


def _clean(data: dict[str, Any] | None) -> dict[str, Any] | None:
    if data is None:
        return None
    return {
        key: ("[redacted]" if key in REDACTED_KEYS else _jsonable(value))
        for key, value in data.items()
    }


def _jsonable(value: Any) -> Any:
    if isinstance(value, uuid.UUID):
        return str(value)
    if isinstance(value, dict):
        return _clean(value)
    if isinstance(value, list | tuple):
        return [_jsonable(v) for v in value]
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return value


def record(
    db: AsyncSession,
    *,
    org_id: uuid.UUID,
    actor_user_id: uuid.UUID | None,
    action: str,
    target_type: str,
    target_id: uuid.UUID | str | None = None,
    before: dict[str, Any] | None = None,
    after: dict[str, Any] | None = None,
    request: Request | None = None,
) -> None:
    db.add(
        AuditLog(
            org_id=org_id,
            actor_user_id=actor_user_id,
            action=action,
            target_type=target_type,
            target_id=str(target_id) if target_id is not None else None,
            before=_clean(before),
            after=_clean(after),
            ip=client_ip(request) if request else None,
            user_agent=(request.headers.get("user-agent", "")[:400] or None) if request else None,
        )
    )
