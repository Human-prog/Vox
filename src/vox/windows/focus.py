"""Phase 9 — Focus preservation for text insertion.

Captures the foreground window handle before dictation begins, verifies
focus has not changed before inserting text, and restores focus afterward.
Never sends text to a different application because focus changed mid-dictation.

Design principles:
- Verify-before-insert: never insert if the foreground window changed
- Graceful degradation: if focus verification fails, insertion is aborted
- No key recording: only reads foreground window identity, not keystrokes
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wintypes
from typing import Optional

from vox.core.errors import WindowsIntegrationError
from vox.core.logging import get_logger

logger = get_logger("windows.focus")

user32 = ctypes.windll.user32


class FocusManager:
    """Manages focus capture and verification for text insertion.

    Before dictation starts, capture() records the foreground window HWND.
    Before any text insertion, verify() confirms the same window is still
    foreground. If focus changed, insertion is aborted to avoid sending
    text to the wrong application.
    """

    def __init__(self) -> None:
        self._captured_hwnd: Optional[int] = None
        self._captured_thread_id: Optional[int] = None
        self._lock = __import__("threading").Lock()

    def capture(self) -> Optional[int]:
        """Capture the current foreground window handle.

        Returns the HWND of the foreground window, or None if no window
        is foreground.
        """
        hwnd = user32.GetForegroundWindow()
        # GetWindowThreadProcessId returns the thread ID; process ID is
        # written to the second parameter (None = don't receive it).
        thread_id = user32.GetWindowThreadProcessId(hwnd, None) if hwnd else 0

        with self._lock:
            self._captured_hwnd = hwnd if hwnd != 0 else None
            self._captured_thread_id = thread_id if thread_id != 0 else None

        if self._captured_hwnd is not None:
            logger.debug("Captured focus: hwnd=%d thread=%d", hwnd, thread_id)
        else:
            logger.debug("No foreground window to capture")
        return self._captured_hwnd

    def verify(self, expected_hwnd: Optional[int] = None) -> bool:
        """Verify that the foreground window is still the captured one.

        Parameters
        ----------
        expected_hwnd : int | None
            HWND to verify against. If None, uses the last captured handle.

        Returns
        -------
        bool
            True if focus matches; False if it changed or no capture exists.
        """
        with self._lock:
            target = expected_hwnd if expected_hwnd is not None else self._captured_hwnd

        if target is None:
            logger.warning("No captured focus to verify against")
            return False

        current = user32.GetForegroundWindow()
        if current == target:
            return True

        logger.warning(
            "Focus changed: expected hwnd=%d, current hwnd=%d — aborting insertion",
            target, current,
        )
        return False

    def restore(self, hwnd: Optional[int] = None) -> bool:
        """Bring the given window (or last captured) to the foreground.

        Parameters
        ----------
        hwnd : int | None
            Window handle to restore. If None, uses last captured handle.

        Returns
        -------
        bool
            True if the window was brought to foreground.
        """
        with self._lock:
            target = hwnd if hwnd is not None else self._captured_hwnd

        if target is None:
            return False

        try:
            # If minimized, restore first
            if user32.IsIconic(target):
                user32.ShowWindow(target, 9)  # SW_RESTORE
            user32.SetForegroundWindow(target)
            logger.debug("Restored focus to hwnd=%d", target)
            return True
        except Exception as exc:
            logger.warning("Failed to restore focus to hwnd=%d: %s", target, exc)
            return False

    def clear(self) -> None:
        """Clear the captured focus state."""
        with self._lock:
            self._captured_hwnd = None
            self._captured_thread_id = None


# Singleton instance.
focus_manager = FocusManager()
