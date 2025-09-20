from collections.abc import AsyncIterator

from fastapi import Depends, HTTPException, Request, status
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from app.cache.rate_limiter import RateLimitExceededError, build_rate_limiter
from app.cache.redis import get_redis
from app.db.session import get_db
from app.services.url_service import URLService


async def enforce_rate_limit(
    request: Request, redis: Redis = Depends(get_redis)
) -> None:
    client_host = request.client.host if request.client else "anonymous"
    limiter = build_rate_limiter(redis)
    try:
        await limiter.check(client_host)
    except RateLimitExceededError as exc:
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail=str(exc)) from exc


async def get_url_service(
    session: AsyncSession = Depends(get_db),
    redis: Redis = Depends(get_redis),
) -> AsyncIterator[URLService]:
    yield URLService(session=session, redis=redis)
