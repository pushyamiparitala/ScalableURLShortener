from dataclasses import dataclass

from redis.asyncio import Redis

from app.core.config import get_settings


class RateLimitExceededError(RuntimeError):
    """Raised when the caller exceeds the configured request quota."""


@dataclass
class RateLimiter:
    redis: Redis
    limit: int
    window_seconds: int

    async def check(self, identifier: str) -> None:
        key = f"rate-limit:{identifier}"
        current = await self.redis.incr(key)
        if current == 1:
            await self.redis.expire(key, self.window_seconds)
        if current > self.limit:
            ttl = await self.redis.ttl(key)
            raise RateLimitExceededError(f"Rate limit exceeded. Retry in {ttl if ttl > 0 else self.window_seconds} seconds.")


_settings = get_settings()


def build_rate_limiter(redis: Redis) -> RateLimiter:
    return RateLimiter(
        redis=redis,
        limit=_settings.rate_limit_requests,
        window_seconds=_settings.rate_limit_window_seconds,
    )
