"""Logging configuration for BuildingPulse."""

import logging
import sys

from app.core.config import settings


def setup_logging() -> None:
    """Configure application-wide structured logging using the standard logging module."""
    log_level = getattr(logging, settings.LOG_LEVEL.upper(), logging.INFO)

    logging.basicConfig(
        level=log_level,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        handlers=[
            logging.StreamHandler(sys.stdout),
        ],
        force=True,
    )


def get_logger(name: str) -> logging.Logger:
    """Retrieve a configured logger instance for a given module.

    Args:
        name: Name of the module/component requesting the logger.

    Returns:
        logging.Logger: Configured logger.
    """
    return logging.getLogger(name)
