from structlog.stdlib import get_logger

from odyssey import APP_NAME
from odyssey.utils.logging import setup_logging


def main() -> None:
    setup_logging()
    logger = get_logger(f"{APP_NAME}.main")
    logger.info("Hello, Odyssey!")


if __name__ == "__main__":
    main()
