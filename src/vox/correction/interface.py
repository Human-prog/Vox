"""Abstract interface for the multi-layer correction engine.

The correction engine is deliberately separate from the speech recognition
engine. It consumes a raw transcript and produces a corrected transcript plus
a record of what changed, with confidence scores.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol, runtime_checkable


@dataclass
class Correction:
    """A single identified change made during correction."""
    category: str  # e.g. 'filler', 'repetition', 'grammar', 'self_correction'
    original: str
    corrected: str
    start_char: int
    end_char: int
    confidence: float


@dataclass
class CorrectionResult:
    """Output of the correction pipeline."""
    original: str
    corrected: str
    corrections: list[Correction] = field(default_factory=list)
    overall_confidence: float = 1.0


@runtime_checkable
class CorrectionEngine(Protocol):
    """Any correction implementation must follow this protocol."""

    def correct(self, transcript: str, context: dict | None = None) -> CorrectionResult:
        """Return a corrected transcript with identified changes."""

    def is_available(self) -> bool:
        """Whether the correction engine is ready to process."""
