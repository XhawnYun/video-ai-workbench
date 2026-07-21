"""Unified logging setup — single entry point for all modules."""

import sys
from pathlib import Path
from loguru import logger


def setup_logging(
    level: str = "INFO",
    log_dir: str | Path | None = None,
    rotation: str = "10 MB",
    retention: str = "7 days",
) -> None:
    """Configure loguru for the entire application.

    Args:
        level: Log level (DEBUG/INFO/WARNING/ERROR).
        log_dir: Directory for log files. None = no file logging.
        rotation: File rotation policy.
        retention: File retention policy.
    """
    logger.remove()

    # Stderr: colored, timestamped
    logger.add(
        sys.stderr,
        level=level,
        format=(
            "<green>{time:HH:mm:ss.SSS}</green> | "
            "<level>{level: <8}</level> | "
            "<cyan>{name}</cyan>:<cyan>{function}</cyan>:<cyan>{line}</cyan> - "
            "<level>{message}</level>"
        ),
        colorize=True,
    )

    # File: structured, rotating
    if log_dir:
        log_dir = Path(log_dir)
        log_dir.mkdir(parents=True, exist_ok=True)
        logger.add(
            log_dir / "app_{time:YYYY-MM-DD}.log",
            level="DEBUG",
            rotation=rotation,
            retention=retention,
            format="{time:YYYY-MM-DD HH:mm:ss.SSS} | {level: <8} | {name}:{function}:{line} | {message}",
        )

    logger.info(f"Logging initialized (level={level})")
