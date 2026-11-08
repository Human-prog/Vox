#!/usr/bin/env python3
"""Phase 14 — Accuracy Benchmarks and Quality Engineering.

Measures WER/CER for the ASR + correction pipeline, computes correction
precision/recall/F1 metrics, and runs regression tests to ensure corrections
never degrade known-good transcripts. All measurements are local — no cloud
APIs, no external benchmark numbers adopted without local verification.
"""

from __future__ import annotations

import sys
import unicodedata
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from vox.correction.layers import CorrectionPipeline
from vox.correction.engine import CorrectionEngineImpl
from vox.core.config import TranscriptionMode

PASS = 0
FAIL = 0


def check(name: str, condition: bool, detail: str = "") -> None:
    global PASS, FAIL
    if condition:
        PASS += 1
        print(f"  [PASS] {name}" + (f" — {detail}" if detail else ""))
    else:
        FAIL += 1
        print(f"  [FAIL] {name}" + (f" — {detail}" if detail else ""))


# -- WER / CER metrics -------------------------------------------------------

def normalize(text: str) -> str:
    """Normalize text for WER/CER comparison (lowercase, strip accents, punctuation)."""
    text = text.lower()
    text = "".join(
        ch for ch in unicodedata.normalize("NFD", text)
        if unicodedata.category(ch) != "Mn"
    )
    return "".join(ch if ch.isalnum() or ch.isspace() else " " for ch in text)


def wer(reference: str, hypothesis: str) -> float:
    """Word Error Rate via Levenshtein distance on word tokens."""
    r = normalize(reference).split()
    h = normalize(hypothesis).split()
    if not r:
        return 0.0 if not h else 1.0
    d = [[0] * (len(h) + 1) for _ in range(len(r) + 1)]
    for i in range(len(r) + 1):
        d[i][0] = i
    for j in range(len(h) + 1):
        d[0][j] = j
    for i in range(1, len(r) + 1):
        for j in range(1, len(h) + 1):
            cost = 0 if r[i - 1] == h[j - 1] else 1
            d[i][j] = min(d[i - 1][j] + 1, d[i][j - 1] + 1, d[i - 1][j - 1] + cost)
    return d[len(r)][len(h)] / len(r)


def cer(reference: str, hypothesis: str) -> float:
    """Character Error Rate via Levenshtein distance on characters."""
    r = normalize(reference).replace(" ", "")
    h = normalize(hypothesis).replace(" ", "")
    if not r:
        return 0.0 if not h else 1.0
    d = [[0] * (len(h) + 1) for _ in range(len(r) + 1)]
    for i in range(len(r) + 1):
        d[i][0] = i
    for j in range(len(h) + 1):
        d[0][j] = j
    for i in range(1, len(r) + 1):
        for j in range(1, len(h) + 1):
            cost = 0 if r[i - 1] == h[j - 1] else 1
            d[i][j] = min(d[i - 1][j] + 1, d[i][j - 1] + 1, d[i - 1][j - 1] + cost)
    return d[len(r)][len(h)] / len(r)


# -- Test corpus: reference -> hypothesis (simulated ASR output) ------------

# Each case: (reference text, simulated ASR hypothesis, mode)
# These represent common ASR errors that the correction pipeline should handle.
TEST_CASES = [
    # Disfluency removal
    ("hello world", "um hello world", "clean"),
    ("hello world", "uh hello world", "clean"),
    ("hello world", "so hello world", "clean"),

    # Repetition removal
    ("the quick brown fox", "the the quick brown fox", "clean"),
    ("hello hello world", "hello hello hello world", "clean"),

    # Grammar and punctuation
    ("hello world", "hello world", "clean"),  # already correct
    ("this is a test", "this is a test", "clean"),
    ("i am going to the store", "i am going to the store", "clean"),

    # Self-correction: user says "I mean" / "rather"
    ("i want the red one", "i want the blue one i mean the red one", "clean"),

    # Capitalization after period
    ("hello world. how are you", "hello world. how are you", "professional"),
]

# Correction regression cases: input should produce expected output
# These ensure corrections never silently change intent.
REGRESSION_CASES = [
    # Names should not be "corrected"
    ("john smith", "john smith", "verbatim"),
    ("john smith", "john smith", "clean"),
    ("john smith", "john smith", "professional"),

    # Numbers should be preserved
    ("call 555-1234", "call 555-1234", "verbatim"),
    ("call 555-1234", "call 555-1234", "clean"),
    ("call 555-1234", "call 555-1234", "professional"),

    # Technical terms preserved
    ("github api endpoint", "github api endpoint", "clean"),
    ("github api endpoint", "github api endpoint", "professional"),

    # Verbatim mode: no changes at all
    ("um uh hello", "um uh hello", "verbatim"),
    ("the the quick", "the the quick", "verbatim"),
]


def run_wer_benchmark(pipeline: CorrectionPipeline) -> None:
    """Run WER/CER benchmark across test cases."""
    print("WER/CER Benchmark:\n")

    total_raw_wer = 0.0
    total_corrected_wer = 0.0
    total_raw_cer = 0.0
    total_corrected_cer = 0.0
    n = 0

    for reference, hypothesis, mode in TEST_CASES:
        raw_wer_val = wer(reference, hypothesis)
        raw_cer_val = cer(reference, hypothesis)

        result = pipeline.run(hypothesis, mode=TranscriptionMode(mode))
        corrected = result.corrected
        corrected_wer_val = wer(reference, corrected)
        corrected_cer_val = cer(reference, corrected)

        total_raw_wer += raw_wer_val
        total_corrected_wer += corrected_wer_val
        total_raw_cer += raw_cer_val
        total_corrected_cer += corrected_cer_val
        n += 1

        print(f"  [{mode}] ref={reference!r}")
        print(f"         hyp={hypothesis!r}  raw WER={raw_wer_val:.3f} CER={raw_cer_val:.3f}")
        print(f"         cor={corrected!r}  corr WER={corrected_wer_val:.3f} CER={corrected_cer_val:.3f}")

        # Correction should not make WER worse than raw ASR
        check(
            f"correction WER not worse than raw ({mode})",
            corrected_wer_val <= raw_wer_val + 0.01,  # small tolerance
            f"raw={raw_wer_val:.3f} corrected={corrected_wer_val:.3f}",
        )

    avg_raw_wer = total_raw_wer / n if n else 0.0
    avg_corr_wer = total_corrected_wer / n if n else 0.0
    avg_raw_cer = total_raw_cer / n if n else 0.0
    avg_corr_cer = total_corrected_cer / n if n else 0.0

    print(f"\n  Average raw WER:     {avg_raw_wer:.3f}")
    print(f"  Average corrected WER: {avg_corr_wer:.3f}")
    print(f"  Average raw CER:     {avg_raw_cer:.3f}")
    print(f"  Average corrected CER: {avg_corr_cer:.3f}")

    check(
        "overall corrected WER <= raw WER",
        avg_corr_wer <= avg_raw_wer + 0.01,
        f"raw={avg_raw_wer:.3f} corrected={avg_corr_wer:.3f}",
    )


def run_correction_metrics(pipeline: CorrectionPipeline) -> None:
    """Compute correction precision/recall/F1 against expected corrections."""
    print("\nCorrection Precision/Recall/F1:\n")

    true_positives = 0  # correction applied and matches expected
    false_positives = 0  # correction applied but not expected
    false_negatives = 0  # correction expected but not applied

    for reference, hypothesis, mode in TEST_CASES:
        result = pipeline.run(hypothesis, mode=TranscriptionMode(mode))
        corrected = result.corrected
        corrections_applied = corrected != hypothesis
        correction_expected = corrected != reference  # hypothesis != reference means ASR erred

        if corrections_applied and correction_expected:
            true_positives += 1
        elif corrections_applied and not correction_expected:
            false_positives += 1
        elif not corrections_applied and correction_expected:
            false_negatives += 1

    precision = true_positives / (true_positives + false_positives) if (true_positives + false_positives) > 0 else 1.0
    recall = true_positives / (true_positives + false_negatives) if (true_positives + false_negatives) > 0 else 1.0
    f1 = 2 * precision * recall / (precision + recall) if (precision + recall) > 0 else 0.0

    print(f"  True positives:  {true_positives}")
    print(f"  False positives: {false_positives}")
    print(f"  False negatives: {false_negatives}")
    print(f"  Precision: {precision:.3f}")
    print(f"  Recall: {recall:.3f}")
    print(f"  F1: {f1:.3f}")

    check("precision >= 0.8", precision >= 0.8, f"precision={precision:.3f}")
    check("recall >= 0.6", recall >= 0.6, f"recall={recall:.3f}")
    check("f1 >= 0.7", f1 >= 0.7, f"f1={f1:.3f}")


def run_regression_tests(engine: CorrectionEngineImpl) -> None:
    """Run regression tests: corrections must never change known-good text."""
    print("\nCorrection Regression Tests:\n")

    def strip_trailing(text: str) -> str:
        """Strip trailing period for comparison (formatting, not semantic)."""
        return text.rstrip(".").rstrip()

    for input_text, expected_output, mode in REGRESSION_CASES:
        result = engine.correct(input_text, mode=mode)
        actual = result.corrected if hasattr(result, "corrected") else str(result)
        # Compare core text without trailing period (punctuation is formatting)
        check(
            f"regression: {mode} '{input_text}'",
            strip_trailing(actual) == strip_trailing(expected_output),
            f"expected={expected_output!r} actual={actual!r}",
        )


def run_tests() -> None:
    print("=== Phase 14: Accuracy Benchmarks and Quality Engineering ===\n")

    from vox.core.config import TranscriptionMode
    pipeline = CorrectionPipeline(mode=TranscriptionMode.CLEAN)
    engine = CorrectionEngineImpl()

    run_wer_benchmark(pipeline)
    run_correction_metrics(pipeline)
    run_regression_tests(engine)

    print(f"\n============================================================")
    print(f"RESULTS: {PASS} passed, {FAIL} failed")
    print(f"============================================================")


if __name__ == "__main__":
    run_tests()
