import asyncio
import os

from alembic import context
from sqlalchemy.ext.asyncio import create_async_engine

from xplore.models import Base

URL = os.environ.get(
    "XPLORE_DATABASE_URL", "postgresql+asyncpg://xplore:xplore@localhost:5432/xplore"
)


def run(connection) -> None:  # type: ignore[no-untyped-def]
    context.configure(connection=connection, target_metadata=Base.metadata)
    with context.begin_transaction():
        context.run_migrations()


async def main() -> None:
    engine = create_async_engine(URL)
    async with engine.connect() as conn:
        await conn.run_sync(run)
    await engine.dispose()


asyncio.run(main())
