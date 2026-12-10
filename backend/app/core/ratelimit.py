"""Fixed-window rate limiting in Redis.

- Sensitive endpoints (login, invitation accept) are limited per client IP.
- Every authenticated API request is limited per session, so one signed-in browser or script
  cannot monopolise the API (settings: API_RATE_LIMIT_PER_MINUTE, 0 disables it).

Fails open if Redis is unavailable: requests keep working, and the failure is logged.

Behind a reverse proxy, `request.client` is the proxy unless uvicorn trusts it: set
FORWARDED_ALLOW_IPS to the proxy's address so the real client IP is used.
"""

import asyncio
import hashlib
from typing import TYPE_CHECKING

from fastapi import HTTPException, Request, status

from app.core.logging import get_logger
from app.core.redis import get_redis

if TYPE_CHECKING:
    from redis.asyncio import Redis

log = get_logger("ratelimit")

_clients: dict[tuple[int, int], "Redis"] = {}


def _redis() -> "Redis":
    """One client (and connection pool) per event loop, not one per request. Celery runs
    each task in a fresh loop, and a client must not outlive its loop."""
    key = (id(asyncio.get_running_loop()), id(get_redis))
    client = _clients.get(key)
    if client is None:
        if len(_clients) > 16:
            _clients.clear()
        client = _clients[key] = get_redis()
    return client


async def close_redis_clients() -> None:
    """Close the per-loop clients on shutdown."""
    clients = list(_clients.values())
    _clients.clear()
    for client in clients:
        try:
            await client.aclose()
        except Exception as exc:  # already closed, or its loop has gone
            log.debug("redis_close_failed", error=type(exc).__name__)


def client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


async def _hit(key: str, window_s: int) -> int | None:
    try:
        redis = _redis()
        count = int(await redis.incr(key))
        if count == 1:
            await redis.expire(key, window_s)
        return count
    except Exception as exc:
        log.warning("rate_limit_unavailable", key=key.split(":")[1], error=type(exc).__name__)
        return None


async def enforce_rate_limit(request: Request, bucket: str, limit: int, window_s: int) -> None:
    count = await _hit(f"rl:{bucket}:{client_ip(request)}", window_s)
    if count is not None and count > limit:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "Too many attempts. Try again shortly.",
            headers={"Retry-After": str(window_s)},
        )


async def enforce_total_limit(bucket: str, limit: int, window_s: int) -> None:
    """One limit for all clients together, whatever address they claim to come from."""
    count = await _hit(f"rl:{bucket}:all", window_s)
    if count is not None and count > limit:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "The demo is busy. Try again shortly.",
            headers={"Retry-After": "300"},
        )


async def api_limit_exceeded(session_token: str, limit: int) -> bool:
    """True when this session has made more than `limit` API requests this minute."""
    if limit <= 0 or not session_token:
        return False
    digest = hashlib.sha256(session_token.encode()).hexdigest()[:32]
    count = await _hit(f"rl:api:{digest}", 60)
    return count is not None and count > limit
