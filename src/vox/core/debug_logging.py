"""Python binding for the Rust debug logging library (``vox_debug_logger.dll``).

Provides a low-level debug logging backend that works independently of
Python's :mod:`logging` subsystem. Useful during early startup, crash
scenarios, and when the Python logger is not yet configured.

The DLL is expected at ``native/vox_debug_logger.dll`` relative to the
project root, or at ``%LOCALAPPDATA%\\Project Vox\\native\\`` after
installation.
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes
from pathlib import Path
from typing import Optional

from vox.core.config import get_app_dirs

__all__ = [
    "DebugLogger",
    "debug_logger",
]


def _find_dll() -> Optional[Path]:
    """Locate the debug logger DLL."""
    # 1. Project root (development)
    # src/vox/core/debug_logging.py -> parents[3] = project root
    project_root = Path(__file__).resolve().parents[3]
    candidate = project_root / "native" / "vox_debug_logger.dll"
    if candidate.exists():
        return candidate

    # 2. Installed location
    app_dirs = get_app_dirs()
    candidate = app_dirs.config / "native" / "vox_debug_logger.dll"
    if candidate.exists():
        return candidate

    return None


# Function pointer types for the C ABI.
# All log functions: void f(const char *tag, size_t tag_len,
#                          const char *msg, size_t msg_len)
_LOG_FUNC = ctypes.CFUNCTYPE(
    None,
    ctypes.c_char_p,
    ctypes.c_size_t,
    ctypes.c_char_p,
    ctypes.c_size_t,
)

_INIT_FUNC = ctypes.CFUNCTYPE(
    None,
    ctypes.c_char_p,
    ctypes.c_size_t,
    ctypes.c_char_p,
    ctypes.c_size_t,
)

_VOID_FUNC = ctypes.CFUNCTYPE(None)


class DebugLogger:
    """Wrapper around ``vox_debug_logger.dll`` via ctypes."""

    def __init__(self) -> None:
        self._dll: Optional[ctypes.CDLL] = None
        self._initialized = False

    def _load(self) -> bool:
        """Load the DLL if not already loaded."""
        if self._dll is not None:
            return True
        dll_path = _find_dll()
        if dll_path is None:
            return False
        try:
            self._dll = ctypes.CDLL(str(dll_path))
            self._setup_signatures()
            return True
        except OSError:
            self._dll = None
            return False

    def _setup_signatures(self) -> None:
        """Set ctypes argument/return types for all exported functions."""
        dll = self._dll
        assert dll is not None

        dll.vox_log_init.argtypes = [
            ctypes.c_char_p,
            ctypes.c_size_t,
            ctypes.c_char_p,
            ctypes.c_size_t,
        ]
        dll.vox_log_init.restype = None

        dll.vox_log_debug.argtypes = [
            ctypes.c_char_p,
            ctypes.c_size_t,
            ctypes.c_char_p,
            ctypes.c_size_t,
        ]
        dll.vox_log_debug.restype = None

        dll.vox_log_info.argtypes = [
            ctypes.c_char_p,
            ctypes.c_size_t,
            ctypes.c_char_p,
            ctypes.c_size_t,
        ]
        dll.vox_log_info.restype = None

        dll.vox_log_warn.argtypes = [
            ctypes.c_char_p,
            ctypes.c_size_t,
            ctypes.c_char_p,
            ctypes.c_size_t,
        ]
        dll.vox_log_warn.restype = None

        dll.vox_log_error.argtypes = [
            ctypes.c_char_p,
            ctypes.c_size_t,
            ctypes.c_char_p,
            ctypes.c_size_t,
        ]
        dll.vox_log_error.restype = None

        dll.vox_log_flush.argtypes = []
        dll.vox_log_flush.restype = None

        dll.vox_log_shutdown.argtypes = []
        dll.vox_log_shutdown.restype = None

    def init(self, log_dir: str, level: str = "debug") -> None:
        """Initialize the Rust debug logger.

        Parameters
        ----------
        log_dir : str
            Directory for the debug log file.
        level : str
            Minimum log level: ``debug``, ``info``, ``warn``, ``error``.
        """
        if not self._load():
            return
        self._dll.vox_log_init(
            log_dir.encode("utf-8"),
            len(log_dir.encode("utf-8")),
            level.encode("utf-8"),
            len(level.encode("utf-8")),
        )
        self._initialized = True

    def debug(self, tag: str, message: str) -> None:
        """Write a debug-level entry."""
        self._log("debug", tag, message)

    def info(self, tag: str, message: str) -> None:
        """Write an info-level entry."""
        self._log("info", tag, message)

    def warn(self, tag: str, message: str) -> None:
        """Write a warning-level entry."""
        self._log("warn", tag, message)

    def error(self, tag: str, message: str) -> None:
        """Write an error-level entry."""
        self._log("error", tag, message)

    def _log(self, level: str, tag: str, message: str) -> None:
        if not self._load():
            return
        tag_b = tag.encode("utf-8")
        msg_b = message.encode("utf-8")
        if level == "debug":
            self._dll.vox_log_debug(tag_b, len(tag_b), msg_b, len(msg_b))
        elif level == "info":
            self._dll.vox_log_info(tag_b, len(tag_b), msg_b, len(msg_b))
        elif level == "warn":
            self._dll.vox_log_warn(tag_b, len(tag_b), msg_b, len(msg_b))
        elif level == "error":
            self._dll.vox_log_error(tag_b, len(tag_b), msg_b, len(msg_b))

    def flush(self) -> None:
        """Flush pending writes to disk."""
        if self._dll is not None:
            self._dll.vox_log_flush()

    def shutdown(self) -> None:
        """Shut down the logger and close the log file."""
        if self._dll is not None:
            self._dll.vox_log_shutdown()
            self._initialized = False


# Singleton instance.
debug_logger = DebugLogger()
