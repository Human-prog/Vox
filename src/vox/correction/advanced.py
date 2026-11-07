"""Phase 6 — Advanced correction engine.

Combines the deterministic Phase 5 pipeline with optional local LLM enhancement.
The deterministic pipeline always runs first and is the authoritative baseline.
AI corrections are advisory only — they never replace deterministic output
unless explicitly enabled and deemed safe.

Design principles:
- Optional: use_local_ai defaults to False; deterministic pipeline always runs
- Meaning preservation: AI corrections cannot silently change intent
- Fallback: if LLM is unavailable or fails, deterministic result is used
- Safety: AI output is safety-checked; flagged content falls back to deterministic
- Auditable: every decision (use AI or not) is logged with rationale
"""

from __future__ import annotations

import logging
from typing import Optional

from vox.correction.comparison import CorrectionComparison, CorrectionComparator
from vox.correction.engine import CorrectionEngineImpl
from vox.correction.interface import CorrectionResult
from vox.correction.llm_adapter import LLMCorrectionResult, OllamaLLMAdapter
from vox.correction.safety import SafetyChecker
from vox.core.config import AdvancedCorrectionConfig
from vox.core.logging import get_logger
from vox.personalization.interface import PersonalizationManager

logger = get_logger("correction.advanced")


class AdvancedCorrectionEngine(CorrectionEngineImpl):
    """Correction engine with optional local LLM enhancement.

    Extends CorrectionEngineImpl (deterministic pipeline) with an optional
    LLM-backed correction pass. The deterministic pipeline always runs first.
    AI enhancement is only applied when:

    1. use_local_ai is True in config, AND
    2. The LLM adapter is available, AND
    3. The AI output passes safety checks, AND
    4. Either deterministic confidence is low OR AI confidence is higher

    If any condition fails, the deterministic result is returned unchanged.
    """

    def __init__(
        self,
        personalization_manager: Optional[PersonalizationManager] = None,
        confidence_threshold: float = 0.5,
        use_local_ai: bool = False,
        llm_model: str = "phi4-mini:latest",
        llm_base_url: str = "http://localhost:11434",
        llm_timeout_s: float = 30.0,
        ai_min_confidence: float = 0.7,
        ai_override_low_confidence: bool = True,
    ) -> None:
        super().__init__(
            personalization_manager=personalization_manager,
            confidence_threshold=confidence_threshold,
        )
        self._use_local_ai = use_local_ai
        self._ai_min_confidence = ai_min_confidence
        self._ai_override_low_confidence = ai_override_low_confidence

        self._adapter = OllamaLLMAdapter(
            base_url=llm_base_url,
            model=llm_model,
            timeout_s=llm_timeout_s,
        )
        self._comparator = CorrectionComparator(self, self._adapter)
        self._safety_checker = SafetyChecker()

    def is_available(self) -> bool:
        """Engine is always available (deterministic path is fallback)."""
        return True

    def correct(
        self, transcript: str, context: Optional[dict] = None
    ) -> CorrectionResult:
        """Run deterministic pipeline, then optionally enhance with AI.

        Parameters
        ----------
        transcript : str
            Raw text from the ASR backend.
        context : dict | None
            Optional context (app name, surrounding text).

        Returns
        -------
        CorrectionResult
            Corrected text. If AI enhancement is disabled, unavailable, or
            unsafe, returns the deterministic result unchanged.
        """
        # Always run deterministic pipeline first (authoritative baseline).
        det_result = super().correct(transcript, context)

        # If AI is disabled, return deterministic result.
        if not self._use_local_ai:
            return det_result

        # Try AI enhancement.
        ai_result: Optional[LLMCorrectionResult] = None
        if self._adapter.is_available():
            ai_result = self._adapter.correct(transcript, context)

        if ai_result is None or not ai_result.available:
            logger.debug("AI adapter unavailable; using deterministic result.")
            return det_result

        # Safety check on AI output.
        ai_safety = self._safety_checker.check(ai_result.corrected)
        if ai_safety.flagged:
            logger.warning(
                "AI output flagged for safety (%s); falling back to deterministic.",
                ai_safety.categories,
            )
            return det_result

        # Decide whether to use AI output or deterministic.
        use_ai = self._should_use_ai(det_result, ai_result)

        if use_ai:
            logger.info(
                "Using AI correction (confidence=%.2f, rationale=%s)",
                ai_result.confidence,
                ai_result.rationale,
            )
            # Convert AI result to CorrectionResult format.
            # We preserve deterministic corrections as the audit trail,
            # but use AI text as the corrected output.
            return CorrectionResult(
                original=det_result.original,
                corrected=ai_result.corrected,
                corrections=det_result.corrections,
                overall_confidence=min(
                    det_result.overall_confidence, ai_result.confidence
                ),
            )

        logger.debug(
            "AI not preferred over deterministic (det_conf=%.2f, ai_conf=%.2f)",
            det_result.overall_confidence,
            ai_result.confidence,
        )
        return det_result

    def compare(
        self, transcript: str, context: Optional[dict] = None
    ) -> CorrectionComparison:
        """Run both deterministic and AI corrections and return comparison.

        Useful for debugging and audit: shows what each approach would produce
        without committing to the AI output.
        """
        return self._comparator.compare(transcript, context)

    def enable_ai(self) -> None:
        """Enable AI enhancement at runtime."""
        self._use_local_ai = True
        logger.info("AI correction enabled.")

    def disable_ai(self) -> None:
        """Disable AI enhancement at runtime (deterministic only)."""
        self._use_local_ai = False
        logger.info("AI correction disabled.")

    @property
    def ai_enabled(self) -> bool:
        """Whether AI enhancement is currently enabled."""
        return self._use_local_ai

    def _should_use_ai(
        self,
        det_result: CorrectionResult,
        ai_result: LLMCorrectionResult,
    ) -> bool:
        """Decide whether to prefer AI output over deterministic.

        Returns True only if AI is confident, made changes, and either:
        - deterministic confidence is below threshold (AI override), OR
        - AI confidence is significantly higher than deterministic
        """
        if not ai_result.changed:
            return False

        if ai_result.confidence < self._ai_min_confidence:
            return False

        det_conf = det_result.overall_confidence

        # If deterministic confidence is low, AI can override.
        if self._ai_override_low_confidence and det_conf < self._confidence_threshold:
            return True

        # If AI confidence is meaningfully higher, prefer AI.
        if ai_result.confidence > det_conf + 0.15:
            return True

        return False


# Singleton for convenience.
advanced_correction_engine = AdvancedCorrectionEngine()