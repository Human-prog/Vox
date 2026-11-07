"""Phase 6 — Correction comparison utilities.

Compares deterministic (Phase 5) and AI-enhanced (Phase 6) corrections
side-by-side, including safety comparison between the two outputs.

Design principles:
- Deterministic pipeline is the authoritative baseline
- AI corrections are advisory; they never replace deterministic output
- Safety comparison ensures AI doesn't introduce harmful content
- All comparisons are auditable and logged
"""

from __future__ import annotations

import difflib
from dataclasses import dataclass, field
from typing import Optional

from vox.correction.interface import Correction, CorrectionResult
from vox.correction.llm_adapter import LLMCorrectionResult
from vox.correction.safety import SafetyChecker


@dataclass
class CorrectionComparison:
    """Side-by-side comparison of two correction approaches.

    Attributes
    ----------
    deterministic : CorrectionResult
        Output from the deterministic Phase 5 pipeline.
    ai : LLMCorrectionResult | None
        Output from the AI adapter (None if unavailable).
    agreed : bool
        Whether both approaches produced the same corrected text.
    ai_changed_more : bool
        Whether AI made more changes than deterministic.
    safety_differ : bool
        Whether safety flags differ between the two outputs.
    recommended : CorrectionResult
        The recommended output (deterministic baseline by default).
    notes : list[str]
        Human-readable notes about differences.
    """

    deterministic: CorrectionResult
    ai: Optional[LLMCorrectionResult] = None
    agreed: bool = False
    ai_changed_more: bool = False
    safety_differ: bool = False
    recommended: CorrectionResult = field(init=False)
    notes: list[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.recommended = self.deterministic
        self._compute()

    def _compute(self) -> None:
        det_text = self.deterministic.corrected

        if self.ai is None:
            self.notes.append("AI adapter unavailable; deterministic only.")
            return

        ai_text = self.ai.corrected

        # Agreement check.
        self.agreed = det_text == ai_text

        # Count changes.
        det_changes = len(self.deterministic.corrections)
        ai_changed = self.ai.changed

        # Heuristic: AI changed more if it reports changed=True and text differs
        # significantly from deterministic.
        if ai_changed and not self.agreed:
            # Simple similarity ratio
            sm = difflib.SequenceMatcher(None, det_text, ai_text)
            ratio = sm.ratio()
            self.ai_changed_more = ratio < 0.9
            if ratio < 0.8:
                self.notes.append(
                    f"AI output differs notably from deterministic (similarity {ratio:.2f})"
                )
            else:
                self.notes.append(
                    f"AI output close to deterministic (similarity {ratio:.2f})"
                )
        elif self.agreed:
            self.notes.append("AI and deterministic corrections agree.")
        else:
            self.notes.append("AI made no changes; deterministic used.")

        # Safety comparison.
        checker = SafetyChecker()
        det_safety = checker.check(det_text)
        ai_safety = checker.check(ai_text)

        det_flagged = det_safety.flagged
        ai_flagged = ai_safety.flagged

        if det_flagged != ai_flagged:
            self.safety_differ = True
            self.notes.append(
                f"Safety flags differ: deterministic flagged={det_flagged} "
                f"(categories={det_safety.categories}), "
                f"AI flagged={ai_flagged} (categories={ai_safety.categories})"
            )
        elif det_flagged and ai_flagged:
            det_cats = set(det_safety.categories or [])
            ai_cats = set(ai_safety.categories or [])
            if det_cats != ai_cats:
                self.safety_differ = True
                self.notes.append(
                    f"Safety categories differ: det={det_safety.categories}, "
                    f"ai={ai_safety.categories}"
                )

        # Recommendation logic: prefer deterministic unless AI is clearly better
        # and safe.
        if self.ai.available and self.ai.changed and self.agreed is False:
            if not ai_safety.flagged and self.ai.confidence >= 0.7:
                # AI produced a safe, confident correction that differs from
                # deterministic — still recommend deterministic as baseline,
                # but note AI as alternative.
                self.notes.append(
                    "AI produced a safe, confident alternative; "
                    "deterministic remains recommended baseline."
                )


class CorrectionComparator:
    """Orchestrates comparison between deterministic and AI corrections."""

    def __init__(self, engine, adapter) -> None:
        self._engine = engine
        self._adapter = adapter

    def compare(
        self,
        transcript: str,
        context: Optional[dict] = None,
    ) -> CorrectionComparison:
        """Run both deterministic and AI corrections and compare.

        Parameters
        ----------
        transcript : str
            Raw transcript from ASR.
        context : dict | None
            Optional context for correction.

        Returns
        -------
        CorrectionComparison
            Full comparison with recommendation.
        """
        deterministic = self._engine.correct(transcript, context)

        ai = None
        if self._adapter.is_available():
            ai = self._adapter.correct(transcript, context)

        return CorrectionComparison(
            deterministic=deterministic,
            ai=ai,
        )


def format_comparison_report(comparison: CorrectionComparison) -> str:
    """Produce a human-readable comparison report."""
    lines = [
        "=== Correction Comparison ===",
        f"Original:          {comparison.deterministic.original}",
        f"Deterministic:     {comparison.deterministic.corrected}",
        f"  Confidence:      {comparison.deterministic.overall_confidence:.2f}",
        f"  Corrections:     {len(comparison.deterministic.corrections)}",
    ]

    if comparison.ai is not None:
        lines.extend(
            [
                f"AI:                {comparison.ai.corrected}",
                f"  Confidence:      {comparison.ai.confidence:.2f}",
                f"  Changed:         {comparison.ai.changed}",
                f"  Available:       {comparison.ai.available}",
                f"  Rationale:       {comparison.ai.rationale}",
            ]
        )
        if comparison.ai.error:
            lines.append(f"  Error:           {comparison.ai.error}")
    else:
        lines.append("AI:  not available")

    lines.append(f"Agreed:            {comparison.agreed}")
    lines.append(f"Safety differs:    {comparison.safety_differ}")
    lines.append(f"Recommended:       {comparison.recommended.corrected}")
    lines.append("Notes:")
    for note in comparison.notes:
        lines.append(f"  - {note}")

    return "\n".join(lines)