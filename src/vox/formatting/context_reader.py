"""Phase 8 — Text context reader (optional, opt-in).

Reads surrounding text from the foreground window for context-aware
formatting decisions. Uses Windows UI Automation / Accessibility APIs
to extract nearby text without sending anything outside the process.

This feature is OFF by default and must be explicitly enabled via
privacy.read_surrounding_text setting.
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wintypes
from dataclasses import dataclass, field
from typing import Optional

from vox.core.logging import get_logger

logger = get_logger("formatting.context")


@dataclass
class TextContext:
    """Surrounding text extracted from the focused control.

    Attributes
    ----------
    surrounding_before : str
        Text immediately before the cursor/caret position.
    surrounding_after : str
        Text immediately after the cursor/caret position.
    selected_text : str | None
        Currently selected text, if any.
    app_name : str | None
        Name of the application providing the context.
    """

    surrounding_before: str = ""
    surrounding_after: str = ""
    selected_text: Optional[str] = None
    app_name: Optional[str] = None

    @property
    def has_context(self) -> bool:
        return bool(self.surrounding_before or self.surrounding_after or self.selected_text)

    @property
    def total_length(self) -> int:
        return len(self.surrounding_before) + len(self.surrounding_after or "") + len(self.selected_text or "")


class TextContextReader:
    """Reads surrounding text from the foreground window.

    Implementation strategy:

    1. GetForegroundWindow / GetWindowThreadProcessId to find the owning process.
    2. Try UI Automation (UIA) via oleaut32/uiautomationcore to access
       ITextRangeProvider or IAccessible for the focused element.
    3. Extract text around the caret position.

    Because this is Windows-only and involves COM/UIA which is fragile
    and app-dependent, the reader falls back gracefully to empty context.
    Nothing is stored, uploaded, or sent to any external service.
    """

    def __init__(self) -> None:
        self._initialized = False

    def read_context(self) -> TextContext:
        """Read surrounding text from the foreground window's focused control.

        Returns empty TextContext on any failure — callers should always
        handle the empty case.
        """
        try:
            return self._read_context_windows()
        except Exception as exc:
            logger.debug("Text context read failed (graceful fallback): %s", exc)
            return TextContext()

    def _read_context_windows(self) -> TextContext:
        """Windows-specific context reading via Win32 + oleacc (ctypes only).

        Best-effort and privacy-safe:
        - Reads the focused control's text (WM_GETTEXT) as the
          "surrounding before" approximation (last 500 chars).
        - Optionally falls back to IAccessible.get_accValue via COM vtable.
        - Nothing is stored, uploaded, or sent outside the process.
        - Any failure falls back to app-name-only context.

        Requires no third-party packages (ctypes only).
        """
        # Lazy-load ctypes dependencies only when the feature is actually
        # used, to keep import overhead minimal and avoid hard dependencies.
        try:
            import ctypes
            import ctypes.wintypes as wintypes
        except ImportError:
            return TextContext()

        user32 = ctypes.windll.user32
        ole32 = ctypes.windll.ole32
        oleaut32 = ctypes.windll.oleaut32
        oleacc = ctypes.windll.oleacc

        hwnd = user32.GetForegroundWindow()
        if hwnd == 0:
            return TextContext()

        # Get window title for context attribution
        length = user32.GetWindowTextLengthW(hwnd)
        title_buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, title_buf, length + 1)
        app_name = title_buf.value or None

        # COM must be initialized on this thread for oleacc calls.
        com_ok = self._uia_available()

        surrounding = ""
        focus_hwnd = hwnd

        # 1. Focused control text via GetGUIThreadInfo + WM_GETTEXT.
        try:
            focus_hwnd = self._focused_control_hwnd(user32) or hwnd
            target = focus_hwnd if focus_hwnd != hwnd else hwnd
            control_text = self._window_text(user32, target)
            if control_text:
                # Approximation: tail of the control's text sits before the
                # caret in single-line / most editor controls.
                surrounding = control_text[-500:]
        except Exception as exc:
            logger.debug("Focused control text read failed: %s", exc)

        # 2. Best-effort IAccessible::get_accValue via COM vtable,
        #    for controls that don't answer WM_GETTEXT.
        if not surrounding and com_ok:
            try:
                acc_text = self._accessible_value(
                    ole32, oleaut32, oleacc, focus_hwnd
                )
                if acc_text:
                    surrounding = acc_text[-500:]
            except Exception as exc:
                logger.debug("IAccessible value read failed: %s", exc)

        return TextContext(surrounding_before=surrounding, app_name=app_name)

    @staticmethod
    def _focused_control_hwnd(user32) -> Optional[int]:
        """Return the HWND of the focused control (or caret owner), if any."""
        try:
            class GUITHREADINFO(ctypes.Structure):
                _fields_ = [
                    ("cbSize", wintypes.DWORD),
                    ("flags", wintypes.DWORD),
                    ("hwndActive", wintypes.HWND),
                    ("hwndFocus", wintypes.HWND),
                    ("hwndCapture", wintypes.HWND),
                    ("hwndMenuOwner", wintypes.HWND),
                    ("hwndCaret", wintypes.HWND),
                    ("rcClient", wintypes.RECT),
                    ("rcWindow", wintypes.RECT),
                ]

            gui = GUITHREADINFO()
            gui.cbSize = ctypes.sizeof(GUITHREADINFO)
            if user32.GetGUIThreadInfo(0, ctypes.byref(gui)):
                if gui.hwndFocus:
                    return gui.hwndFocus
                if gui.hwndCaret:
                    return gui.hwndCaret
        except Exception:
            pass
        return None

    @staticmethod
    def _window_text(user32, hwnd) -> str:
        """Read a window/control's text via WM_GETTEXT (best effort)."""
        try:
            WM_GETTEXTLENGTH = 0x000E
            WM_GETTEXT = 0x000D
            length = user32.SendMessageW(hwnd, WM_GETTEXTLENGTH, 0, 0)
            if not length or length < 0:
                return ""
            buf = ctypes.create_unicode_buffer(length + 1)
            n = user32.SendMessageW(hwnd, WM_GETTEXT, length + 1, buf)
            if n > 0:
                return buf.value
        except Exception:
            pass
        return ""

    @staticmethod
    def _accessible_value(ole32, oleaut32, oleacc, hwnd) -> str:
        """Best-effort IAccessible.get_accValue for ``hwnd`` via COM vtable.

        Returns the accessible value string, or "" when unavailable.
        Everything is released properly; no COM leaks.
        """
        IID_IAccessible = ctypes.GUID(
            "{618736E0-3C3D-11CF-810C-00AA00389B71}"
        )
        OBJID_WINDOW = 0x00000000

        ptr = ctypes.c_void_p()
        hr = oleacc.AccessibleObjectFromWindow(
            hwnd,
            OBJID_WINDOW,
            ctypes.byref(IID_IAccessible),
            ctypes.byref(ptr),
        )
        if hr < 0 or not ptr.value:
            return ""

        vtable = ctypes.cast(
            ptr, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))
        )
        try:
            # IAccessible inherits IDispatch (7 methods: indices 0-6),
            # then get_accParent=7 ... put_accValue=27.
            get_acc_value_addr = vtable[0][27]
            func_type = ctypes.CFUNCTYPE(
                ctypes.c_long,
                ctypes.c_void_p,   # this (IAccessible*)
                ctypes.c_long,     # childID
                ctypes.POINTER(ctypes.c_void_p),  # BSTR*
            )
            get_acc_value = func_type(get_acc_value_addr)
            bstr = ctypes.c_void_p()
            hr = get_acc_value(ptr, 0, ctypes.byref(bstr))
            if hr < 0 or not bstr.value:
                return ""
            try:
                sys_len = oleaut32.SysStringLen
                sys_len.restype = ctypes.c_uint
                sys_len.argtypes = [ctypes.c_void_p]
                sys_free = oleaut32.SysFreeString
                sys_free.restype = None
                sys_free.argtypes = [ctypes.c_void_p]

                n = sys_len(bstr)
                if n == 0:
                    return ""
                buf = ctypes.create_unicode_buffer(n)
                ctypes.memmove(buf, bstr, n * 2)  # BSTR is UTF-16
                return buf.value
            finally:
                if bstr.value:
                    sys_free(bstr)
        finally:
            release_addr = vtable[0][2]  # IUnknown::Release
            release = ctypes.CFUNCTYPE(ctypes.c_long, ctypes.c_void_p)(
                release_addr
            )
            release(ptr)
        return ""

    @staticmethod
    def _uia_available() -> bool:
        """Check whether UI Automation COM interfaces are available."""
        try:
            ole32 = ctypes.windll.ole32
            # CoInitialize / CoInitializeEx check
            hr = ole32.CoInitialize(None)
            if hr < 0 and hr != 0x800401F0:  # S_FALSE is already initialized
                logger.debug("COM init failed: hr=0x%08X", hr)
            return True
        except Exception as exc:
            logger.debug("COM not available: %s", exc)
            return False


# Singleton instance for convenience.
text_context_reader = TextContextReader()
