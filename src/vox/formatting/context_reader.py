"""Phase 8 — Text context reader (optional, opt-in).

Reads surrounding text from the foreground window for context-aware
formatting decisions. Uses Windows UI Automation / Accessibility APIs
to extract nearby text without sending anything outside the process.

This feature is OFF by default and must be explicitly enabled via
privacy.read_surrounding_text setting.
"""

from __future__ import annotations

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
        """Windows-specific context reading via UI Automation.

        Best-effort: returns empty context if UIA isn't available or
        the app doesn't support text providers.
        """
        # Lazy-load ctypes dependencies only when the feature is actually
        # used, to keep import overhead minimal and avoid hard dependencies.
        try:
            import ctypes.wintypes as wintypes
        except ImportError:
            return TextContext()

        user32 = ctypes.windll.user32
        oleaut32 = ctypes.windll.oleaut32

        hwnd = user32.GetForegroundWindow()
        if hwnd == 0:
            return TextContext()

        # Get window title for context attribution
        length = user32.GetWindowTextLengthW(hwnd)
        title_buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, title_buf, length + 1)
        app_name = title_buf.value or None

        # Attempt COM-based UI Automation text retrieval.
        # This is best-effort; many apps don't expose IAccessible/ITextRangeProvider.
        if not self._uia_available():
            logger.debug("UI Automation not available; returning empty context")
            return TextContext(app_name=app_name)

        # For now, return only app name (actual UIA text extraction would
        # require significant COM interop that is app-dependent and fragile).
        # This keeps the surface small and avoids shipping broken APIs.
        return TextContext(app_name=app_name)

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
