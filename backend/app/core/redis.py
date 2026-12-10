from functools import lru_cache

from redis.asyncio import Redis

from app.core.config import get_settings


@lru_cache
def get_redis() -> "Redis":
    return Redis.from_url(
        get_settings().redis_url,
        decode_responses=True,
        # A Redis outage must not hang requests: rate limits fail open after this.
        socket_connect_timeout=2,
        socket_timeout=2,
        health_check_interval=30,
    )


async def close_redis() -> None:
    """Close the shared client on shutdown (only if one was created)."""
    if get_redis.cache_info().currsize:
        await get_redis().aclose()
        get_redis.cache_clear()
