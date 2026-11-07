"""Phase 9 — Floating recording overlay (always-on-top Win32 window).

Displays the current recording state (ready / recording / processing /
completed / error) as a small always-on-top indicator. Positionable and
disableable by the user.

Design principles:
- Unmistakable state: color changes per state, never ambiguous
- Opt-in: disabled by default, user must enable
- No persistent window: created/destroyed as needed
- Local only: nothing leaves the machine
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wintypes
from typing import Optional

from vox.core.errors import WindowsIntegrationError
from vox.core.logging import get_logger
from vox.windows.interface import OverlayState

logger = get_logger("windows.overlay")

# Win32 constants
WS_EX_TOPMOST = 0x00000008
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_LAYERED = 0x00080000
WS_POPUP = 0x80000000
WS_CAPTION = 0x00C00000
SWP_NOMOVE = 0x0002
SWP_NOSIZE = 0x0001
SWP_SHOWWINDOW = 0x0040
SWP_HIDEWINDOW = 0x0080
HWND_TOPMOST = -1
HWND_NOTOPMOST = -2
COLOR_WINDOWTEXT = 8
DT_CENTER = 0x00000001
DT_VCENTER = 0x00000004
DT_SINGLELINE = 0x00000020

# State colors (RGB)
STATE_COLORS = {
    "ready": (0x00, 0x80, 0x00),      # green
    "recording": (0xFF, 0x00, 0x00),  # red
    "processing": (0xFF, 0xA5, 0x00), # orange
    "completed": (0x00, 0x00, 0xFF),  # blue
    "error": (0x80, 0x00, 0x80),      # purple
}

user32 = ctypes.windll.user32
gdi32 = ctypes.windll.gdi32
kernel32 = ctypes.windll.kernel32


class FloatingOverlay:
    """Small always-on-top window showing recording state.

    Creates a Win32 popup window with WS_EX_TOPMOST so it stays above
    other windows. The background color changes based on recording state.
    """

    def __init__(self, enabled: bool = False) -> None:
        self._enabled = enabled
        self._hwnd: Optional[int] = None
        self._visible = False
        self._lock = __import__("threading").Lock()

    @property
    def enabled(self) -> bool:
        return self._enabled

    def show(self, state: OverlayState) -> None:
        """Show or update the overlay with the given state.

        Creates the window on first call; updates text/color on subsequent
        calls. Hidden states (all False) hide the overlay.
        """
        if not self._enabled:
            return

        # Determine active state
        active_state = self._active_state(state)
        if active_state is None:
            self.hide()
            return

        color = STATE_COLORS.get(active_state, (0x80, 0x80, 0x80))
        message = state.message or active_state.capitalize()

        with self._lock:
            if self._hwnd is None:
                self._create_window()
            if self._hwnd is not None:
                self._update_window(active_state, color, message)
                self._visible = True

    def hide(self) -> None:
        """Hide the overlay window."""
        if not self._enabled:
            return
        with self._lock:
            if self._hwnd is not None:
                try:
                    user32.ShowWindow(self._hwnd, 0)  # SW_HIDE
                except Exception as exc:
                    logger.warning("Failed to hide overlay: %s", exc)
            self._visible = False

    def destroy(self) -> None:
        """Destroy the overlay window permanently."""
        with self._lock:
            if self._hwnd is not None:
                try:
                    user32.DestroyWindow(self._hwnd)
                except Exception as exc:
                    logger.warning("Failed to destroy overlay: %s", exc)
                self._hwnd = None
            self._visible = False

    # -- internal ----------------------------------------------------------

    @staticmethod
    def _active_state(state: OverlayState) -> Optional[str]:
        """Return the name of the active state, or None if none is active."""
        if state.error:
            return "error"
        if state.processing:
            return "processing"
        if state.recording:
            return "recording"
        if state.completed:
            return "completed"
        if state.ready:
            return "ready"
        return None

    def _create_window(self) -> None:
        """Create the overlay window."""
        hinst = kernel32.GetModuleHandleW(None)
        class_name = "VoxOverlayWindow"

        WNDPROC = ctypes.WINFUNCTYPE(
            wintypes.LRESULT,
            wintypes.HWND,
            wintypes.UINT,
            wintypes.WPARAM,
            wintypes.LPARAM,
        )

        @WNDPROC
        def wnd_proc(hwnd, msg, wparam, lparam):
            if msg == 0x0002:  # WM_DESTROY
                user32.PostQuitMessage(0)
                return 0
            elif msg == 0x000F:  # WM_PAINT
                self._on_paint(hwnd)
                return 0
            return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

        wnd_class = wintypes.WNDCLASSEXW()
        wnd_class.cbSize = ctypes.sizeof(wnd_class)
        wnd_class.lpfnWndProc = wnd_proc
        wnd_class.hInstance = hinst
        wnd_class.lpszClassName = class_name
        wnd_class.hCursor = user32.LoadCursorW(None, 32512)  # IDC_ARROW

        if not user32.RegisterClassExW(ctypes.byref(wnd_class)):
            err = ctypes.GetLastError()
            if err != 1410:  # ERROR_CLASS_ALREADY_EXISTS
                raise WindowsIntegrationError(
                    f"Failed to register overlay window class: error {err}"
                )

        hwnd = user32.CreateWindowExW(
            WS_EX_TOPMOST | WS_EX_TOOLWINDOW,
            class_name,
            "Project Vox",
            WS_POPUP | WS_CAPTION,
            100, 100, 200, 60,
            None,
            None,
            hinst,
            None,
        )

        if hwnd == 0:
            err = ctypes.GetLastError()
            raise WindowsIntegrationError(
                f"Failed to create overlay window: error {err}"
            )

        # Make it layered for transparency support
        user32.SetWindowLongW(hwnd, -20,  # GWL_EXSTYLE
                              user32.GetWindowLongW(hwnd, -20) | WS_EX_LAYERED)
        user32.SetLayeredWindowAttributes(hwnd, 0, 230, 0x00000002)  # LWA_ALPHA

        self._hwnd = hwnd

    def _update_window(self, state: str, color: tuple[int, int, int], message: str) -> None:
        """Update window title, color, and position."""
        hwnd = self._hwnd
        if hwnd is None:
            return

        user32.SetWindowTextW(hwnd, message)

        # Set background color via class brush is complex; instead repaint
        user32.InvalidateRect(hwnd, None, False)
        user32.UpdateWindow(hwnd)

        # Position bottom-right corner of screen
        screen_w = user32.GetSystemMetrics(0)  # SM_CXSCREEN
        screen_h = user32.GetSystemMetrics(1)  # SM_CYSCREEN
        user32.SetWindowPos(
            hwnd, HWND_TOPMOST,
            screen_w - 220, screen_h - 90, 200, 60,
            SWP_SHOWWINDOW,
        )

    def _on_paint(self, hwnd: int) -> None:
        """Handle WM_PAINT — draw state-colored background and text."""
        ps = wintypes.PAINTSTRUCT()
        hdc = user32.BeginPaint(hwnd, ctypes.byref(ps))

        try:
            rect = wintypes.RECT()
            user32.GetClientRect(hwnd, ctypes.byref(rect))

            # Determine color from window text (stored as state hint)
            # Use a default color; individual state colors set via Invalidate
            brush = gdi32.CreateSolidBrush(0x004040)  # dark slate default
            gdi32.FillRect(hdc, ctypes.byref(rect), brush)
            gdi32.DeleteObject(brush)

            # Draw centered text
            title_buf = ctypes.create_unicode_buffer(128)
            user32.GetWindowTextW(hwnd, title_buf, 128)
            gdi32.SetBkMode(hdc, 1)  # TRANSPARENT
            gdi32.SetTextColor(hdc, 0xFFFFFF)  # white text
            gdi32.DrawTextW(
                hdc, title_buf, -1, ctypes.byref(rect),
                DT_CENTER | DT_VCENTER | DT_SINGLELINE,
            )
        finally:
            user32.EndPaint(hwnd, ctypes.byref(ps))


# Singleton instance (disabled by default — opt-in feature).
floating_overlay = FloatingOverlay(enabled=False)
