"""Health endpoints.

- /healthz  liveness: the process is up. No dependencies are touched, so an orchestrator
            never restarts the API because Postgres is briefly unavailable.
- /readyz   readiness: Postgres reachable, database migrated to the latest revision, Redis
            reachable. Returns 503 with per-check detail when anything fails.
"""

import asyncio
import time
from collections.abc import Awaitable, Callable
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal

from alembic.config import Config
from alembic.script import ScriptDirectory
from fastapi import APIRouter, Depends, Response, status
from pydantic import BaseModel
from sqlalchemy import text

from app.core.config import Settings, get_settings
from app.core.db import get_engine
from app.core.redis import get_redis

router = APIRouter(tags=["health"])

ALEMBIC_INI = Path(__file__).resolve().parents[2] / "alembic.ini"

CheckStatus = Literal["ok", "fail"]


class CheckResult(BaseModel):
    status: CheckStatus
    latency_ms: float
    detail: str | None = None


class LivenessResponse(BaseModel):
    status: Literal["ok"] = "ok"


class ReadinessResponse(BaseModel):
    status: Literal["ready", "not_ready"]
    checks: dict[str, CheckResult]


class MetaResponse(BaseModel):
    name: str
    version: str
    environment: str
    currency: Literal["USD"] = "USD"


@lru_cache
def alembic_head() -> str | None:
    config = Config(str(ALEMBIC_INI))
    config.set_main_option("script_location", str(ALEMBIC_INI.parent / "alembic"))
    return ScriptDirectory.from_config(config).get_current_head()


async def check_database() -> str | None:
    """Return None when healthy, otherwise a short failure description."""
    async with get_engine().connect() as conn:
        await conn.execute(text("SELECT 1"))
        result = await conn.execute(text("SELECT version_num FROM alembic_version"))
        current = result.scalar_one_or_none()
    head = alembic_head()
    if current != head:
        return f"migrations pending: database at {current}, code at {head}"
    return None


async def check_redis() -> str | None:
    pong = await get_redis().ping()
    return None if pong else "no PONG"


Check = Callable[[], Awaitable[str | None]]


def get_readiness_checks() -> dict[str, Check]:
    return {"database": check_database, "redis": check_redis}


async def _run_check(check: Check, timeout_s: float) -> CheckResult:
    started = time.perf_counter()
    try:
        failure = await asyncio.wait_for(check(), timeout=timeout_s)
    except TimeoutError:
        failure = f"timed out after {timeout_s}s"
    except Exception as exc:
        # Only the exception class: messages can contain connection strings.
        failure = f"error: {type(exc).__name__}"
    latency = round((time.perf_counter() - started) * 1000, 1)
    if failure is None:
        return CheckResult(status="ok", latency_ms=latency)
    return CheckResult(status="fail", latency_ms=latency, detail=failure)


@router.get("/healthz", response_model=LivenessResponse)
async def healthz() -> LivenessResponse:
    return LivenessResponse()


@router.get(
    "/readyz",
    response_model=ReadinessResponse,
    responses={503: {"model": ReadinessResponse}},
)
async def readyz(
    response: Response,
    checks: Annotated[dict[str, Check], Depends(get_readiness_checks)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> ReadinessResponse:
    names = list(checks)
    results = await asyncio.gather(
        *(_run_check(checks[name], settings.readiness_timeout_s) for name in names)
    )
    by_name = dict(zip(names, results, strict=True))
    ready = all(result.status == "ok" for result in results)
    if not ready:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return ReadinessResponse(status="ready" if ready else "not_ready", checks=by_name)


@router.get("/api/v1/meta", response_model=MetaResponse)
async def meta(settings: Annotated[Settings, Depends(get_settings)]) -> MetaResponse:
    return MetaResponse(
        name=settings.app_name,
        version=settings.app_version,
        environment=settings.app_env,
    )
