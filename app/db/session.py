from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine

from app.config import get_settings
from app.db.models import Base

_engine: AsyncEngine | None = None
_sessionmaker: async_sessionmaker[AsyncSession] | None = None


def get_engine() -> AsyncEngine:
    global _engine, _sessionmaker
    if _engine is None:
        s = get_settings()
        kw = {}
        if not s.database_url.startswith("sqlite"):
            # Enough connections for every job a worker runs at once (worker max_jobs),
            # plus a few for scheduled jobs, so a busy moment never queues on the database.
            kw = {"pool_size": s.db_pool_size, "max_overflow": s.db_max_overflow, "pool_timeout": 20}
        _engine = create_async_engine(s.database_url, pool_pre_ping=True, **kw)
        _sessionmaker = async_sessionmaker(_engine, expire_on_commit=False)
    return _engine


def sessionmaker() -> async_sessionmaker[AsyncSession]:
    get_engine()
    assert _sessionmaker is not None
    return _sessionmaker


async def init_db() -> None:
    from sqlalchemy import text

    async with get_engine().begin() as conn:
        if conn.dialect.name == "postgresql":
            # web and worker start together; on an empty database only one may create the tables.
            await conn.execute(text("SELECT pg_advisory_xact_lock(724501)"))
        await conn.run_sync(Base.metadata.create_all)


def reset_engine_for_tests(url: str) -> None:
    global _engine, _sessionmaker
    _engine = create_async_engine(url)
    _sessionmaker = async_sessionmaker(_engine, expire_on_commit=False)
