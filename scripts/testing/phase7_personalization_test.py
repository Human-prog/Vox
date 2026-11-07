#!/usr/bin/env python3
"""Phase 7 — Personal Dictionary and Learning tests.

Tests:
1. CorrectionLearner: suggestion generation from recorded corrections
2. CorrectionSuggestion: data structure integrity
3. CorrectionPreferences: auto-apply logic per category
4. Approve suggestion flow: suggestion -> personal dictionary entry
5. Integration: engine.should_auto_apply with preferences
6. Edge cases: empty corrections, below-threshold patterns
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from vox.correction.engine import CorrectionEngineImpl
from vox.personalization.manager import PersonalizationManagerImpl, personalization_manager
from vox.personalization.learning import (
    CorrectionLearner,
    CorrectionPreferences,
    CorrectionSuggestion,
)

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


def test_correction_preferences() -> None:
    """Test CorrectionPreferences defaults and auto_apply logic."""
    print("\n--- CorrectionPreferences ---")
    prefs = CorrectionPreferences()

    # Defaults
    check("auto_apply_fillers defaults True", prefs.auto_apply_fillers is True)
    check("auto_apply_repetitions defaults True", prefs.auto_apply_repetitions is True)
    check("auto_apply_grammar defaults True", prefs.auto_apply_grammar is True)
    check("auto_apply_personal_dict defaults True", prefs.auto_apply_personal_dict is True)
    check("show_suggestions defaults True", prefs.show_suggestions is True)

    # Auto-apply thresholds
    check("filler high confidence auto-applies",
          prefs.should_auto_apply("filler", 0.9))
    check("filler low confidence does not auto-apply",
          not prefs.should_auto_apply("filler", 0.3))
    check("repetition high confidence auto-applies",
          prefs.should_auto_apply("repetition", 0.9))
    check("grammar medium confidence auto-applies",
          prefs.should_auto_apply("grammar", 0.8))
    check("grammar low confidence does not auto-apply",
          not prefs.should_auto_apply("grammar", 0.3))

    # Category set
    cats = prefs.auto_apply_categories()
    check("filler in auto categories", "filler" in cats)
    check("disfluency in auto categories", "disfluency" in cats)
    check("repetition in auto categories", "repetition" in cats)
    check("punctuation in auto categories", "punctuation" in cats)
    check("personal_dict in auto categories", "personal_dict" in cats)

    # Disable auto-apply for fillers
    prefs2 = CorrectionPreferences(auto_apply_fillers=False)
    cats2 = prefs2.auto_apply_categories()
    check("filler removed when disabled", "filler" not in cats2)
    check("disfluency removed when disabled", "disfluency" not in cats2)
    check("repetition still present", "repetition" in cats2)


def test_learner_empty() -> None:
    """Test learner with no recorded corrections."""
    print("\n--- CorrectionLearner (empty) ---")
    pm = PersonalizationManagerImpl()
    pm.clear_all()
    learner = CorrectionLearner(pm, min_evidence=3, min_confidence=0.7)

    suggestions = learner.suggest_terms()
    check("No suggestions with no corrections", len(suggestions) == 0)


def test_learner_below_threshold() -> None:
    """Test learner with corrections below evidence threshold."""
    print("\n--- CorrectionLearner (below threshold) ---")
    pm = PersonalizationManagerImpl()
    pm.clear_all()
    learner = CorrectionLearner(pm, min_evidence=3, min_confidence=0.7)

    # Record fewer than min_evidence corrections
    for i in range(2):
        pm.record_correction("recieve", "receive", "general")

    suggestions = learner.suggest_terms()
    check("No suggestions below evidence threshold", len(suggestions) == 0)


def test_learner_above_threshold() -> None:
    """Test learner with corrections above evidence threshold."""
    print("\n--- CorrectionLearner (above threshold) ---")
    pm = PersonalizationManagerImpl()
    pm.clear_all()
    learner = CorrectionLearner(pm, min_evidence=3, min_confidence=0.7)

    # Record enough corrections to trigger suggestion
    for i in range(5):
        pm.record_correction("recieve", "receive", "general")

    suggestions = learner.suggest_terms()
    check("Suggestion generated above threshold", len(suggestions) > 0)
    if suggestions:
        s = suggestions[0]
        check("Suggestion term is 'recieve'", s.term == "recieve")
        check("Suggestion preferred is 'receive'", s.preferred_spelling == "receive")
        check("Suggestion confidence > 0", s.confidence > 0.0)
        check("Suggestion evidence count >= 3", s.evidence_count >= 3)
        check("Suggestion category is set", len(s.category) > 0)
        print(f"    Suggestion: {s.term} -> {s.preferred_spelling} "
              f"(conf={s.confidence:.2f}, cat={s.category}, ev={s.evidence_count})")


def test_learner_proper_noun_categorization() -> None:
    """Test that proper nouns are categorized correctly."""
    print("\n--- CorrectionLearner (proper noun categorization) ---")
    pm = PersonalizationManagerImpl()
    pm.clear_all()
    learner = CorrectionLearner(pm, min_evidence=3, min_confidence=0.7)

    for i in range(5):
        pm.record_correction("microsoft", "Microsoft", "general")

    suggestions = learner.suggest_terms()
    check("Proper noun suggestion generated", len(suggestions) > 0)
    if suggestions:
        check("Category is proper_noun", suggestions[0].category == "proper_noun")
        print(f"    Category: {suggestions[0].category}")


def test_approve_suggestion() -> None:
    """Test approving a suggestion adds it to the dictionary."""
    print("\n--- Approve suggestion ---")
    pm = PersonalizationManagerImpl()
    pm.clear_all()
    learner = CorrectionLearner(pm, min_evidence=3, min_confidence=0.7)

    for i in range(5):
        pm.record_correction("recieve", "receive", "general")

    suggestions = learner.suggest_terms()
    check("Suggestion exists", len(suggestions) > 0)
    if suggestions:
        learner.approve_suggestion(suggestions[0])
        entry = pm.get_term("recieve")
        check("Term added to dictionary", entry is not None)
        if entry:
            check("Preferred spelling correct", entry.preferred_spelling == "receive")
            check("Usage count set", entry.usage_count >= 3)
            print(f"    Entry: {entry.term} -> {entry.preferred_spelling} "
                  f"(cat={entry.category}, usage={entry.usage_count})")


def test_approve_with_category_override() -> None:
    """Test approving a suggestion with a category override."""
    print("\n--- Approve suggestion with category override ---")
    pm = PersonalizationManagerImpl()
    pm.clear_all()
    learner = CorrectionLearner(pm, min_evidence=3, min_confidence=0.7)

    for i in range(5):
        pm.record_correction("gpu", "GPU", "general")

    suggestions = learner.suggest_terms()
    check("Suggestion exists", len(suggestions) > 0)
    if suggestions:
        learner.approve_suggestion(suggestions[0], category="technical")
        entry = pm.get_term("gpu")
        check("Category overridden to technical",
              entry is not None and entry.category == "technical")


def test_engine_auto_apply() -> None:
    """Test engine.should_auto_apply with preferences."""
    print("\n--- Engine auto_apply integration ---")
    pm = PersonalizationManagerImpl()
    pm.clear_all()

    # Default preferences
    engine = CorrectionEngineImpl(personalization_manager=pm)
    check("Engine auto_apply filler high conf",
          engine.should_auto_apply("filler", 0.9))
    check("Engine auto_apply filler low conf",
          not engine.should_auto_apply("filler", 0.3))

    # Custom preferences
    prefs = CorrectionPreferences(
        auto_apply_fillers=False,
        confidence_threshold_fillers=0.95,
    )
    engine2 = CorrectionEngineImpl(
        personalization_manager=pm,
        preferences=prefs,
    )
    check("Custom prefs: filler disabled",
          not engine2.should_auto_apply("filler", 0.9))
    check("Custom prefs: filler below threshold",
          not engine2.should_auto_apply("filler", 0.9))
    check("Custom prefs: repetition still works",
          engine2.should_auto_apply("repetition", 0.9))

    # Preferences property
    check("Preferences property returns CorrectionPreferences",
          isinstance(engine.preferences, CorrectionPreferences))
    engine.preferences = prefs
    check("Preferences setter works", engine.preferences is prefs)


def test_learner_min_confidence() -> None:
    """Test learner respects min_confidence threshold."""
    print("\n--- CorrectionLearner (min_confidence) ---")
    pm = PersonalizationManagerImpl()
    pm.clear_all()

    # High min_confidence should filter out suggestions
    # (confidence formula caps at 0.99, so 0.999 filters everything)
    learner_strict = CorrectionLearner(pm, min_evidence=3, min_confidence=0.999)
    for i in range(5):
        pm.record_correction("recieve", "receive", "general")

    suggestions = learner_strict.suggest_terms()
    check("Strict confidence produces fewer/zero suggestions",
          len(suggestions) == 0)

    # Low min_confidence should allow suggestions
    learner_lenient = CorrectionLearner(pm, min_evidence=3, min_confidence=0.1)
    suggestions2 = learner_lenient.suggest_terms()
    check("Lenient confidence produces suggestions", len(suggestions2) > 0)


def test_record_and_learn() -> None:
    """Test record_and_learn convenience method."""
    print("\n--- record_and_learn ---")
    pm = PersonalizationManagerImpl()
    pm.clear_all()
    learner = CorrectionLearner(pm, min_evidence=3, min_confidence=0.7)

    suggestions = learner.record_and_learn("recieve", "receive", "general")
    check("Recorded single correction", len(suggestions) == 0)  # below threshold

    for i in range(4):
        learner.record_and_learn("recieve", "receive", "general")

    suggestions = learner.suggest_terms()
    check("Suggestion after enough records", len(suggestions) > 0)


def run_tests() -> None:
    print("=" * 60)
    print("Phase 7: Personal Dictionary and Learning Tests")
    print("=" * 60)

    test_correction_preferences()
    test_learner_empty()
    test_learner_below_threshold()
    test_learner_above_threshold()
    test_learner_proper_noun_categorization()
    test_approve_suggestion()
    test_approve_with_category_override()
    test_engine_auto_apply()
    test_learner_min_confidence()
    test_record_and_learn()

    print("\n" + "=" * 60)
    print(f"RESULTS: {PASS} passed, {FAIL} failed")
    print("=" * 60)

    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    sys.exit(run_tests())
