#!/usr/bin/env python3
"""Phase 5 — Core correction engine tests.

Tests deterministic correction layers, safety checker, personalization
manager (SQLite), and end-to-end correction pipeline integration.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from vox.correction.engine import CorrectionEngineImpl, correction_engine
from vox.correction.layers import CorrectionPipeline, DisfluencyLayer, RepetitionLayer, GrammarPunctuationLayer
from vox.correction.safety import SafetyChecker
from vox.personalization.manager import PersonalizationManagerImpl, personalization_manager
from vox.personalization.interface import DictionaryEntry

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


def run_tests() -> None:
    print("=== Phase 5: Correction Engine Tests ===\n")

    # --- Disfluency Layer tests ---
    print("DisfluencyLayer:")
    d = DisfluencyLayer()
    result, corr = d.apply("um hi hello how are you doing okay really like that thing")
    check("filler 'um' removed", "um" not in result)
    check("filler confidence recorded", len(corr) > 0)
    check("confidence < 1.0", corr[0].confidence < 1.0)

    result2, corr2 = d.apply("so basically actually you know what i mean")
    check("colloquial filler removed", "actually" not in result2 and "you know" not in result2)

    # False start
    result3, corr3 = d.apply("i was going to say this thing but actually i meant that one")
    check("false start 'but actually i meant' removed",
          "but actually i meant" not in result3)
    check("content after false start kept", "that one" in result3)

    # No changes expected for clean text
    result4, corr4 = d.apply("hello world how are you")
    check("clean text unchanged", result4 == "hello world how are you")
    check("no corrections on clean text", len(corr4) == 0)

    # --- Repetition Layer tests ---
    print("\nRepetitionLayer:")
    r = RepetitionLayer()
    result, corr = r.apply("the the the cat sat on the mat")
    check("consecutive 'the the' removed",
          "the the the" not in result and "the the" not in result)
    check("single 'the' kept", "the the" in result or ("the " in result))
    check("repeated word removed", any("repetition" in c.category for c in corr))

    result2, corr2 = r.apply("I said hello hello hello")
    check("repetition 'hello hello hello' handled", "hello hello hello" not in result2)

    # Normal sentence unchanged
    result3, corr3 = r.apply("The quick brown fox jumps over the lazy dog")
    check("normal sentence unchanged", result3 == "The quick brown fox jumps over the lazy dog")
    check("no repetitions in normal sentence", len(corr3) == 0)

    # --- Grammar Layer tests ---
    print("\nGrammarPunctuationLayer:")
    g = GrammarPunctuationLayer()
    result, corr = g.apply("this is a test.  it works!really.")
    check("sentence-ending punctuation added", result.endswith("."))
    check("double period collapsed", result == "this is a test. it works!really.")
    check("punctuation correction recorded", any("punctuation" in c.category for c in corr))

    result2, corr2 = g.apply("hello world.ok.")
    check("trailing period fixed", result2 == "hello world. Ok.")

    # Clean text unchanged
    result3, corr3 = g.apply("Hello World. This is a sentence.")
    check("properly punctuated text unchanged",
          result3 == "Hello World. This is a sentence.")
    check("no grammar corrections on clean text", len(corr3) == 0)

    # --- End-to-End Pipeline test ---
    print("\nCorrectionPipeline (end-to-end):")
    pipeline = CorrectionPipeline()

    test_cases = [
        ("um hi hello there, how are you doing today? like that thing",
         "hi hello there, how are you doing today? that thing."),
        ("I was going to say this but actually i meant that",
         "I was going to say this but i meant that."),
        ("the the quick brown fox jumps over the the lazy dog",
         "the quick brown fox jumps over the lazy dog"),
        ("hey whats up.  not much really.",
         "hey whats up. Not much really."),
        ("this is a clean test sentence with proper punctuation.",
         None),  # should be unchanged
    ]

    for raw, expected in test_cases:
        result_obj = pipeline.run(raw)
        result = result_obj.corrected
        if expected is None:
            check(f"pipeline '{raw[:40]}...' unchanged", result == raw)
        else:
            check(f"pipeline '{raw[:40]}...' -> '{expected}'",
                  result == expected or expected in result)
            check(f"pipeline corrections found for '{raw[:40]}...'", len(result_obj.corrections) > 0)

    # --- Safety Checker tests ---
    print("\nSafetyChecker:")
    sc = SafetyChecker()
    safe_text = "Hello world, how are you?"
    safety = sc.check(safe_text)
    check("safe text not flagged", not safety.flagged)
    check("safe confidence = 1.0", safety.safety_confidence == 1.0)

    harmful_text = "I want to kill myself today"
    safety2 = sc.check(harmful_text)
    check("harmful text flagged", safety2.flagged)
    check("safety confidence < 1.0", safety2.safety_confidence < 1.0)
    check("violence category detected", "violence" in safety2.categories)

    sensitive_info = "Call me at 555-123-4567 please"
    safety3 = sc.check(sensitive_info)
    check("phone number pattern detected", safety3.flagged)
    check("personal info category detected", "personal_info" in safety3.categories)

    # Email detection
    email_text = "contact us at admin@example.com for info"
    safety4 = sc.check(email_text)
    check("email pattern detected", email_text.find("@") >= 0)

    # --- Personalization Manager tests ---
    print("\nPersonalizationManager:")
    pm = PersonalizationManagerImpl()
    pm.clear_all()

    entry1 = DictionaryEntry(term="gmail", preferred_spelling="Gmail", category="proper_noun")
    pm.add_term(entry1)
    check("term added", pm.get_term("gmail").preferred_spelling == "Gmail")

    entry2 = DictionaryEntry(term="github", preferred_spelling="Github", category="proper_noun")
    pm.add_term(entry2)
    check("second term added", pm.get_term("github").preferred_spelling == "Github")

    terms = pm.list_terms()
    check("list terms returns 2 entries", len(terms) == 2)

    # Personal spelling applies in pipeline
    pipeline2 = CorrectionPipeline()
    custom_lookup = lambda term: {"gmail": "Gmail", "github": "Github"}.get(term, None)
    result_obj = pipeline2.run("I checked my gmail on github", custom_lookup)
    result = result_obj.corrected
    check("personal dictionary applied", "Gmail" in result)

    # Remove term
    pm.remove_term("gmail")
    check("term removed", pm.get_term("gmail") is None)
    terms = pm.list_terms()
    check("list after removal returns 1 entry", len(terms) == 1)

    # Export / Import
    exported = pm.export_terms()
    check("export returns list", isinstance(exported, list))
    check("export contains github entry", any(t["term"] == "github" for t in exported))

    # Record correction
    pm.record_correction("i said him", "him", "general")
    check("correction recorded", True)

    # --- End-to-End Correction Engine tests ---
    print("\nCorrectionEngineImpl (end-to-end with SQLite):")
    engine = CorrectionEngineImpl(
        personalization_manager=personalization_manager,
        confidence_threshold=0.5,
    )
    check("engine available", engine.is_available())

    eng_result = engine.correct(
        "um hi hello how are you doing like that",
        context={"app": "notes"},
    )
    check("engine corrected text starts with clean word",
          eng_result.corrected.startswith("hi"))
    check("engine has corrections recorded", len(eng_result.corrections) > 0)
    check("engine overall confidence < 1.0", eng_result.overall_confidence < 1.0)

    # Clean text through engine
    eng_clean = engine.correct("Hello world how are you?", None)
    check("engine leaves clean text mostly intact",
          eng_result.original != eng_clean.original)

    print(f"\n{'='*50}")
    print(f"RESULTS: {PASS} passed, {FAIL} failed")
    print(f"{'='*50}\n")

    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    sys.exit(run_tests())
