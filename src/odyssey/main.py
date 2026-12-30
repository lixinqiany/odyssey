from structlog.stdlib import get_logger

from odyssey.utils.logging import setup_logging


def main() -> None:
    setup_logging()
    logger = get_logger("odyssey.main")
    logger.info("Hello, Odyssey!")


if __name__ == "__main__":
    main()
