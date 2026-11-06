"""Application logging.

Configures a rotating file logger plus a stdout stream logger. Logs are written
to the user data directory so they persist across sessions but never contain
audio or transcript content (privacy by design).
"""

from __future__ import annotations

import logging
import logging.handlers
import sys
from pathlib import Path

from vox.core.config import get_app_dirs


def setup_logging(level: int | str = logging.INFO) -> logging.Logger:
    """Configure root logging for the application.

    Returns the configured ``vox`` logger. Call once during application startup.
    """
    app_dirs = get_app_dirs()
    log_dir = app_dirs.logs
    log_dir.mkdir(parents=True, exist_ok=True)
    log_file = log_dir / "vox.log"

    logger = logging.getLogger("vox")
    logger.setLevel(level)

    # Avoid duplicate handlers if setup_logging is called more than once.
    if logger.handlers:
        return logger

    fmt = logging.Formatter(
        "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    # Rotating file handler: keep 5 files of 2 MB each.
    fh = logging.handlers.RotatingFileHandler(
        log_file, maxBytes=2 * 1024 * 1024, backupCount=5, encoding="utf-8"
    )
    fh.setFormatter(fmt)
    logger.addHandler(fh)

    # Stream handler for stdout (visible when run from a terminal).
    sh = logging.StreamHandler(sys.stdout)
    sh.setFormatter(fmt)
    logger.addHandler(sh)

    logger.debug("Logging initialized (log file: %s)", log_file)
    return logger


def get_logger(name: str) -> logging.Logger:
    """Return a child logger for the given module name."""
    return logging.getLogger(f"vox.{name}")
