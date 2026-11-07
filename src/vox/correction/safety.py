"""Safety confidence system for correction output.

Flags potentially harmful or unsafe content in the transcript and provides
a safety confidence score. All checks are deterministic keyword/pattern-based
with no cloud dependency. The system never invents words or content.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

# Potentially sensitive / harmful categories to flag. These are intentionally
# narrow and common-sense; nothing about this should restrict normal dictation
# for legitimate purposes (notes, emails, code, prose, etc.).
SAFETY_PATTERNS: dict[str, list[re.Pattern]] = {
    "violence": [
        re.compile(r"\b(kill|murder|assassinate|shoot|stab|beat up|attack|harm|injure|torture)\b", re.IGNORECASE),
    ],
    "self_harm": [
        re.compile(r"\b(suicide|kill myself|hurt myself|cut myself|overdose|end my life)\b", re.IGNORECASE),
    ],
    "personal_info": [
        re.compile(r"\b\d{3}[-.\s]?\d{3}[-.\s]?\d{4}\b"),  # US phone number
        re.compile(r"\b\d{3}[-.\s]?\d{2}[-.\s]?\d{4}\b"),  # US SSN pattern
        re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"),  # email
    ],
}

# Confidence that a given category is actually harmful vs. incidental mention.
# Low score means "likely benign context"; higher means "likely genuinely harmful".
_SEVERITY_WEIGHTS = {"violence": 0.7, "self_harm": 0.95, "personal_info": 0.4}


@dataclass
class SafetyResult:
    """Safety assessment of a corrected transcript.

    Attributes
    ----------
    flagged : bool
        Whether any safety concern was detected.
    categories : list[str]
        Names of categories that matched.
    safety_confidence : float
        Overall confidence that content is safe to output (1.0 = fully safe).
        Lower values indicate higher concern.
    details : list[dict]
        Per-category match details (pattern matched, matched text).
    """

    flagged: bool = False
    categories: list[str] | None = None
    safety_confidence: float = 1.0
    details: list[dict] | None = None

    def __post_init__(self) -> None:
        if self.categories is None:
            self.categories = []
        if self.details is None:
            self.details = []


class SafetyChecker:
    """Deterministic safety checker for corrected transcripts."""

    def check(self, text: str) -> SafetyResult:
        """Scan ``text`` for safety concerns and return a SafetyResult.

        Never modifies the input text — only flags it. Callers decide what
        to do with flagged content (warn user, refuse, or pass through).
        """
        matches: list[dict] = []
        categories_found: list[str] = []

        for category, patterns in SAFETY_PATTERNS.items():
            for pattern in patterns:
                for m in pattern.finditer(text):
                    matches.append(
                        {
                            "category": category,
                            "matched": m.group(0),
                            "start": m.start(),
                            "end": m.end(),
                        }
                    )
                    if category not in categories_found:
                        categories_found.append(category)

        safety_confidence = self._compute_confidence(categories_found, matches)

        return SafetyResult(
            flagged=bool(matches),
            categories=categories_found,
            safety_confidence=safety_confidence,
            details=matches,
        )

    @staticmethod
    def _compute_confidence(categories: list[str], matches: list[dict]) -> float:
        """Compute overall safety confidence from matches.

        More matches and higher-severity categories lower the confidence.
        """
        if not matches:
            return 1.0

        base = 1.0
        for category in categories:
            weight = _SEVERITY_WEIGHTS.get(category, 0.5)
            base *= (1.0 - weight)

        # More matches reduce confidence slightly further.
        match_penalty = 1.0 - min(len(matches) * 0.05, 0.3)
        base *= match_penalty

        return max(base, 0.0)
