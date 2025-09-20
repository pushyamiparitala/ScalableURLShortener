from __future__ import annotations

import asyncio
import secrets
import string
from datetime import UTC, datetime, timedelta

from redis.asyncio import Redis
from sqlalchemy import Select, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api import schemas
from app.core.config import Settings, get_settings
from app.models.url import ShortUrl


class ShortCodeCollisionError(RuntimeError):
    """Raised when a chosen short code already exists."""


class URLService:
    """Encapsulates persistence, caching, and auxiliary policies for short URLs."""

    def __init__(self, session: AsyncSession, redis: Redis, settings: Settings | None = None) -> None:
        self._session = session
        self._redis = redis
        self._settings = settings or get_settings()
        self._alphabet = string.ascii_letters + string.digits

    async def create_short_url(self, payload: schemas.CreateShortUrlRequest) -> ShortUrl:
        original_url = str(payload.url)
        if len(original_url) > self._settings.max_url_length:
            raise ValueError("URL length exceeds configured maximum")

        if payload.custom_code and await self._code_exists(payload.custom_code):
            raise ShortCodeCollisionError("Short code already exists")

        short_code = payload.custom_code or await self._generate_unique_code()
        expires_at = (
            datetime.now(tz=UTC) + timedelta(seconds=payload.expires_in_seconds)
            if payload.expires_in_seconds
            else None
        )

        entity = ShortUrl(
            original_url=original_url,
            short_code=short_code,
            expires_at=expires_at,
        )

        self._session.add(entity)
        try:
            await self._session.commit()
        except IntegrityError as exc:
            await self._session.rollback()
            raise ShortCodeCollisionError("Short code already exists") from exc

        await self._session.refresh(entity)
        await self._prime_caches(entity)
        return entity

    async def resolve_original_url(self, short_code: str) -> str | None:
        cache_key = self._cache_key(short_code)
        cached_url = await self._redis.get(cache_key)
        if cached_url:
            await self._redis.incr(self._hit_key(short_code))
            return cached_url

        stmt: Select[tuple[ShortUrl]] = select(ShortUrl).where(ShortUrl.short_code == short_code)
        entity = (await self._session.scalars(stmt)).one_or_none()
        if not entity:
            return None

        if entity.expires_at and entity.expires_at <= datetime.now(tz=UTC):
            await self._session.delete(entity)
            await self._session.commit()
            await self._redis.delete(cache_key)
            await self._redis.delete(self._hit_key(short_code))
            return None

        pending_hits_raw = await self._redis.getdel(self._hit_key(short_code))
        pending_hits = int(pending_hits_raw) if pending_hits_raw else 0
        total_increment = pending_hits + 1

        await self._session.execute(
            update(ShortUrl)
            .where(ShortUrl.id == entity.id)
            .values({ShortUrl.hit_count: ShortUrl.hit_count + total_increment})
        )
        await self._session.commit()

        await self._prime_caches(entity)
        return entity.original_url

    async def get_metadata(self, short_code: str) -> ShortUrl | None:
        stmt = select(ShortUrl).where(ShortUrl.short_code == short_code)
        entity = (await self._session.scalars(stmt)).one_or_none()
        if not entity:
            return None

        if entity.expires_at and entity.expires_at <= datetime.now(tz=UTC):
            await self._session.delete(entity)
            await self._session.commit()
            await self._redis.delete(self._cache_key(short_code))
            await self._redis.delete(self._hit_key(short_code))
            return None

        pending_hits_raw = await self._redis.getdel(self._hit_key(short_code))
        pending_hits = int(pending_hits_raw) if pending_hits_raw else 0

        if pending_hits:
            await self._session.execute(
                update(ShortUrl)
                .where(ShortUrl.id == entity.id)
                .values({ShortUrl.hit_count: ShortUrl.hit_count + pending_hits})
            )
            await self._session.commit()
            entity.hit_count += pending_hits
            await self._redis.set(self._hit_key(short_code), "0")
        else:
            await self._redis.setnx(self._hit_key(short_code), "0")

        return entity

    async def _generate_unique_code(self) -> str:
        for _ in range(10):
            candidate = "".join(secrets.choice(self._alphabet) for _ in range(self._settings.short_code_length))
            if not await self._code_exists(candidate):
                return candidate
        raise ShortCodeCollisionError("Unable to generate a unique short code after multiple attempts")

    async def _code_exists(self, short_code: str) -> bool:
        exists_cache = await self._redis.exists(self._cache_key(short_code))
        if exists_cache:
            return True
        stmt = select(func.count(ShortUrl.id)).where(ShortUrl.short_code == short_code)
        result = await self._session.execute(stmt)
        return result.scalar_one() > 0

    async def _prime_caches(self, entity: ShortUrl) -> None:
        ttl = self._settings.cache_ttl_seconds
        if entity.expires_at:
            ttl = min(
                ttl,
                max(1, int((entity.expires_at - datetime.now(tz=UTC)).total_seconds())),
            )
        await asyncio.gather(
            self._redis.set(self._cache_key(entity.short_code), entity.original_url, ex=ttl),
            self._redis.setnx(self._hit_key(entity.short_code), "0"),
        )

    @staticmethod
    def _cache_key(short_code: str) -> str:
        return f"url:{short_code}"

    @staticmethod
    def _hit_key(short_code: str) -> str:
        return f"url:hits:{short_code}"
