"""Health and readiness endpoints."""

from fastapi import APIRouter, HTTPException, status
from redis.asyncio import Redis
from sqlalchemy import text

from docflow.core.config import get_settings
from docflow.db.session import get_async_session_factory

router = APIRouter(tags=["ops"])


@router.get("/healthz")
async def healthz() -> dict[str, str]:
    """Liveness probe."""
    return {"status": "ok"}


@router.get("/readyz")
async def readyz() -> dict[str, str]:
    """Readiness probe verifying Postgres and Redis connectivity."""
    settings = get_settings()
    try:
        factory = get_async_session_factory()
        async with factory() as session:
            await session.execute(text("SELECT 1"))
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Database not ready: {exc}",
        ) from exc

    redis_client = Redis.from_url(settings.redis_url)
    try:
        await redis_client.ping()
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Redis not ready: {exc}",
        ) from exc
    finally:
        await redis_client.aclose()

    return {"status": "ready"}
