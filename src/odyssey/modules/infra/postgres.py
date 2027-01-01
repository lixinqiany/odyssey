import os
from types import TracebackType
from typing import Self

from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from structlog.stdlib import get_logger

logger = get_logger(__name__)


class Postgres:
    def __init__(
        self,
        url: str | None = None,
        *,
        pool_size: int = 10,
        max_overflow: int = 10,
        pool_recycle: int = 1800,
    ) -> None:
        url = url or os.getenv("POSTGRES_URL")
        if not url:
            raise ValueError("Please setup the POSTGRES SQL Connection info...")

        self.engine = create_async_engine(
            url,
            pool_size=pool_size,
            max_overflow=max_overflow,
            pool_recycle=pool_recycle,
            pool_pre_ping=True,
        )
        self.session_factory = async_sessionmaker(self.engine, expire_on_commit=False)

    async def __aenter__(self) -> Self:
        try:
            async with self.engine.connect() as conn:
                await conn.execute(text("SELECT 1"))
        except Exception as e:
            logger.error("PostgreSQL Connection Failed!", error=e)
            raise SystemExit(1) from None

        logger.info("PostgreSQL Connected!")
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        await self.engine.dispose()
        logger.info("PostgreSQL Disconnected!")
