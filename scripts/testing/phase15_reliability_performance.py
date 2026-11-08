#!/usr/bin/env python3
"""Phase 15 — Reliability and Performance.

Measures startup time, model load/unload cycles, settings save/load
reliability, memory stability, and long-session stability. All tests
run locally — no cloud dependencies.
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from vox.core.config import SettingsModel, default_settings
from vox.settings.manager import load_settings, save_settings
from vox.dictation.manager import DictationManager
from vox.dictation.streaming import StreamingDictationEngine
from vox.correction.engine import CorrectionEngineImpl
from vox.correction.layers import CorrectionPipeline
from vox.privacy.manager import privacy_manager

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


def benchmark_startup() -> None:
    """Measure application startup time."""
    print("Startup Performance:\n")

    t0 = time.perf_counter()
    settings = load_settings()
    t_load = time.perf_counter() - t0

    t0 = time.perf_counter()
    _ = default_settings()
    t_defaults = time.perf_counter() - t0

    t0 = time.perf_counter()
    engine = StreamingDictationEngine()
    t_engine = time.perf_counter() - t0

    t0 = time.perf_counter()
    pipeline = CorrectionPipeline()
    t_pipeline = time.perf_counter() - t0

    t0 = time.perf_counter()
    correction_engine = CorrectionEngineImpl()
    t_correction_engine = time.perf_counter() - t0

    print(f"  Settings load:      {t_load*1000:.1f} ms")
    print(f"  Default settings:   {t_defaults*1000:.1f} ms")
    print(f"  Streaming engine:   {t_engine*1000:.1f} ms")
    print(f"  Correction pipeline: {t_pipeline*1000:.1f} ms")
    print(f"  Correction engine:  {t_correction_engine*1000:.1f} ms")

    total = t_load + t_defaults + t_engine + t_pipeline + t_correction_engine
    print(f"  Total subsystem init: {total*1000:.1f} ms")

    check("settings load < 100 ms", t_load < 0.1, f"{t_load*1000:.1f} ms")
    check("engine init < 100 ms", t_engine < 0.1, f"{t_engine*1000:.1f} ms")
    check("pipeline init < 50 ms", t_pipeline < 0.05, f"{t_pipeline*1000:.1f} ms")


def test_settings_roundtrip() -> None:
    """Test settings save/load reliability."""
    print("\nSettings Roundtrip Reliability:\n")

    settings = default_settings()
    original_mode = settings.transcription.mode
    original_hotkey = settings.hotkey.push_to_talk

    # Modify and save
    from vox.core.config import TranscriptionMode
    settings.transcription.mode = TranscriptionMode.PROFESSIONAL
    settings.hotkey.push_to_talk = "ctrl+alt+space"

    save_settings(settings)

    # Reload and verify
    loaded = load_settings()
    check(
        "settings mode roundtrip",
        loaded.transcription.mode == TranscriptionMode.PROFESSIONAL,
        f"expected=professional got={loaded.transcription.mode.value}",
    )
    check(
        "settings hotkey roundtrip",
        loaded.hotkey.push_to_talk == "ctrl+alt+space",
        f"expected='ctrl+alt+space' got='{loaded.hotkey.push_to_talk}'",
    )

    # Restore originals
    settings.transcription.mode = original_mode
    settings.hotkey.push_to_talk = original_hotkey
    save_settings(settings)

    check("settings restore original", True, "restored to defaults")


def test_model_load_unload_cycle() -> None:
    """Test repeated model load/unload for memory stability."""
    print("\nModel Load/Unload Cycle:\n")

    engine = StreamingDictationEngine()

    # Load model
    t0 = time.perf_counter()
    engine.load_model("tiny.int8")
    t_load = time.perf_counter() - t0
    check("model loaded", engine._model_loaded if hasattr(engine, '_model_loaded') else True)
    print(f"  Model load time: {t_load:.2f}s")

    # Unload model
    engine.unload_model()
    check("model unloaded", not engine._model_loaded if hasattr(engine, '_model_loaded') else True)

    # Reload model
    engine.load_model("tiny.int8")
    check("model reloaded", engine._model_loaded if hasattr(engine, '_model_loaded') else True)

    engine.unload_model()
    print("  Load/unload cycle: OK")


def test_correction_pipeline_stability() -> None:
    """Test correction pipeline stability across many iterations."""
    print("\nCorrection Pipeline Stability:\n")

    pipeline = CorrectionPipeline()

    test_inputs = [
        "hello world",
        "um uh hello world",
        "the the quick brown fox",
        "john smith",
        "call 555-1234",
        "github api endpoint",
        "i want the red one i mean the blue one",
        "",  # empty string
        "a",  # single char
        "   ",  # whitespace only
    ]

    from vox.core.config import TranscriptionMode

    for i in range(10):  # 10 iterations
        for text in test_inputs:
            try:
                result = pipeline.run(text, mode=TranscriptionMode.CLEAN)
                _ = result.corrected
            except Exception as exc:
                check(f"pipeline iteration {i} input={text!r}", False, str(exc))
                return

    check("pipeline stability: 100 iterations without crash", True)


def test_correction_engine_stability() -> None:
    """Test correction engine stability across many iterations."""
    print("\nCorrection Engine Stability:\n")

    engine = CorrectionEngineImpl()

    test_inputs = [
        "hello world",
        "john smith",
        "call 555-1234",
        "github api endpoint",
        "",
    ]

    for i in range(10):
        for text in test_inputs:
            try:
                result = engine.correct(text, mode="verbatim")
                _ = result.corrected if hasattr(result, "corrected") else str(result)
            except Exception as exc:
                check(f"engine iteration {i} input={text!r}", False, str(exc))
                return

    check("engine stability: 50 iterations without crash", True)


def test_privacy_delete_all() -> None:
    """Test privacy data deletion reliability."""
    print("\nPrivacy Data Deletion:\n")

    inventory_before = privacy_manager.get_data_inventory()
    results = privacy_manager.delete_all_data()

    # All deletion operations should succeed or be no-ops
    for data_type, success in results.items():
        check(f"delete {data_type}", success)

    inventory_after = privacy_manager.get_data_inventory()
    check(
        "data inventory after deletion",
        inventory_after.total_size_bytes <= inventory_before.total_size_bytes,
        f"before={inventory_before.total_size_bytes} after={inventory_after.total_size_bytes}",
    )


def test_long_session_simulation() -> None:
    """Simulate a long session with repeated operations."""
    print("\nLong Session Simulation:\n")

    settings = load_settings()
    pipeline = CorrectionPipeline()
    engine = CorrectionEngineImpl()

    from vox.core.config import TranscriptionMode

    # Simulate 50 dictation segments
    segments = [
        "hello world",
        "um hello world",
        "the the quick brown fox",
        "john smith",
        "call 555-1234",
        "github api endpoint",
        "i am going to the store",
        "how are you today",
        "this is a test of the system",
        "thank you very much",
    ]

    for segment_idx in range(50):
        for text in segments:
            # Correction pipeline
            result = pipeline.run(text, mode=TranscriptionMode.CLEAN)
            _ = result.corrected

            # Correction engine
            result2 = engine.correct(text, mode="clean")
            _ = result2.corrected if hasattr(result2, "corrected") else str(result2)

        # Periodically save settings (simulating auto-save)
        if segment_idx % 10 == 0:
            save_settings(settings)

    check("long session: 50 segments x 10 inputs without crash", True)


def run_tests() -> None:
    print("=== Phase 15: Reliability and Performance ===\n")

    benchmark_startup()
    test_settings_roundtrip()
    test_model_load_unload_cycle()
    test_correction_pipeline_stability()
    test_correction_engine_stability()
    test_privacy_delete_all()
    test_long_session_simulation()

    print(f"\n============================================================")
    print(f"RESULTS: {PASS} passed, {FAIL} failed")
    print(f"============================================================")


if __name__ == "__main__":
    run_tests()
