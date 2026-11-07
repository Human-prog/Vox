"""DictationManager — high-level orchestrator for Phase 11 real-time dictation.

Combines:
- StreamingDictationEngine: audio + VAD + ASR pipeline
- CorrectionPipeline: deterministic correction (Phase 5/10 modes)
- StableTextInserter: stable partial→final text insertion
- WindowsIntegrationManager: focus verification, text insertion, overlay

All features are opt-in and disabled by default.
"""

from __future__ import annotations

import threading
from typing import Callable, Optional

from vox.core.config import TranscriptionConfig, TranscriptionMode
from vox.core.logging import get_logger
from vox.correction.engine import CorrectionEngineImpl
from vox.correction.layers import CorrectionPipeline
from vox.dictation.insertion import StableTextInserter
from vox.dictation.streaming import (
    FinalTranscript,
    PartialTranscript,
    StreamingDictationEngine,
)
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

        # Correction engine (for optional LLM-assisted correction, Phase 6)
        self._correction_engine = CorrectionEngineImpl()

        # Callbacks
        self._on_partial: Optional[Callable[[str], None]] = None
        self._on_final: Optional[Callable[[str, str], None]] = None  # (raw, corrected)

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

    # -- callbacks ----------------------------------------------------------

    def set_callbacks(
        self,
        on_partial: Optional[Callable[[str], None]] = None,
        on_final: Optional[Callable[[str, str], None]] = None,
    ) -> None:
        """Register callbacks for partial and final transcripts.

        ``on_partial(raw_text)`` fires as the user speaks.
        ``on_final(raw_text, corrected_text)`` fires when a segment completes.
        """
        self._on_partial = on_partial
        self._on_final = on_final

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
        """Internal handler for final transcripts from the engine."""
        raw = final.text

        # Run through correction pipeline (authoritative output)
        try:
            result = self._pipeline.run(raw, mode=self._pipeline.mode)
            corrected = result.corrected
        except Exception as exc:  # pragma: no cover - defensive
            logger.warning("Final correction failed: %s", exc)
            corrected = raw

        # Insert corrected text into target app (replaces partial)
        try:
            self._inserter.insert_final(corrected)
        except Exception as exc:  # pragma: no cover - defensive
            logger.warning("Final insertion failed: %s", exc)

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
