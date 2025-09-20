import asyncio

from app.db.session import engine
from app.db.base import Base
import app.models  # noqa: F401  # ensure models are imported for metadata


async def init_db() -> None:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


if __name__ == "__main__":  # pragma: no cover - utility script
    asyncio.run(init_db())
