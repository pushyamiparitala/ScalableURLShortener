import pytest
from fakeredis.aioredis import FakeRedis
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.api.dependencies import enforce_rate_limit, get_db, get_redis
from app.cache.rate_limiter import RateLimiter, RateLimitExceededError
from app.db.base import Base
from app.main import app


@pytest.fixture
async def redis_client() -> FakeRedis:
    client = FakeRedis()
    await client.flushall()
    try:
        yield client
    finally:
        await client.aclose()


@pytest.fixture
async def session_factory():
    engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        echo=False,
        poolclass=NullPool,
    )
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    try:
        yield factory
    finally:
        await engine.dispose()


@pytest.fixture
async def client(session_factory, redis_client):
    async def override_get_db():
        async with session_factory() as session:
            yield session

    async def override_get_redis():
        yield redis_client

    original_overrides = dict(app.dependency_overrides)
    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_redis] = override_get_redis

    async with AsyncClient(app=app, base_url="http://testserver") as test_client:
        yield test_client

    app.dependency_overrides = original_overrides


@pytest.mark.asyncio
async def test_create_and_resolve_url(client: AsyncClient):
    response = await client.post(
        "/api/v1/urls",
        json={"target_url": "https://example.org/resource"},
    )
    assert response.status_code == 201
    body = response.json()
    short_code = body["short_code"]
    assert body["short_url"].endswith(short_code)

    resolve_response = await client.get(f"/api/v1/urls/{short_code}/resolve")
    assert resolve_response.status_code == 200
    assert resolve_response.json()["original_url"].startswith("https://example.org")

    redirect_response = await client.get(f"/{short_code}", follow_redirects=False)
    assert redirect_response.status_code == 307
    assert redirect_response.headers["location"].startswith("https://example.org")


@pytest.mark.asyncio
async def test_custom_code_conflict(client: AsyncClient):
    first = await client.post(
        "/api/v1/urls",
        json={"target_url": "https://example.org/one", "custom_code": "custom123"},
    )
    assert first.status_code == 201

    conflict = await client.post(
        "/api/v1/urls",
        json={"target_url": "https://example.org/two", "custom_code": "custom123"},
    )
    assert conflict.status_code == 409


@pytest.mark.asyncio
async def test_rate_limit_enforced(client: AsyncClient, redis_client: FakeRedis):
    async def strict_rate_limit(request):
        limiter = RateLimiter(redis_client, limit=1, window_seconds=60)
        try:
            await limiter.check("test-client")
        except RateLimitExceededError as exc:
            from fastapi import HTTPException, status

            raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail=str(exc)) from exc

    original = app.dependency_overrides.get(enforce_rate_limit)
    app.dependency_overrides[enforce_rate_limit] = strict_rate_limit

    first = await client.post(
        "/api/v1/urls",
        json={"target_url": "https://example.org/limited"},
    )
    assert first.status_code == 201

    second = await client.post(
        "/api/v1/urls",
        json={"target_url": "https://example.org/limited2"},
    )
    assert second.status_code == 429

    if original is not None:
        app.dependency_overrides[enforce_rate_limit] = original
    else:
        app.dependency_overrides.pop(enforce_rate_limit, None)
