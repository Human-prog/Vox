"""Phase 9 — Text insertion into Windows text fields.

Supports two insertion approaches per the Windows integration design doc:

1. **Clipboard + Ctrl+V** (primary): save current clipboard, set text to
   clipboard, activate foreground window, send Ctrl+V via SendInput,
   restore original clipboard after a brief delay. Handles Unicode
   naturally and works in most TSF-aware and classic edit controls.

2. **SendInput Unicode** (fallback): sends characters directly via
   SendInput with KEYEVENTF_UNICODE. No clipboard disturbance, but
   slower and can be blocked by UIPI into elevated windows.

Neither approach records or monitors the clipboard continuously — the
clipboard is only touched during an explicit insertion, and the original
contents are always restored.
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wintypes
import time
from typing import Optional

from vox.core.errors import WindowsIntegrationError
from vox.core.logging import get_logger

logger = get_logger("windows.insertion")

# Win32 constants
CF_UNICODETEXT = 13
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_UNICODE = 0x0004
VK_CONTROL = 0x11
VK_V = 0x56

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32


class TextInserter:
    """Inserts text into the currently focused Windows text field.

    Parameters
    ----------
    use_clipboard : bool
        Try clipboard-based insertion first (default True).
    restore_delay_s : float
        Seconds to wait before restoring the original clipboard.
    """

    def __init__(self, use_clipboard: bool = True, restore_delay_s: float = 0.3) -> None:
        self._use_clipboard = use_clipboard
        self._restore_delay_s = restore_delay_s
        self._lock = __import__("threading").Lock()

    def insert(self, text: str) -> None:
        """Insert ``text`` into the foreground text field.

        Raises ``WindowsIntegrationError`` if all insertion methods fail.
        """
        if not text:
            return

        last_error: Optional[Exception] = None

        # Try clipboard-based insertion first
        if self._use_clipboard:
            try:
                self._insert_via_clipboard(text)
                return
            except Exception as exc:
                last_error = exc
                logger.warning("Clipboard insertion failed: %s", exc)

        # Fallback: SendInput Unicode
        try:
            self._insert_via_sendinput(text)
            return
        except Exception as exc:
            last_error = exc
            logger.warning("SendInput insertion failed: %s", exc)

        raise WindowsIntegrationError(
            f"Text insertion failed: {last_error}"
        ) from last_error

    # -- clipboard approach -----------------------------------------------

    def _insert_via_clipboard(self, text: str) -> None:
        """Insert text via clipboard + Ctrl+V simulation."""
        old_clipboard: Optional[str] = None

        try:
            # Save current clipboard contents
            old_clipboard = self._get_clipboard_text()

            # Set new clipboard contents
            self._set_clipboard_text(text)

            # Small delay to let the clipboard update propagate
            time.sleep(0.05)

            # Activate the foreground window so it receives the paste
            hwnd = user32.GetForegroundWindow()
            if hwnd != 0:
                user32.SetForegroundWindow(hwnd)
                time.sleep(0.05)

            # Send Ctrl+V
            self._send_ctrl_v()

            # Wait for the paste to complete
            time.sleep(self._restore_delay_s)

        finally:
            # Always restore the original clipboard
            if old_clipboard is not None:
                try:
                    self._set_clipboard_text(old_clipboard)
                except Exception as exc:
                    logger.warning("Failed to restore clipboard: %s", exc)

    def _get_clipboard_text(self) -> Optional[str]:
        """Read current clipboard text, or None if empty/unavailable."""
        if not user32.OpenClipboard(None):
            return None
        try:
            handle = user32.GetClipboardData(CF_UNICODETEXT)
            if handle == 0:
                return None
            # Lock the global memory handle and read the string
            locked = kernel32.GlobalLock(handle)
            if locked == 0:
                return None
            try:
                # Determine length
                size = kernel32.GlobalSize(handle)
                buf = ctypes.create_unicode_buffer(size // 2)
                ctypes.memmove(buf, locked, min(size, ctypes.sizeof(buf)))
                return buf.value
            finally:
                kernel32.GlobalUnlock(handle)
        finally:
            user32.CloseClipboard()

    def _set_clipboard_text(self, text: str) -> None:
        """Replace clipboard contents with ``text`` (Unicode)."""
        if not user32.OpenClipboard(None):
            raise WindowsIntegrationError("Cannot open clipboard")
        try:
            user32.EmptyClipboard()
            # Allocate global memory for the text
            byte_count = (len(text) + 1) * 2  # UTF-16LE + null terminator
            handle = kernel32.GlobalAlloc(0x0002, byte_count)  # GMEM_MOVEABLE
            if handle == 0:
                raise WindowsIntegrationError("Cannot allocate clipboard memory")
            locked = kernel32.GlobalLock(handle)
            if locked == 0:
                kernel32.GlobalFree(handle)
                raise WindowsIntegrationError("Cannot lock clipboard memory")
            try:
                ctypes.memmove(locked, text, byte_count - 2)  # copy chars (not null)
                ctypes.memset(locked + len(text) * 2, 0, 2)  # null terminator
            finally:
                kernel32.GlobalUnlock(handle)
            if user32.SetClipboardData(CF_UNICODETEXT, handle) == 0:
                kernel32.GlobalFree(handle)
                raise WindowsIntegrationError("Cannot set clipboard data")
            # Ownership transfers to clipboard; do not free handle
        finally:
            user32.CloseClipboard()

    def _send_ctrl_v(self) -> None:
        """Simulate pressing Ctrl+V via SendInput."""
        inputs = (wintypes.INPUT * 4)()

        # Ctrl down
        inputs[0].type = 1  # INPUT_KEYBOARD
        inputs[0].ki.wVk = VK_CONTROL
        inputs[0].ki.dwFlags = 0

        # V down
        inputs[1].type = 1
        inputs[1].ki.wVk = VK_V
        inputs[1].ki.dwFlags = 0

        # V up
        inputs[2].type = 1
        inputs[2].ki.wVk = VK_V
        inputs[2].ki.dwFlags = KEYEVENTF_KEYUP

        # Ctrl up
        inputs[3].type = 1
        inputs[3].ki.wVk = VK_CONTROL
        inputs[3].ki.dwFlags = KEYEVENTF_KEYUP

        sent = user32.SendInput(4, ctypes.byref(inputs), ctypes.sizeof(wintypes.INPUT))
        if sent != 4:
            logger.warning("SendInput sent %d of 4 events", sent)

    # -- SendInput Unicode fallback --------------------------------------

    def _insert_via_sendinput(self, text: str) -> None:
        """Insert text character-by-character via SendInput Unicode."""
        # Convert text to UTF-16 code units
        for ch in text:
            vk = ord(ch)
            if vk > 0xFFFF:
                # Surrogate pair — send as two Unicode keystrokes
                high = 0xD800 + ((vk - 0x10000) >> 10)
                low = 0xDC00 + ((vk - 0x10000) & 0x3FF)
                self._send_unicode_key(high)
                self._send_unicode_key(low)
            else:
                self._send_unicode_key(vk)

    def _send_unicode_key(self, char_code: int) -> None:
        """Send a single Unicode character via SendInput."""
        inputs = (wintypes.INPUT * 2)()

        # Key down
        inputs[0].type = 1  # INPUT_KEYBOARD
        inputs[0].ki.wVk = 0
        inputs[0].ki.wScan = char_code
        inputs[0].ki.dwFlags = KEYEVENTF_UNICODE
        inputs[0].ki.time = 0
        inputs[0].ki.dwExtraInfo = 0

        # Key up
        inputs[1].type = 1
        inputs[1].ki.wVk = 0
        inputs[1].ki.wScan = char_code
        inputs[1].ki.dwFlags = KEYEVENTF_UNICODE | KEYEVENTF_KEYUP
        inputs[1].ki.time = 0
        inputs[1].ki.dwExtraInfo = 0

        sent = user32.SendInput(2, ctypes.byref(inputs), ctypes.sizeof(wintypes.INPUT))
        if sent != 2:
            logger.warning("SendInput unicode sent %d of 2 events", sent)


# Singleton instance.
text_inserter = TextInserter()
