"""Phase 9 — Windows integration manager.

Implements the ``WindowsIntegration`` protocol by composing the global
hotkey manager, floating overlay, text inserter, and focus manager into a
single subsystem that ``VoxApp`` can own.

All features are opt-in and disabled by default. Nothing records keys,
monitors the clipboard continuously, or sends data outside the process.
"""

from __future__ import annotations

import ctypes
from typing import Callable, Optional

from vox.core.errors import WindowsIntegrationError
from vox.core.logging import get_logger
from vox.windows.focus import focus_manager
from vox.windows.hotkey import (
    GlobalHotkeyManager,
    PushToTalkMonitor,
    global_hotkey_manager,
    parse_key_combo,
)
from vox.windows.insertion import text_inserter
from vox.windows.interface import OverlayState, WindowsIntegration
from vox.windows.overlay import floating_overlay

logger = get_logger("windows.manager")


class WindowsIntegrationManager(WindowsIntegration):
    """Concrete implementation of the WindowsIntegration protocol.

    Composes:
    - GlobalHotkeyManager: register/unregister system-wide hotkeys
    - FloatingOverlay: always-on-top recording state indicator
    - TextInserter: clipboard/SendInput text insertion
    - FocusManager: capture/verify/restore foreground window focus

    Parameters
    ----------
    enabled : bool
        Master switch for all Windows integration features.
    hotkey_enabled : bool
        Whether global hotkey registration is active.
    overlay_enabled : bool
        Whether the floating overlay is shown.
    insertion_enabled : bool
        Whether text insertion into other apps is permitted.
    """

    def __init__(
        self,
        enabled: bool = False,
        hotkey_enabled: bool = False,
        overlay_enabled: bool = False,
        insertion_enabled: bool = False,
    ) -> None:
        self._enabled = enabled
        self._hotkey_manager = global_hotkey_manager
        self._overlay = floating_overlay
        self._inserter = text_inserter
        self._focus = focus_manager
        self._registered_ids: list[int] = []
        self._dictation_callback: Optional[Callable[[], None]] = None
        self._push_to_talk_monitor: Optional[PushToTalkMonitor] = None

        # Apply per-feature overrides only if master enabled
        if self._enabled:
            self._hotkey_manager._enabled = hotkey_enabled
            self._overlay._enabled = overlay_enabled
            self._inserter._lock  # access to ensure initialized
            self._focus._lock

    # -- WindowsIntegration protocol ---------------------------------------

    def register_hotkey(self, key_combo: str, callback) -> int:
        """Register a global hotkey. Returns a hotkey id (>=1) or -1."""
        if not self._enabled:
            logger.debug("Windows integration disabled — hotkey not registered")
            return -1

        try:
            hotkey_id = self._hotkey_manager.register_hotkey(key_combo, callback)
        except Exception as exc:
            logger.error("Failed to register hotkey %s: %s", key_combo, exc)
            return -1

        if hotkey_id >= 0:
            self._registered_ids.append(hotkey_id)
        return hotkey_id

    def unregister_hotkey(self, hotkey_id: int) -> None:
        """Unregister a previously registered hotkey."""
        try:
            self._hotkey_manager.unregister_hotkey(hotkey_id)
        except Exception as exc:
            logger.warning("Failed to unregister hotkey id=%d: %s", hotkey_id, exc)
        if hotkey_id in self._registered_ids:
            self._registered_ids.remove(hotkey_id)

    def show_overlay(self, state: OverlayState) -> None:
        """Update the floating recording indicator."""
        if not self._enabled:
            return
        try:
            self._overlay.show(state)
        except Exception as exc:
            logger.warning("Failed to show overlay: %s", exc)

    def hide_overlay(self) -> None:
        """Hide the floating overlay."""
        if not self._enabled:
            return
        try:
            self._overlay.hide()
        except Exception as exc:
            logger.warning("Failed to hide overlay: %s", exc)

    def insert_text(self, text: str) -> None:
        """Insert text into the currently focused Windows text field.

        Verifies focus has not changed before inserting. Aborts insertion
        if focus verification fails (focus preservation).
        """
        if not self._enabled:
            logger.debug("Windows integration disabled — text not inserted")
            return

        # Verify focus hasn't changed since capture
        if not self._focus.verify():
            raise WindowsIntegrationError(
                "Focus changed since dictation start — "
                "text insertion aborted to prevent sending text to wrong app"
            )

        try:
            self._inserter.insert(text)
            logger.debug("Inserted %d characters into foreground window", len(text))
        except Exception as exc:
            logger.error("Text insertion failed: %s", exc)
            raise WindowsIntegrationError(f"Text insertion failed: {exc}") from exc

    def get_foreground_app(self) -> str:
        """Return the identity of the foreground application (opt-in context)."""
        if not self._enabled:
            return ""
        try:
            hwnd = self._focus.capture()
            if hwnd is None:
                return ""
            length = ctypes.windll.user32.GetWindowTextLengthW(hwnd)
            if length == 0:
                return ""
            buf = ctypes.create_unicode_buffer(length + 1)
            ctypes.windll.user32.GetWindowTextW(hwnd, buf, length + 1)
            return buf.value
        except Exception as exc:
            logger.warning("Failed to get foreground app: %s", exc)
            return ""

    # -- lifecycle ----------------------------------------------------------

    def start(self) -> None:
        """Start the hotkey message pump and overlay subsystem."""
        if not self._enabled:
            logger.debug("Windows integration disabled — not starting")
            return
        try:
            self._hotkey_manager.start()
            logger.info("Windows integration started")
        except Exception as exc:
            logger.error("Failed to start Windows integration: %s", exc)
            raise WindowsIntegrationError(f"Failed to start Windows integration: {exc}") from exc

    def stop(self) -> None:
        """Stop all Windows integration subsystems."""
        try:
            self._hotkey_manager.stop()
        except Exception as exc:
            logger.warning("Error stopping hotkey manager: %s", exc)
        try:
            self._overlay.destroy()
        except Exception as exc:
            logger.warning("Error destroying overlay: %s", exc)
        self._registered_ids.clear()
        self._focus.clear()
        logger.info("Windows integration stopped")

    def capture_focus(self) -> Optional[int]:
        """Capture the foreground window before dictation begins."""
        return self._focus.capture()

    def verify_focus(self) -> bool:
        """Verify focus is still on the captured window."""
        return self._focus.verify()

    def restore_focus(self) -> bool:
        """Restore focus to the captured window after insertion."""
        return self._focus.restore()

    # -- push-to-talk ---------------------------------------------------------

    def start_push_to_talk(
        self,
        key_combo: str,
        on_start: Callable[[], None],
        on_stop: Callable[[], None],
    ) -> None:
        """Start push-to-talk monitoring for ``key_combo``.

        Holding the key combination starts dictation (via ``on_start``);
        releasing it stops dictation (via ``on_stop``). Uses ``GetAsyncKeyState``
        polling rather than RegisterHotKey so both press and release edges are
        detected — no keylogging, only the registered combo is polled.

        Parameters
        ----------
        key_combo : str
            Key combination like ``"ctrl+shift+v"``.
        on_start : callable
            Called when all keys in the combo are pressed (start recording).
        on_stop : callable
            Called when any key in the combo is released (stop recording).
        """
        if not self._enabled:
            logger.debug("Windows integration disabled — push-to-talk not started")
            return
        if self._push_to_talk_monitor is not None:
            self.stop_push_to_talk()
        try:
            self._push_to_talk_monitor = PushToTalkMonitor(
                key_combo=key_combo,
                on_press=on_start,
                on_release=on_stop,
            )
            self._push_to_talk_monitor.start()
            logger.info("Push-to-talk started for combo=%s", key_combo)
        except ValueError as exc:
            logger.error("Invalid push-to-talk combo %s: %s", key_combo, exc)
            self._push_to_talk_monitor = None

    def stop_push_to_talk(self) -> None:
        """Stop the push-to-talk monitor if running."""
        if self._push_to_talk_monitor is not None:
            self._push_to_talk_monitor.stop()
            self._push_to_talk_monitor = None
            logger.info("Push-to-talk stopped")

    @property
    def push_to_talk_active(self) -> bool:
        """True if the push-to-talk key is currently held down."""
        if self._push_to_talk_monitor is None:
            return False
        return self._push_to_talk_monitor.is_pressed

    # -- toggle dictation -----------------------------------------------------

    def register_dictation_toggle(self, key_combo: str, callback: Callable[[], None]) -> int:
        """Register a toggle dictation hotkey.

        Pressing the key combination toggles recording on/off. Distinct from
        push-to-talk which records only while the key is held.

        Returns the hotkey id, or -1 if registration failed.
        """
        return self.register_hotkey(key_combo, callback)

    # -- snippets -------------------------------------------------------------

    def insert_snippet(self, text: str) -> None:
        """Insert a snippet of text into the currently focused window.

        Verifies focus before inserting, consistent with ``insert_text``.
        """
        self.insert_text(text)



# Singleton instance (disabled by default — opt-in feature).
windows_integration = WindowsIntegrationManager(enabled=False)
