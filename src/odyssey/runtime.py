import asyncio
import signal
from contextlib import AsyncExitStack, suppress

from structlog.stdlib import get_logger

from odyssey.modules.infra.postgres import Postgres

logger = get_logger(__name__)


class Odyssey:
    def __init__(self) -> None:
        self.postgres = Postgres()

        self._stack = AsyncExitStack()
        self._shutdown_event = asyncio.Event()

    async def run(self) -> None:
        self.listen2shutdown()
        await self._stack.enter_async_context(self.postgres)

    async def wait(self) -> None:
        logger.info("网关已启动，按 Ctrl+C 退出")
        await self._shutdown_event.wait()

    async def shutdown(self) -> None:
        await self._stack.aclose()

    def listen2shutdown(self) -> None:
        loop = asyncio.get_running_loop()

        for sig in (signal.SIGINT, signal.SIGTERM):
            with suppress(NotImplementedError):
                loop.add_signal_handler(sig, self._shutdown_event.set)
