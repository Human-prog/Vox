"""Stable text insertion for Phase 11 real-time dictation.

Tracks what has been inserted into the target application and handles
partial→final transitions without flickering:

- Partial transcripts: only the *delta* (new text since last insert) is sent.
  Backspace is used to remove the previous partial text before inserting the
  updated partial, so the user sees smooth, in-place updates.
- Final transcripts: the partial text is replaced with the final (corrected)
  text, then committed — no further changes to that segment.

Focus is verified before every insertion (Phase 9 pattern). Nothing is
inserted if the foreground window has changed since dictation started.
"""

from __future__ import annotations

import threading
from typing import Callable, Optional

from vox.core.errors import WindowsIntegrationError
from vox.core.logging import get_logger
from vox.windows.manager import windows_integration

logger = get_logger("dictation.insertion")


class StableTextInserter:
    """Inserts dictation text into Windows applications with stable updates.

    Maintains a per-segment insertion buffer so partial transcripts can be
    updated in place and final transcripts replace them cleanly.

    Parameters
    ----------
    windows_integration : WindowsIntegrationManager | None
        The Windows integration subsystem for focus verification and text
        insertion. Defaults to the module singleton.
    enabled : bool
        Whether insertion is active (opt-in, disabled by default).
    """

    def __init__(
        self,
        windows_integration=None,
        enabled: bool = False,
    ) -> None:
        self._wi = windows_integration or windows_integration
        self._enabled = enabled
        self._lock = threading.Lock()

        # Per-segment state
        self._inserted_text: str = ""  # what is currently on screen
        self._segment_active: bool = False
        self._captured_hwnd: Optional[int] = None

        # Callbacks
        self._on_insert: Optional[Callable[[str], None]] = None

    # -- configuration -----------------------------------------------------

    @property
    def enabled(self) -> bool:
        return self._enabled

    @enabled.setter
    def enabled(self, value: bool) -> None:
        self._enabled = bool(value)

    def set_on_insert(self, callback: Optional[Callable[[str], None]]) -> None:
        """Set a callback fired after every successful text insertion."""
        self._on_insert = callback

    # -- segment lifecycle --------------------------------------------------

    def begin_segment(self) -> None:
        """Start a new dictation segment. Resets insertion state."""
        with self._lock:
            self._inserted_text = ""
            self._segment_active = True
            # Capture focus before dictation begins
            try:
                self._captured_hwnd = self._wi.capture_focus()
            except Exception as exc:  # pragma: no cover - defensive
                logger.warning("Failed to capture focus: %s", exc)
                self._captured_hwnd = None
        logger.debug("Insertion segment begun")

    def end_segment(self) -> None:
        """End the current segment. Clears pending insertion state."""
        with self._lock:
            self._segment_active = False
            self._inserted_text = ""
            self._captured_hwnd = None
        logger.debug("Insertion segment ended")

    def is_segment_active(self) -> bool:
        with self._lock:
            return self._segment_active

    # -- insertion ----------------------------------------------------------

    def insert_partial(self, text: str) -> None:
        """Insert or update a partial transcript in place.

        If ``text`` extends the current inserted text, only the delta is
        appended. If ``text`` differs earlier (ASR correction), the entire
        inserted text is removed via backspace and the new text is inserted.

        Nothing is inserted if Windows integration is disabled or focus
        verification fails.
        """
        if not self._enabled or not text:
            return
        if not self._segment_active:
            logger.debug("Insertion attempted with no active segment — ignored")
            return

        with self._lock:
            current = self._inserted_text

            # Determine if text is an extension of current or a replacement
            if text.startswith(current):
                # Pure extension — append only the delta
                delta = text[len(current):]
                if not delta:
                    return
                self._do_insert(delta, replace=False)
                self._inserted_text = text
            else:
                # Divergence — remove current, insert new text in full
                self._do_insert(text, replace=True)
                self._inserted_text = text

    def insert_final(self, text: str) -> None:
        """Insert a finalized transcript, replacing any partial on screen.

        Removes the current inserted text (if any) via backspace, then inserts
        ``text`` in full. After this call, the segment's inserted text equals
        ``text``.
        """
        if not self._enabled or not text:
            return
        if not self._segment_active:
            logger.debug("Final insertion attempted with no active segment — ignored")
            return

        with self._lock:
            current = self._inserted_text
            if current == text:
                # Already on screen — nothing to do
                return
            self._do_insert(text, replace=True)
            self._inserted_text = text

    def cancel_segment(self) -> None:
        """Cancel the current segment: remove all inserted text."""
        if not self._enabled:
            return
        with self._lock:
            current = self._inserted_text
            self._segment_active = False
            if current:
                # Backspace everything while self._inserted_text still holds
                # the old text — _do_insert reads it to compute backspace count.
                self._do_insert("", replace=True)
            self._inserted_text = ""
        logger.debug("Insertion segment cancelled")

    def replace_inserted(self, text: str) -> None:
        """Replace whatever is currently on screen with ``text``.

        Used for undoing corrections after a dictation segment has ended:
        backspaces the current inserted text and inserts ``text`` in full.
        No active segment is required. Focus is verified before any edit —
        nothing happens if Windows integration is disabled or focus
        verification fails.
        """
        if not self._enabled:
            return
        with self._lock:
            current = self._inserted_text
            self._segment_active = False
            if current == text:
                # Already on screen — nothing to do
                return
            self._do_insert(text, replace=True)
            self._inserted_text = text
        logger.debug("Insertion replaced via replace_inserted")

    # -- internals ----------------------------------------------------------

    def _do_insert(self, text: str, replace: bool) -> None:
        """Perform the actual text insertion with focus verification.

        If ``replace`` is true, sends backspaces to remove the current text
        before inserting ``text``.
        """
        # Verify focus hasn't changed since segment began
        try:
            if not self._wi.verify_focus():
                raise WindowsIntegrationError(
                    "Focus changed since dictation start — "
                    "text insertion aborted to prevent sending text to wrong app"
                )
        except WindowsIntegrationError:
            logger.warning("Focus verification failed — insertion aborted")
            raise

        try:
            if replace:
                # Backspace to remove existing text, then insert new text
                if self._inserted_text:
                    self._wi.insert_text("\b" * len(self._inserted_text))
                self._wi.insert_text(text)
            else:
                self._wi.insert_text(text)
        except WindowsIntegrationError:
            raise
        except Exception as exc:
            logger.error("Text insertion failed: %s", exc)
            raise WindowsIntegrationError(f"Text insertion failed: {exc}") from exc

        if self._on_insert:
            try:
                self._on_insert(text)
            except Exception as exc:  # pragma: no cover - defensive
                logger.warning("Insert callback raised: %s", exc)
