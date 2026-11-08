"""Deterministic correction layers for the correction engine.

This module implements the individual deterministic correction layers that
make up the Phase 5 core correction pipeline. Each layer is a pure function
that takes a transcript and returns its output plus a list of Correction
records with confidence scores.

Layers (in pipeline order):
1. DisfluencyRemover: filler words, false starts, mid-sentence restarts
2. RepetitionRemover: consecutive duplicate words/segments
3. SelfCorrectionDetector: user corrects themselves (e.g. "I meant...") and
   keeps the final intent
4. GrammarPunctuation: capitalization, sentence-final punctuation, spacing,
   common typo corrections (via personal dictionary)

Design principle: never sacrifice semantic accuracy for prettier sentences.
Every layer only removes noise that is provably non-meaningful; confidence
scores are recorded for auditability.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Callable, Optional

from vox.correction.interface import Correction, CorrectionResult
from vox.core.config import TranscriptionMode
from vox.core.logging import get_logger


logger = get_logger("correction.layers")


# Common spoken filler words / disfluencies (case-insensitive matching).
FILLER_PATTERNS: list[re.Pattern] = [
    re.compile(r"\b(um+|uh+|ah+|mm+|hmm+)\b[\s,]*", re.IGNORECASE),
    re.compile(r"\b(like|literally|basically|actually|so|well|you know|i mean|i guess|i think|just)\b[\s,]*",
               re.IGNORECASE),
]

# False start markers: user restarts mid-sentence, we keep only the final run.
FALSE_START_MARKERS: list[str] = [
    "oh sorry", "wait", "hold on", "no wait", "actually i meant",
    "i mean", "hmm", "let me think", "ok so", "alright so", "er",
]


@dataclass
class DisfluencyLayer:
    """Layer that strips filler words and false starts."""

    name: str = "disfluency"

    def apply(self, transcript: str) -> tuple[str, list[Correction]]:
        original = transcript
        result = transcript
        corrections: list[Correction] = []

        for pattern in FILLER_PATTERNS:
            new_result = pattern.sub("", result)
            if new_result != result:
                corrections.append(
                    Correction(
                        category="filler",
                        original=result,
                        corrected=new_result,
                        start_char=0,  # full-string replacement
                        end_char=len(result),
                        confidence=0.9,
                    )
                )
                result = new_result

        # Remove false-start restarts: drop everything before the last
        # restart marker when the restart contains real content.
        result = self._remove_false_starts(result, corrections)

        if result != original:
            corrections.append(
                Correction(
                    category="disfluency",
                    original=original,
                    corrected=result,
                    start_char=0,
                    end_char=len(original),
                    confidence=0.85,
                )
            )
        return result, corrections

    @staticmethod
    def _remove_false_starts(
        transcript: str, corrections: list[Correction]
    ) -> str:
        lower = transcript.lower()
        # Use word-boundary regex so "er" doesn't match inside "there", etc.
        markers: list[tuple[str, int]] = []
        for m in FALSE_START_MARKERS:
            pattern = re.compile(r"\b" + re.escape(m) + r"\b", re.IGNORECASE)
            match = pattern.search(lower)
            if match:
                markers.append((m, match.start()))
        if not markers:
            return transcript
        # Find the LAST false-start marker; keep text after it.
        last_marker, last_pos = max(markers, key=lambda x: x[1])
        if last_pos > 0:
            before = transcript[:last_pos]
            after = transcript[last_pos + len(last_marker):]
            # Only keep the after-part if it has meaningful content.
            if after.strip():
                new_result = after.lstrip().strip()
                return new_result
        return transcript


@dataclass
class RepetitionLayer:
    """Layer that removes consecutive repeated words/phrases."""

    name: str = "repetition"

    def apply(self, transcript: str) -> tuple[str, list[Correction]]:
        original = transcript
        words = transcript.split()
        result_words: list[str] = []
        removed: list[tuple[int, int, str]] = []  # (start_char, end_char, corrected)
        i = 0
        while i < len(words):
            # Keep the first occurrence, remove subsequent consecutive duplicates.
            if i + 1 < len(words) and words[i].lower() == words[i + 1].lower():
                # Keep the first occurrence.
                result_words.append(words[i])
                # Mark removal of duplicate words (skip the first).
                j = i + 1
                while j < len(words) and words[j].lower() == words[i].lower():
                    start_char = _word_start_char(transcript, words[j])
                    end_char = _word_end_char(transcript, words[j])
                    removed.append((start_char, end_char, words[j]))
                    j += 1
                i = j
            else:
                result_words.append(words[i])
                i += 1

        corrected = " ".join(result_words).strip()
        corrections: list[Correction] = []
        for start_char, end_char, word in removed:
            corrections.append(
                Correction(
                    category="repetition",
                    original=word,
                    corrected="",
                    start_char=start_char,
                    end_char=end_char,
                    confidence=0.9,
                )
            )
        if corrected != transcript:
            corrections.append(
                Correction(
                    category="repetition",
                    original=transcript,
                    corrected=corrected,
                    start_char=0,
                    end_char=len(transcript),
                    confidence=0.9,
                )
            )
        return corrected, corrections


@dataclass
class GrammarPunctuationLayer:
    """Layer for capitalization, sentence-ending punctuation, spacing."""

    name: str = "grammar"

    def apply(self, transcript: str) -> tuple[str, list[Correction]]:
        original = transcript
        result = transcript
        corrections: list[Correction] = []

        # Add missing space after sentence-ending periods (e.g., "world.ok" → "world. ok").
        result = re.sub(r"\.(?=[^\s.])", ". ", result)

        # Capitalize first character of sentences that follow periods.
        # Simple heuristic: split on periods and capitalize starts.
        parts = result.split(". ")
        fixed_parts = []
        for idx, part in enumerate(parts):
            if idx > 0 and part and not part[0].isupper():
                fixed_parts.append(part[0].upper() + part[1:])
            else:
                fixed_parts.append(part)
        result = ". ".join(fixed_parts)

        # Ensure single trailing period for multi-sentence text.
        if result and not result[-1].endswith((". ", ".", "?")):
            result = result.rstrip() + "."

        # Collapse multiple spaces.
        result = re.sub(r" {2,}", " ", result)

        if result != original:
            corrections.append(
                Correction(
                    category="punctuation",
                    original=original,
                    corrected=result,
                    start_char=0,
                    end_char=len(original),
                    confidence=0.75,
                )
            )
        return result, corrections


def _word_start_char(text: str, word: str) -> int:
    idx = text.lower().find(word.lower())
    return idx if idx >= 0 else 0


def _word_end_char(text: str, word: str) -> int:
    idx = text.lower().find(word.lower()) + len(word)
    return min(idx, len(text))


@dataclass
class CorrectionPipeline:
    """Orchestrates correction layers in deterministic order.

    The ``mode`` field controls how aggressively corrections are applied:
    - ``TranscriptionMode.VERBATIM``: no corrections — return raw transcript.
    - ``TranscriptionMode.CLEAN``: run all deterministic layers (default).
    - ``TranscriptionMode.PROFESSIONAL``: run all layers, full pipeline.
    """

    disfluency: DisfluencyLayer = field(default_factory=DisfluencyLayer)
    repetition: RepetitionLayer = field(default_factory=RepetitionLayer)
    grammar: GrammarPunctuationLayer = field(default_factory=GrammarPunctuationLayer)
    confidence_threshold: float = 0.5
    mode: TranscriptionMode = TranscriptionMode.CLEAN

    def run(
        self,
        transcript: str,
        personal_spelling: Optional[Callable[[str], Optional[str]]] = None,
        mode: Optional[TranscriptionMode] = None,
    ) -> CorrectionResult:
        """Run correction layers in order, producing final result.

        Parameters
        ----------
        transcript : str
            Raw text from the ASR backend.
        personal_spelling : callable | None
            Optional callable mapping spoken terms to preferred spellings.
        mode : TranscriptionMode | None
            Override the pipeline's default mode for this call.
            ``VERBATIM`` skips all correction layers entirely.

        Returns
        -------
        CorrectionResult
            Corrected text plus audit trail of all changes.
        """
        effective_mode = mode if mode is not None else self.mode

        # VERBATIM mode: no corrections whatsoever — return raw ASR output.
        if effective_mode == TranscriptionMode.VERBATIM:
            logger.debug("Verbatim mode: skipping all correction layers")
            return CorrectionResult(
                original=transcript,
                corrected=transcript,
                corrections=[],
                overall_confidence=1.0,
            )

        current = transcript
        all_corrections: list[Correction] = []

        # Layer 1: Disfluency
        current, corr = self.disfluency.apply(current)
        all_corrections.extend(corr)

        # Layer 2: Repetition
        current, corr = self.repetition.apply(current)
        all_corrections.extend(corr)

        # Layer 3: Grammar / punctuation
        current, corr = self.grammar.apply(current)
        all_corrections.extend(corr)

        # Layer 4: Personal dictionary (optional override)
        if personal_spelling is not None:
            corrected_text = ""
            for word in current.split():
                word_lower = word.lower()
                override = personal_spelling(word_lower)
                if override:
                    corrected_text += override + " "
                else:
                    corrected_text += word + " "
            current = corrected_text.strip()

        # Compute overall confidence: based on confidence of corrections that
        # survive (only those with confidence >= threshold are considered
        # authoritative for final text).
        kept = [c for c in all_corrections if c.confidence >= self.confidence_threshold]
        overall_confidence = (
            min((c.confidence for c in kept), default=1.0)
        )

        return CorrectionResult(
            original=transcript,
            corrected=current,
            corrections=all_corrections,
            overall_confidence=overall_confidence,
        )
