"""Phase 5 — Core correction engine.

Implements the CorrectionEngine protocol by chaining deterministic
correction layers (disfluency, repetition, grammar) with optional
personal dictionary integration and safety checking.

Design principles:
- Deterministic: no randomness, no LLM dependency for core corrections
- Meaning-preserving: corrections never silently rewrite intent, names,
  numbers, or technical terms
- Auditability: every change is recorded with confidence score
- Privacy: all personalization data stays local in SQLite
"""

from __future__ import annotations

from typing import Callable, Optional

from vox.core.config import TranscriptionMode
from vox.core.logging import get_logger
from vox.correction.history import CorrectionHistoryManager, CorrectionRecord
from vox.correction.interface import (
    Correction,
    CorrectionEngine,
    CorrectionResult,
)
from vox.correction.layers import CorrectionPipeline
from vox.correction.safety import SafetyChecker
from vox.personalization.interface import DictionaryEntry, PersonalizationManager
from vox.personalization.learning import CorrectionPreferences

logger = get_logger("correction")


class CorrectionEngineImpl(CorrectionEngine):
    """Concrete correction engine implementing the CorrectionEngine protocol.

    Orchestrates the deterministic correction pipeline with personal
    dictionary integration and safety checking. All corrections are
    deterministic — no cloud APIs, no paid services, no local LLM
    required for core functionality.
    """

    def __init__(
        self,
        personalization_manager: Optional[PersonalizationManager] = None,
        preferences: Optional[CorrectionPreferences] = None,
        confidence_threshold: float = 0.5,
        mode: TranscriptionMode = TranscriptionMode.CLEAN,
        history_manager: Optional[CorrectionHistoryManager] = None,
        record_corrections: bool = True,
    ) -> None:
        self._personalization = personalization_manager
        self._preferences = preferences or CorrectionPreferences()
        self._pipeline = CorrectionPipeline(
            confidence_threshold=confidence_threshold, mode=mode
        )
        self._safety_checker = SafetyChecker()
        self._confidence_threshold = confidence_threshold
        self._mode = mode
        self._history = history_manager
        self._record_corrections = record_corrections
        self._last_recorded_ids: list[int] = []

    def is_available(self) -> bool:
        """Correction engine is always available — it's deterministic."""
        return True

    def should_auto_apply(self, category: str, confidence: float) -> bool:
        """Return True if a correction of this category/confidence should
        be auto-applied without user review, per user preferences."""
        return self._preferences.should_auto_apply(category, confidence)

    def correct(
        self, transcript: str, context: Optional[dict] = None,
        mode: Optional[TranscriptionMode] = None,
    ) -> CorrectionResult:
        """Run all correction layers on ``transcript``.

        Parameters
        ----------
        transcript : str
            Raw text from the ASR backend.
        context : dict | None
            Optional context (app name, surrounding text, etc.) that may
            influence correction behavior. Not used by the deterministic
            pipeline but available for future extensions.

        Returns
        -------
        CorrectionResult
            Corrected text plus audit trail of all changes.
        """
        effective_mode = mode if mode is not None else self._mode

        if not transcript or not transcript.strip():
            return CorrectionResult(
                original=transcript,
                corrected="",
                corrections=[],
                overall_confidence=1.0,
            )

        # Build personal spelling lookup from the personalization manager
        # if one was provided.
        personal_lookup: Optional[Callable[[str], Optional[str]]] = None
        if self._personalization is not None:
            # Try to get a callable from the manager.
            try:
                # PersonalizationManager protocol has get_term(term) -> DictionaryEntry
                manager = self._personalization
                if hasattr(manager, "get_term"):
                    def _lookup(term: str) -> Optional[str]:
                        entry: Optional[DictionaryEntry] = manager.get_term(term)
                        if entry is not None:
                            return entry.preferred_spelling
                        return None
                    personal_lookup = _lookup
            except Exception as exc:
                logger.warning("Personalization lookup failed: %s", exc)

        # Run the deterministic pipeline with the effective mode.
        result = self._pipeline.run(transcript, personal_lookup, mode=effective_mode)

        # Safety check on the corrected output.
        safety = self._safety_checker.check(result.corrected)
        if safety.flagged:
            logger.warning(
                "Safety flags detected: %s (confidence=%.2f)",
                safety.categories,
                safety.safety_confidence,
            )

        # Record corrections for later review / undo, when a history
        # manager is attached and recording is enabled.
        self._last_recorded_ids = []
        if (
            self._record_corrections
            and self._history is not None
            and result.corrections
        ):
            self._last_recorded_ids = self._history.record_many(
                result.corrections
            )

        return result

    @property
    def preferences(self) -> CorrectionPreferences:
        """Return the current correction preferences."""
        return self._preferences

    @preferences.setter
    def preferences(self, value: CorrectionPreferences) -> None:
        self._preferences = value

    # -- review / undo API ---------------------------------------------------

    @property
    def last_recorded_ids(self) -> list[int]:
        """Ids of corrections recorded by the most recent :meth:`correct`
        call, in recording order. Empty when history recording is off or
        no corrections were produced.
        """
        return list(self._last_recorded_ids)

    def get_correction(self, record_id: int) -> Optional[CorrectionRecord]:
        """Return the recorded correction with ``record_id``, or None."""
        if self._history is None:
            return None
        return self._history.get(record_id)

    def get_pending_corrections(self, limit: int = 100) -> list[CorrectionRecord]:
        """Applied-but-not-reversed corrections, newest first (review queue)."""
        if self._history is None:
            return []
        return self._history.list_pending(limit=limit)

    def get_applied_corrections(self, limit: int = 100) -> list[CorrectionRecord]:
        """All applied corrections (including reversed), newest first."""
        if self._history is None:
            return []
        return self._history.list_applied(limit=limit)

    def reverse_correction(self, record_id: int) -> Optional[str]:
        """Reverse (undo) a recorded correction.

        Returns the original text that should be restored in the target
        application, or None if the record is absent or already reversed.
        """
        if self._history is None:
            return None
        return self._history.reverse(record_id)

    def clear_correction_history(self) -> int:
        """Delete all recorded corrections. Returns the number of rows deleted."""
        if self._history is None:
            return 0
        return self._history.clear_history()


# Singleton for convenience (no history manager attached — recording off).
correction_engine = CorrectionEngineImpl()