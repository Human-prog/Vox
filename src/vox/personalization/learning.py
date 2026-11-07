"""Phase 7 — Personal dictionary learning and correction preferences.

CorrectionLearner analyzes user-approved corrections to suggest new
personal dictionary entries. It watches for repeated correction patterns
(e.g. user always corrects "recieve" → "receive") and surfaces them as
suggested terms the user can approve or reject.

CorrectionPreferences holds user-controlled settings for which correction
categories to auto-apply and per-category confidence thresholds.

Design principles:
- User-controlled: nothing is added to the dictionary without explicit
  user approval (suggestions only, never silent auto-add)
- Local-first: all learning happens on-device, no cloud, no training data
  leaves the machine
- Privacy: correction history is stored locally and can be deleted at
  any time (clear_all already wipes everything)
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field
from typing import Optional

from vox.core.logging import get_logger
from vox.personalization.interface import DictionaryEntry, PersonalizationManager
from vox.personalization.manager import personalization_manager

logger = get_logger("personalization.learning")


@dataclass
class CorrectionSuggestion:
    """A suggested personal dictionary entry derived from correction patterns.

    Attributes
    ----------
    term : str
        The spoken/incorrect form (e.g. "recieve").
    preferred_spelling : str
        The corrected/preferred form (e.g. "receive").
    category : str
        Suggested category (e.g. "typo", "proper_noun", "technical").
    confidence : float
        How confident the learner is (0.0–1.0), based on frequency and
        consistency of the correction pattern.
    evidence_count : int
        Number of times this correction pattern was observed.
    examples : list[str]
        Recent examples of original → corrected pairs.
    """

    term: str
    preferred_spelling: str
    category: str = "general"
    confidence: float = 0.0
    evidence_count: int = 0
    examples: list[str] = field(default_factory=list)


class CorrectionLearner:
    """Analyzes recorded corrections to suggest personal dictionary entries.

    Watches correction_preferences table for repeated patterns. When the
    same original→corrected mapping appears multiple times with high
    consistency, surfaces a CorrectionSuggestion for user approval.

    Never auto-adds terms — suggestions are presented to the user who
    decides whether to accept them.
    """

    def __init__(
        self,
        personalization_manager: PersonalizationManager,
        min_evidence: int = 3,
        min_confidence: float = 0.7,
    ) -> None:
        self._pm = personalization_manager
        self._min_evidence = min_evidence
        self._min_confidence = min_confidence

    def suggest_terms(self) -> list[CorrectionSuggestion]:
        """Analyze recorded corrections and return suggested dictionary entries.

        Looks at the correction_preferences table for repeated
        original→corrected mappings. Groups by normalized original term,
        counts occurrences, and returns suggestions meeting min_evidence
        and min_confidence thresholds.
        """
        # Gather all recorded corrections from the personalization manager.
        # The manager doesn't expose a "list all corrections" method, so we
        # read directly from SQLite.
        from vox.storage.database import close_connection, get_connection

        conn = get_connection()
        try:
            rows = conn.execute(
                "SELECT original, corrected, context, COUNT(*) as cnt "
                "FROM correction_preferences "
                "GROUP BY original, corrected, context "
                "ORDER BY cnt DESC"
            ).fetchall()
        finally:
            close_connection(conn)

        if not rows:
            return []

        # Group by (original, corrected) pair, aggregating counts and contexts.
        groups: dict[tuple[str, str], dict] = {}
        for row in rows:
            original = row["original"]
            corrected = row["corrected"]
            context = row["context"]
            count = row["cnt"]
            key = (original, corrected)
            if key not in groups:
                groups[key] = {
                    "count": 0,
                    "contexts": set(),
                    "examples": [],
                }
            groups[key]["count"] += count
            groups[key]["contexts"].add(context)
            groups[key]["examples"].append(f"{original} → {corrected} ({context})")

        suggestions: list[CorrectionSuggestion] = []
        for (original, corrected), data in groups.items():
            count = data["count"]
            if count < self._min_evidence:
                continue

            # Confidence grows with evidence and consistency across contexts.
            context_diversity = len(data["contexts"])
            confidence = min(
                0.5 + (count * 0.1) + (context_diversity * 0.1),
                0.99,
            )
            if confidence < self._min_confidence:
                continue

            # Categorize based on pattern characteristics.
            category = self._categorize(original, corrected)

            suggestions.append(
                CorrectionSuggestion(
                    term=original,
                    preferred_spelling=corrected,
                    category=category,
                    confidence=confidence,
                    evidence_count=count,
                    examples=data["examples"][:5],
                )
            )

        # Sort by confidence descending, then by evidence count.
        suggestions.sort(key=lambda s: (s.confidence, s.evidence_count), reverse=True)
        return suggestions

    @staticmethod
    def _categorize(original: str, corrected: str) -> str:
        """Heuristically categorize a correction suggestion."""
        # Proper noun: corrected form starts with uppercase, original doesn't.
        if corrected and corrected[0].isupper() and original and not original[0].isupper():
            return "proper_noun"
        # Technical: contains digits, symbols, or camelCase.
        if re.search(r"[0-9_@#$%&*]", corrected) or re.search(r"[A-Z].*[A-Z]", corrected):
            return "technical"
        # Typo: same length-ish, single character difference.
        if abs(len(original) - len(corrected)) <= 2:
            return "typo"
        return "general"

    def approve_suggestion(
        self,
        suggestion: CorrectionSuggestion,
        category: Optional[str] = None,
    ) -> None:
        """Accept a suggestion and add it to the personal dictionary.

        Parameters
        ----------
        suggestion : CorrectionSuggestion
            The suggestion to approve.
        category : str | None
            Override the suggested category if the user wants a different
            classification.
        """
        entry = DictionaryEntry(
            term=suggestion.term,
            preferred_spelling=suggestion.preferred_spelling,
            category=category or suggestion.category,
            usage_count=suggestion.evidence_count,
        )
        self._pm.add_term(entry)
        logger.info(
            "Learned term from suggestion: %s -> %s (category=%s)",
            entry.term,
            entry.preferred_spelling,
            entry.category,
        )

    def record_and_learn(
        self,
        original: str,
        corrected: str,
        context: str = "general",
    ) -> list[CorrectionSuggestion]:
        """Record a correction and return any new suggestions.

        Convenience method: records the correction via the personalization
        manager, then re-runs suggestion analysis to see if any new
        patterns have reached the evidence threshold.
        """
        self._pm.record_correction(original, corrected, context)
        return self.suggest_terms()


# Module-level convenience instance (wired to the singleton manager).
correction_learner = CorrectionLearner(personalization_manager)


@dataclass
class CorrectionPreferences:
    """User-controlled correction behavior settings.

    Attributes
    ----------
    auto_apply_fillers : bool
        Automatically apply disfluency/filler removal without user review.
    auto_apply_repetitions : bool
        Automatically remove repeated words.
    auto_apply_grammar : bool
        Automatically apply grammar/punctuation fixes.
    auto_apply_personal_dict : bool
        Automatically apply personal dictionary spelling overrides.
    confidence_threshold_fillers : float
        Minimum confidence to auto-apply filler removal.
    confidence_threshold_repetitions : float
        Minimum confidence to auto-apply repetition removal.
    confidence_threshold_grammar : float
        Minimum confidence to auto-apply grammar fixes.
    confidence_threshold_personal_dict : float
        Minimum confidence to auto-apply personal dictionary overrides.
    show_suggestions : bool
        Whether to show learned term suggestions to the user.
    min_suggestion_confidence : float
        Minimum confidence for a suggestion to be shown.
    """

    auto_apply_fillers: bool = True
    auto_apply_repetitions: bool = True
    auto_apply_grammar: bool = True
    auto_apply_personal_dict: bool = True
    confidence_threshold_fillers: float = 0.7
    confidence_threshold_repetitions: float = 0.8
    confidence_threshold_grammar: float = 0.6
    confidence_threshold_personal_dict: float = 0.7
    show_suggestions: bool = True
    min_suggestion_confidence: float = 0.7

    def should_auto_apply(self, category: str, confidence: float) -> bool:
        """Return True if a correction of this category/confidence should be
        auto-applied without user review."""
        thresholds = {
            "filler": self.confidence_threshold_fillers,
            "disfluency": self.confidence_threshold_fillers,
            "repetition": self.confidence_threshold_repetitions,
            "punctuation": self.confidence_threshold_grammar,
            "grammar": self.confidence_threshold_grammar,
            "personal_dict": self.confidence_threshold_personal_dict,
            "proper_noun": self.confidence_threshold_personal_dict,
            "typo": self.confidence_threshold_personal_dict,
            "technical": self.confidence_threshold_personal_dict,
            "general": self.confidence_threshold_grammar,
        }
        threshold = thresholds.get(category, self.confidence_threshold_grammar)
        return confidence >= threshold

    def auto_apply_categories(self) -> set[str]:
        """Return the set of categories enabled for auto-apply."""
        cats: set[str] = set()
        if self.auto_apply_fillers:
            cats.update({"filler", "disfluency"})
        if self.auto_apply_repetitions:
            cats.add("repetition")
        if self.auto_apply_grammar:
            cats.update({"punctuation", "grammar"})
        if self.auto_apply_personal_dict:
            cats.update({"personal_dict", "proper_noun", "typo", "technical"})
        return cats