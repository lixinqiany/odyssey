import asyncio

from structlog.stdlib import get_logger

from odyssey.runtime import Odyssey
from odyssey.utils.load_env import load_env
from odyssey.utils.logging import setup_logging

logger = get_logger(__name__)


async def bootstrap() -> None:
    load_env()
    setup_logging()

    odyssey = Odyssey()
    try:
        await odyssey.run()
        await odyssey.wait()
    finally:
        await odyssey.shutdown()


def main() -> None:
    asyncio.run(bootstrap())


if __name__ == "__main__":
    main()
