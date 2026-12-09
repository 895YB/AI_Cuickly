"""Fixed-window rate limiting in Redis for sensitive endpoints (login, invitation accept).

Fails open if Redis is unavailable: logins keep working, and the failure is logged.
"""

from fastapi import HTTPException, Request, status

from app.core.logging import get_logger
from app.core.redis import get_redis

log = get_logger("ratelimit")


def client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


async def enforce_rate_limit(request: Request, bucket: str, limit: int, window_s: int) -> None:
    key = f"rl:{bucket}:{client_ip(request)}"
    try:
        redis = get_redis()
        count = await redis.incr(key)
        if count == 1:
            await redis.expire(key, window_s)
    except Exception as exc:
        log.warning("rate_limit_unavailable", bucket=bucket, error=type(exc).__name__)
        return
    if count > limit:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "Too many attempts. Try again shortly.",
            headers={"Retry-After": str(window_s)},
        )
