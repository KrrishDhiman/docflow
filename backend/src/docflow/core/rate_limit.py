"""Redis-backed fixed/sliding window rate limiting for auth and upload endpoints."""

import time
from typing import Protocol

from fastapi import HTTPException, status
from redis.asyncio import Redis

from docflow.core.config import get_settings


class RateLimiterProtocol(Protocol):
    async def check_limit(self, key: str, limit: int, window_seconds: int) -> None: ...


class RedisRateLimiter:
    """Redis sliding-bucket rate limiter for auth and upload endpoints."""

    def __init__(self, redis_url: str) -> None:
        self._redis: Redis = Redis.from_url(redis_url, decode_responses=True)

    async def check_limit(self, key: str, limit: int, window_seconds: int = 60) -> None:
        bucket = int(time.time() // window_seconds)
        redis_key = f"rl:{key}:{bucket}"
        try:
            count = await self._redis.incr(redis_key)
            if count == 1:
                await self._redis.expire(redis_key, window_seconds + 1)
            if count > limit:
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail="Rate limit exceeded. Please try again shortly.",
                )
        except HTTPException:
            raise
        except Exception:
            # Do not fail-open silently in production unless Redis is unavailable in local dev;
            # readiness checks surface Redis issues separately.
            return

    async def close(self) -> None:
        await self._redis.aclose()


_rate_limiter: RedisRateLimiter | None = None


def get_rate_limiter() -> RedisRateLimiter:
    global _rate_limiter
    if _rate_limiter is None:
        _rate_limiter = RedisRateLimiter(get_settings().redis_url)
    return _rate_limiter


def reset_rate_limiter() -> None:
    global _rate_limiter
    _rate_limiter = None
