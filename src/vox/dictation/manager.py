"""DictationManager — high-level orchestrator for Phase 11 real-time dictation.

Combines:
- StreamingDictationEngine: audio + VAD + ASR pipeline
- CorrectionPipeline + CorrectionEngineImpl: deterministic correction
  (Phase 5/10 modes) with Phase 12 review/undo history
- ContextualFormatter: application-aware formatting (Phase 8)
- StableTextInserter: stable partial→final text insertion
- WindowsIntegrationManager: focus verification, text insertion, overlay

All features are opt-in and disabled by default.

Phase 12 — correction review / undo / reversal:
Every final transcript is corrected through CorrectionEngineImpl, which
records each correction in the local correction history. Corrections can
be reviewed (``review_corrections``), inspected
(``get_correction``/``get_applied_corrections``), and reversed
(``undo_correction``) — reversal restores the original dictated text in
the target application via StableTextInserter.replace_inserted.

Phase 8 — application-aware formatting:
When formatting is enabled, corrected text is passed through
ContextualFormatter before insertion. The formatter detects the foreground
application (when app detection is enabled) and applies the matching
built-in profile (chat / dev / office / system / browsers / plain), with
optional surrounding-text context nudges.
"""

from __future__ import annotations

import threading
from typing import Callable, Optional

from vox.core.config import TranscriptionConfig, TranscriptionMode
from vox.core.errors import WindowsIntegrationError
from vox.core.logging import get_logger
from vox.correction.engine import CorrectionEngineImpl
from vox.correction.history import CorrectionHistoryManager, CorrectionRecord
from vox.correction.layers import CorrectionPipeline
from vox.dictation.insertion import StableTextInserter
from vox.dictation.streaming import (
    FinalTranscript,
    PartialTranscript,
    StreamingDictationEngine,
)
from vox.formatting.context_reader import text_context_reader
from vox.formatting.formatter import ContextualFormatter
from vox.windows.manager import WindowsIntegrationManager, windows_integration

logger = get_logger("dictation.manager")


class DictationManager:
    """High-level controller for real-time streaming dictation.

    Lifecycle::

        mgr = DictationManager()
        mgr.load_model("tiny.int8")
        mgr.start()
        # ... dictation runs, text is inserted into target app ...
        mgr.stop()

    Modes (from Phase 10 TranscriptionMode):
    - VERBATIM: raw ASR output, no corrections
    - CLEAN: deterministic correction layers (default)
    - PROFESSIONAL: full pipeline with punctuation/capitalization
    """

    def __init__(
        self,
        config: Optional[TranscriptionConfig] = None,
        windows_integration: Optional[WindowsIntegrationManager] = None,
        enabled: bool = False,
        # Phase 12 — correction review / undo
        history_enabled: bool = True,
        # Phase 8 — application-aware formatting
        formatting_enabled: bool = False,
        app_detection_enabled: bool = False,
        surrounding_text_enabled: bool = False,
        auto_apply_formatting: bool = False,
    ) -> None:
        self._config = config or TranscriptionConfig()
        self._wi = windows_integration or windows_integration
        self._enabled = enabled

        # Subsystems
        self._engine = StreamingDictationEngine(
            sample_rate=16000,
            chunk_ms=160,
            silence_threshold_s=1.0,
            speech_threshold_s=0.3,
            speech_confidence=0.5,
            partial_interval_ms=400,
        )
        self._pipeline = CorrectionPipeline(mode=self._config.mode)
        self._inserter = StableTextInserter(
            windows_integration=self._wi,
            enabled=self._enabled,
        )

        # Phase 12: correction history — local, reviewable, undoable
        self._history = CorrectionHistoryManager(enabled=history_enabled)
        # Correction engine with history attached; records every correction
        # produced by correct() so it can be reviewed and reversed later.
        self._correction_engine = CorrectionEngineImpl(
            history_manager=self._history,
            record_corrections=history_enabled,
        )

        # Phase 8: application-aware, context-aware formatting
        self._formatter = ContextualFormatter(
            correction_engine=self._correction_engine,
            reader=text_context_reader,
            enabled=formatting_enabled,
            app_detection_enabled=app_detection_enabled,
            read_surrounding_text=surrounding_text_enabled,
            auto_apply=auto_apply_formatting,
        )

        # Callbacks
        self._on_partial: Optional[Callable[[str], None]] = None
        self._on_final: Optional[Callable[[str, str], None]] = None  # (raw, corrected)
        self._on_format_suggestion: Optional[
            Callable[[str, str, object], None]
        ] = None  # (corrected_text, formatted_text, FormattingResult)

        # State
        self._lock = threading.Lock()
        self._running = False
        self._model_loaded = False

    # -- configuration ------------------------------------------------------

    @property
    def enabled(self) -> bool:
        return self._enabled

    @enabled.setter
    def enabled(self, value: bool) -> None:
        self._enabled = bool(value)
        self._inserter.enabled = bool(value)

    @property
    def mode(self) -> TranscriptionMode:
        return self._pipeline.mode

    @mode.setter
    def mode(self, value: TranscriptionMode) -> None:
        self._pipeline.mode = value
        logger.info("Dictation mode set to %s", value.value)

    @property
    def is_running(self) -> bool:
        return self._engine.is_running()

    @property
    def is_loaded(self) -> bool:
        return self._model_loaded

    # -- Phase 12 flags -----------------------------------------------------

    @property
    def history_enabled(self) -> bool:
        """Whether corrections are recorded for later review/undo."""
        return self._history.enabled

    @history_enabled.setter
    def history_enabled(self, value: bool) -> None:
        self._history.enabled = bool(value)
        self._correction_engine._record_corrections = bool(value)
        logger.debug("Correction history recording set to %s", value)

    # -- Phase 8 flags ------------------------------------------------------

    @property
    def formatting_enabled(self) -> bool:
        """Whether application-aware formatting is applied to final text."""
        return self._formatter.enabled

    @formatting_enabled.setter
    def formatting_enabled(self, value: bool) -> None:
        self._formatter.enabled = bool(value)

    @property
    def app_detection_enabled(self) -> bool:
        """Whether foreground-app detection drives profile selection."""
        return self._formatter.app_detection_enabled

    @app_detection_enabled.setter
    def app_detection_enabled(self, value: bool) -> None:
        self._formatter.app_detection_enabled = bool(value)

    @property
    def surrounding_text_enabled(self) -> bool:
        """Whether surrounding-text context is read for profile nudges."""
        return self._formatter.read_surrounding_text

    @surrounding_text_enabled.setter
    def surrounding_text_enabled(self, value: bool) -> None:
        self._formatter.read_surrounding_text = bool(value)

    @property
    def auto_apply_formatting(self) -> bool:
        """Whether formatting is applied silently vs offered as a suggestion."""
        return self._formatter.auto_apply

    @auto_apply_formatting.setter
    def auto_apply_formatting(self, value: bool) -> None:
        self._formatter.auto_apply = bool(value)

    # -- callbacks ----------------------------------------------------------

    def set_callbacks(
        self,
        on_partial: Optional[Callable[[str], None]] = None,
        on_final: Optional[Callable[[str, str], None]] = None,
        on_format_suggestion: Optional[Callable[[str, str, object], None]] = None,
    ) -> None:
        """Register callbacks for partial and final transcripts.

        ``on_partial(raw_text)`` fires as the user speaks.
        ``on_final(raw_text, corrected_text)`` fires when a segment completes.
        """
        self._on_partial = on_partial
        self._on_final = on_final
        self._on_format_suggestion = on_format_suggestion

    def _handle_partial(self, partial) -> None:
        """Internal handler for partial transcripts from the engine."""
        # Apply correction for display (advisory only)
        raw = partial.text
        corrected = raw
        try:
            result = self._pipeline.run(raw, mode=self._pipeline.mode)
            corrected = result.corrected
        except Exception as exc:  # pragma: no cover - defensive
            logger.warning("Partial correction failed: %s", exc)

        # Insert raw partial into target app (stable insertion)
        try:
            self._inserter.insert_partial(raw)
        except Exception as exc:  # pragma: no cover - defensive
            logger.warning("Partial insertion failed: %s", exc)

        # Fire callback with raw + corrected
        if self._on_partial:
            try:
                self._on_partial(raw)
            except Exception as exc:  # pragma: no cover - defensive
                logger.warning("Partial callback raised: %s", exc)

    def _handle_final(self, final) -> None:
        """Internal handler for final transcripts from the engine.

        Pipeline: raw ASR -> correction (recorded in history) ->
        optional application-aware formatting -> stable insertion.
        Corrections are marked applied once insertion succeeds.
        """
        raw = final.text

        # Run through the correction engine — this records each correction
        # in the local history for later review / undo.
        try:
            result = self._correction_engine.correct(
                raw, mode=self._pipeline.mode
            )
            corrected = result.corrected
        except Exception as exc:  # pragma: no cover - defensive
            logger.warning("Final correction failed: %s", exc)
            corrected = raw
            result = None

        # Optional application-aware formatting
        text_to_insert = corrected
        if self._formatter.enabled:
            try:
                fmt = self._formatter.format(corrected, apply_correction=False)
                text_to_insert = fmt.formatted_text
                if (
                    self._formatter.should_show_suggestion(fmt)
                    and self._on_format_suggestion is not None
                ):
                    try:
                        self._on_format_suggestion(
                            corrected, text_to_insert, fmt
                        )
                    except Exception as exc:  # pragma: no cover - defensive
                        logger.warning(
                            "Format suggestion callback raised: %s", exc
                        )
            except Exception as exc:  # pragma: no cover - defensive
                logger.warning(
                    "Formatting failed, inserting corrected text: %s", exc
                )

        # Insert into the target app (replaces any partial on screen)
        try:
            self._inserter.insert_final(text_to_insert)
        except Exception as exc:  # pragma: no cover - defensive
            logger.warning("Final insertion failed: %s", exc)
        else:
            # Mark recorded corrections applied now that text is on screen.
            if result is not None:
                try:
                    ids = self._correction_engine.last_recorded_ids
                    if ids:
                        self._history.mark_applied_many(ids)
                except Exception as exc:  # pragma: no cover - defensive
                    logger.warning(
                        "Failed to mark corrections applied: %s", exc
                    )

        # Fire callback
        if self._on_final:
            try:
                self._on_final(raw, corrected)
            except Exception as exc:  # pragma: no cover - defensive
                logger.warning("Final callback raised: %s", exc)

    # -- ASR model ----------------------------------------------------------

    def load_model(self, model: str = "tiny.int8", **kwargs) -> None:
        """Load the ASR model for streaming dictation."""
        self._engine.load_model(model, **kwargs)
        self._model_loaded = True
        logger.info("DictationManager ASR model loaded: %s", model)

    def unload_model(self) -> None:
        """Unload the ASR model to free memory."""
        self._engine.unload_model()
        self._model_loaded = False
        logger.info("DictationManager ASR model unloaded")

    # -- lifecycle ----------------------------------------------------------

    def start(self) -> None:
        """Begin streaming dictation.

        Starts audio capture, VAD segmentation, ASR transcription, and
        text insertion into the foreground application.
        """
        if not self._model_loaded:
            raise RuntimeError(
                "ASR model not loaded. Call load_model() before start()."
            )
        with self._lock:
            if self._running:
                return
            self._running = True

        # Wire engine callbacks
        self._engine.set_callbacks(
            on_partial=self._handle_partial,
            on_final=self._handle_final,
        )

        # Begin insertion segment (captures focus)
        self._inserter.begin_segment()

        # Start the engine
        self._engine.start()
        logger.info("DictationManager started (mode=%s)", self._pipeline.mode.value)

    def stop(self) -> None:
        """Stop streaming dictation and end the insertion segment."""
        with self._lock:
            if not self._running:
                return
            self._running = False

        self._engine.stop()
        self._inserter.end_segment()
        logger.info("DictationManager stopped")

    def cancel(self) -> None:
        """Cancel dictation: stop engine and remove any inserted partial text."""
        with self._lock:
            if not self._running:
                return
            self._running = False

        self._engine.stop()
        self._inserter.cancel_segment()
        logger.info("DictationManager cancelled")

    # -- Phase 12: correction review / undo API -----------------------------

    def review_corrections(self, limit: int = 100) -> list[CorrectionRecord]:
        """Return applied-but-not-reversed corrections, newest first.

        This is the review queue: corrections the user can inspect and
        optionally reverse with :meth:`undo_correction`.
        """
        if not self.history_enabled:
            return []
        return self._history.list_pending(limit=limit)

    def get_correction_history(self, limit: int = 200) -> list[CorrectionRecord]:
        """Return every recorded correction, newest first."""
        if not self.history_enabled:
            return []
        return self._history.list_all(limit=limit)

    def get_correction(self, record_id: int) -> Optional[CorrectionRecord]:
        """Return the recorded correction with ``record_id``, or None."""
        return self._correction_engine.get_correction(record_id)

    def undo_correction(self, record_id: int) -> bool:
        """Reverse (undo) a recorded correction.

        Restores the correction's ``original`` text in the target
        application (backspace current text, insert original), then marks
        the record reversed. Focus is verified before any edit.

        Returns True if the correction was reversed, False if the record
        is absent, already reversed, or the text could not be restored.
        """
        if not self.history_enabled:
            return False
        record = self._correction_engine.get_correction(record_id)
        if record is None or record.reversed:
            return False
        original = self._correction_engine.reverse_correction(record_id)
        if original is None:
            return False
        try:
            self._inserter.replace_inserted(original)
        except WindowsIntegrationError as exc:
            logger.warning("Undo correction %d failed: %s", record_id, exc)
            return False
        except Exception as exc:  # pragma: no cover - defensive
            logger.warning("Undo correction %d failed: %s", record_id, exc)
            return False
        logger.info(
            "Undid correction id=%d (%s)", record_id, record.category
        )
        return True

    def clear_correction_history(self) -> int:
        """Delete all recorded corrections. Returns the number of rows deleted."""
        return self._correction_engine.clear_correction_history()

    # -- push-to-talk / toggle integration ----------------------------------

    def start_push_to_talk(
        self,
        key_combo: str,
    ) -> None:
        """Start push-to-talk mode via Windows integration.

        Holding ``key_combo`` starts dictation; releasing stops it.
        Requires Windows integration to be enabled.
        """
        if not self._wi._enabled:  # pragma: no cover - defensive
            raise RuntimeError("Windows integration not enabled")
        self._wi.start_push_to_talk(
            key_combo=key_combo,
            on_start=self.start,
            on_stop=self.stop,
        )

    def stop_push_to_talk(self) -> None:
        """Stop push-to-talk monitoring."""
        self._wi.stop_push_to_talk()


# Singleton instance (disabled by default — opt-in feature).
dictation_manager = DictationManager()
