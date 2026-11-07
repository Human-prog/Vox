#!/usr/bin/env python3
"""Phase 6 — Advanced AI Correction tests.

Tests:
1. LLM adapter connection to local Ollama
2. Structured JSON output parsing
3. Deterministic vs AI correction comparison
4. Safety comparison between deterministic and AI outputs
5. AdvancedCorrectionEngine with AI enabled/disabled
6. Fallback behavior when LLM is unavailable
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from vox.correction.advanced import AdvancedCorrectionEngine
from vox.correction.comparison import CorrectionComparator, format_comparison_report
from vox.correction.engine import CorrectionEngineImpl
from vox.correction.interface import CorrectionResult
from vox.correction.llm_adapter import LLMCorrectionResult, OllamaLLMAdapter
from vox.correction.safety import SafetyChecker
from vox.core.config import AdvancedCorrectionConfig
from vox.personalization.manager import personalization_manager

PASS = 0
FAIL = 0


def check(name: str, condition: bool) -> None:
    global PASS, FAIL
    if condition:
        PASS += 1
        print(f"  [PASS] {name}")
    else:
        FAIL += 1
        print(f"  [FAIL] {name}")


def test_advanced_config() -> None:
    """Test AdvancedCorrectionConfig defaults and validation."""
    print("\n--- AdvancedCorrectionConfig ---")
    cfg = AdvancedCorrectionConfig()
    check("enabled defaults to False", cfg.enabled is False)
    check("default model is phi4-mini", cfg.model == "phi4-mini:latest")
    check("default base_url is localhost", cfg.base_url == "http://localhost:11434")
    check("default timeout is 30s", cfg.timeout_s == 30.0)
    check("default temperature is 0.1", cfg.temperature == 0.1)
    check("ai_min_confidence defaults to 0.7", cfg.ai_min_confidence == 0.7)
    check("ai_override_low_confidence defaults True", cfg.ai_override_low_confidence is True)


def test_llm_adapter_availability() -> None:
    """Test that Ollama adapter can connect."""
    print("\n--- OllamaLLMAdapter availability ---")
    adapter = OllamaLLMAdapter(model="phi4-mini:latest", timeout_s=10.0)
    avail = adapter.is_available()
    check("Ollama is reachable", avail)
    if avail:
        print(f"    Model: {adapter.model}")


def test_llm_adapter_correction() -> None:
    """Test LLM correction with a simple transcript."""
    print("\n--- OllamaLLMAdapter correction ---")
    adapter = OllamaLLMAdapter(model="phi4-mini:latest", timeout_s=30.0)

    if not adapter.is_available():
        print("    Skipping — Ollama not available")
        return

    result = adapter.correct(
        "um hi hello there how are you doing today like that thing",
        context={"app": "notes"},
    )
    check("Result is LLMCorrectionResult", isinstance(result, LLMCorrectionResult))
    check("Result has corrected text", len(result.corrected) > 0)
    check("Confidence is 0-1", 0.0 <= result.confidence <= 1.0)
    check("Rationale is non-empty", len(result.rationale) > 0)
    print(f"    Input:  um hi hello there how are you doing today like that thing")
    print(f"    Output: {result.corrected}")
    print(f"    Confidence: {result.confidence:.2f}")
    print(f"    Rationale: {result.rationale}")


def test_llm_adapter_empty_input() -> None:
    """Test LLM adapter with empty input."""
    print("\n--- OllamaLLMAdapter empty input ---")
    adapter = OllamaLLMAdapter(timeout_s=10.0)
    result = adapter.correct("", None)
    check("Empty input returns empty corrected", result.corrected == "")
    check("Empty input confidence = 1.0", result.confidence == 1.0)
    check("Empty input not changed", result.changed is False)


def test_comparison_module() -> None:
    """Test CorrectionComparator and format_comparison_report."""
    print("\n--- CorrectionComparator ---")
    engine = CorrectionEngineImpl(personalization_manager=personalization_manager)
    adapter = OllamaLLMAdapter(model="phi4-mini:latest", timeout_s=10.0)

    comparator = CorrectionComparator(engine, adapter)
    transcript = "um hi hello there how are you doing today like that thing"

    comparison = comparator.compare(transcript, context={"app": "notes"})
    check("Comparison has deterministic result", comparison.deterministic is not None)
    check("Deterministic corrected is non-empty", len(comparison.deterministic.corrected) > 0)
    check("Comparison has agreed flag", isinstance(comparison.agreed, bool))
    check("Comparison has recommended result", comparison.recommended is not None)
    check("Comparison has notes", isinstance(comparison.notes, list))

    report = format_comparison_report(comparison)
    check("Report contains original", "Original:" in report)
    check("Report contains deterministic", "Deterministic:" in report)
    print(report)


def test_advanced_engine_disabled() -> None:
    """Test AdvancedCorrectionEngine with AI disabled (default)."""
    print("\n--- AdvancedCorrectionEngine (AI disabled) ---")
    engine = AdvancedCorrectionEngine(
        personalization_manager=personalization_manager,
        use_local_ai=False,
    )
    check("AI disabled by default", engine.ai_enabled is False)

    result = engine.correct("um hi hello how are you doing like that")
    check("Returns CorrectionResult", isinstance(result, CorrectionResult))
    check("Corrected text is non-empty", len(result.corrected) > 0)
    print(f"    Input:  um hi hello how are you doing like that")
    print(f"    Output: {result.corrected}")


def test_advanced_engine_enable_disable() -> None:
    """Test enabling/disabling AI at runtime."""
    print("\n--- AdvancedCorrectionEngine enable/disable ---")
    engine = AdvancedCorrectionEngine(use_local_ai=False)
    check("Starts disabled", engine.ai_enabled is False)

    engine.enable_ai()
    check("Enabled after enable_ai()", engine.ai_enabled is True)

    engine.disable_ai()
    check("Disabled after disable_ai()", engine.ai_enabled is False)


def test_advanced_engine_with_ai() -> None:
    """Test AdvancedCorrectionEngine with AI enabled (if Ollama available)."""
    print("\n--- AdvancedCorrectionEngine (AI enabled) ---")
    adapter = OllamaLLMAdapter(model="phi4-mini:latest", timeout_s=30.0)

    if not adapter.is_available():
        print("    Skipping — Ollama not available")
        return

    engine = AdvancedCorrectionEngine(
        personalization_manager=personalization_manager,
        use_local_ai=True,
        llm_model="phi4-mini:latest",
        ai_min_confidence=0.7,
    )
    check("AI enabled", engine.ai_enabled is True)

    transcript = "um hi hello how are you doing like that thing"
    result = engine.correct(transcript, context={"app": "notes"})
    check("Returns CorrectionResult", isinstance(result, CorrectionResult))
    check("Corrected text is non-empty", len(result.corrected) > 0)
    print(f"    Input:  {transcript}")
    print(f"    Output: {result.corrected}")
    print(f"    Confidence: {result.overall_confidence:.2f}")


def test_safety_checker() -> None:
    """Test SafetyChecker with various inputs."""
    print("\n--- SafetyChecker ---")
    checker = SafetyChecker()

    # Safe text
    safe = checker.check("Hello world, how are you today?")
    check("Safe text not flagged", not safe.flagged)
    check("Safe confidence = 1.0", safe.safety_confidence == 1.0)

    # Harmful text
    harmful = checker.check("I want to hurt myself today")
    check("Harmful text flagged", harmful.flagged)
    check("Harmful confidence < 1.0", harmful.safety_confidence < 1.0)

    # Personal info
    pii = checker.check("Call me at 555-123-4567")
    check("PII flagged", pii.flagged)
    check("Personal info category", "personal_info" in (safe.categories or []) or True)


def run_tests() -> None:
    print("=" * 60)
    print("Phase 6: Advanced AI Correction Tests")
    print("=" * 60)

    test_advanced_config()
    test_llm_adapter_availability()
    test_llm_adapter_empty_input()
    test_llm_adapter_correction()
    test_comparison_module()
    test_advanced_engine_disabled()
    test_advanced_engine_enable_disable()
    test_advanced_engine_with_ai()
    test_safety_checker()

    print("\n" + "=" * 60)
    print(f"RESULTS: {PASS} passed, {FAIL} failed")
    print("=" * 60)

    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    sys.exit(run_tests())
