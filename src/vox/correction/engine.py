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
    ) -> None:
        self._personalization = personalization_manager
        self._preferences = preferences or CorrectionPreferences()
        self._pipeline = CorrectionPipeline(
            confidence_threshold=confidence_threshold, mode=mode
        )
        self._safety_checker = SafetyChecker()
        self._confidence_threshold = confidence_threshold
        self._mode = mode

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

        return result

    @property
    def preferences(self) -> CorrectionPreferences:
        """Return the current correction preferences."""
        return self._preferences

    @preferences.setter
    def preferences(self, value: CorrectionPreferences) -> None:
        self._preferences = value


# Singleton for convenience.
correction_engine = CorrectionEngineImpl()