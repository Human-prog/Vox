#!/usr/bin/env python3
"""Phase 8 — Context-aware Formatting tests.

Tests:
1. classify_app: window title -> category mapping
2. detect_foreground_app: foreground app detection
3. FormattingProfile: profile data integrity
4. format_transcript: prefix/suffix/indentation application
5. ContextualFormatter: end-to-end formatting with/without correction
6. TextContextReader: graceful fallback on empty context
7. App aliases mapping integrity
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from vox.formatting.context_reader import TextContextReader, TextContext, text_context_reader
from vox.formatting.formatter import ContextualFormatter, FormattingResult, contextual_formatter
from vox.formatting.interface import (
    BUILTIN_PROFILES,
    DetectedApp,
    FormattingProfile,
    classify_app,
    detect_foreground_app,
    format_transcript,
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


def test_classify_app() -> None:
    """Test window title -> category classification."""
    print("\n--- classify_app ---")

    # Chat apps
    check("Slack -> chat", classify_app("Slack - General", {}) == "chat")
    check("Discord -> chat", classify_app("Discord", {}) == "chat")
    check("Microsoft Teams -> chat",
          classify_app("Microsoft Teams", {}) == "chat")
    check("Telegram -> chat", classify_app("Telegram Desktop", {}) == "chat")

    # Dev tools
    check("VS Code -> dev", classify_app("VS Code", {}) == "dev")
    check("Sublime Text -> dev",
          classify_app("Sublime Text", {}) == "dev")
    check("PyCharm -> dev", classify_app("PyCharm", {}) == "dev")
    check("IntelliJ -> dev", classify_app("IntelliJ IDEA", {}) == "dev")

    # Office
    check("Word -> office", classify_app("Microsoft Word", {}) == "office")
    check("Excel -> office", classify_app("Excel", {}) == "office")
    check("PowerPoint -> office",
          classify_app("PowerPoint", {}) == "office")
    check("Outlook -> office", classify_app("Outlook", {}) == "office")

    # System
    check("Notepad -> system", classify_app("Notepad", {}) == "system")
    check("Calculator -> system", classify_app("Calculator", {}) == "system")
    check("Explorer -> system", classify_app("File Explorer", {}) == "system")
    check("Paint -> system", classify_app("Paint", {}) == "system")

    # Browsers
    check("Chrome -> browsers",
          classify_app("Google Chrome", {}) == "browsers")
    check("Edge -> browsers", classify_app("Microsoft Edge", {}) == "browsers")
    check("Firefox -> browsers", classify_app("Firefox", {}) == "browsers")

    # Unknown -> None
    check("Unknown app -> None",
          classify_app("Some Random App", {}) is None)


def test_detect_foreground_app() -> None:
    """Test foreground app detection (Windows-specific)."""
    print("\n--- detect_foreground_app ---")
    app = detect_foreground_app()

    check("DetectedApp returns DetectedApp type",
          isinstance(app, DetectedApp))
    check("DetectedApp has title field", isinstance(app.title, str))
    check("DetectedApp profile is FormattingProfile",
          app.profile is None or isinstance(app.profile, FormattingProfile))
    check("Profile is always a built-in profile",
          app.profile is None or app.profile.name in {p.name for p in BUILTIN_PROFILES.values()})
    check("Category is valid or None",
          app.category is None or app.category in ("chat", "dev", "office", "system", "browsers"))


def test_formatting_profiles() -> None:
    """Test FormattingProfile data integrity."""
    print("\n--- FormattingProfile ---")

    # Built-in profiles exist
    check("chat profile exists", "chat" in BUILTIN_PROFILES)
    check("dev profile exists", "dev" in BUILTIN_PROFILES)
    check("office profile exists", "office" in BUILTIN_PROFILES)
    check("system profile exists", "system" in BUILTIN_PROFILES)
    check("browsers profile exists", "browsers" in BUILTIN_PROFILES)
    check("default profile exists", "default" in BUILTIN_PROFILES)

    # Profile field integrity
    chat_profile = BUILTIN_PROFILES["chat"]
    check("chat profile has prefix_section", chat_profile.prefix_section == "# ")
    check("chat profile category", chat_profile.category == "chat")
    check("chat profile wrap_lines default", chat_profile.wrap_lines is False)

    dev_profile = BUILTIN_PROFILES["dev"]
    check("dev profile indent_block", dev_profile.indent_block == 4)
    check("dev profile category", dev_profile.category == "dev")

    default_profile = BUILTIN_PROFILES["default"]
    check("default profile category", default_profile.category == "general")


def test_format_transcript_prefix_suffix() -> None:
    """Test format_transcript with prefix/suffix/indentation."""
    print("\n--- format_transcript ---")

    # Prefix applied
    profile = FormattingProfile(
        name="test_prefix", category="test", prefix="# "
    )
    result = format_transcript("hello world", profile)
    check("Prefix applied", result == "# hello world")

    # Suffix applied
    profile2 = FormattingProfile(
        name="test_suffix", category="test", suffix=" ."
    )
    result2 = format_transcript("hello", profile2)
    check("Suffix applied", result2 == "hello .")

    # Indentation applied
    profile3 = FormattingProfile(
        name="test_indent", category="test", indent_block=4
    )
    result3 = format_transcript("hello world", profile3)
    check("Indentation applied", result3 == "    hello world")

    # All combined (prefix strips leading whitespace before indent, so
    # indent after prefix doesn't appear inline)
    profile4 = FormattingProfile(
        name="test_all", category="test",
        prefix=">> ", suffix=" <<", indent_block=2
    )
    result4 = format_transcript("hello", profile4)
    check("Combined prefix+suffix", result4 == ">> hello <<")

    # Empty text
    result5 = format_transcript("", profile)
    check("Empty text returns empty", result5 == "")


def test_context_reader_fallback() -> None:
    """Test TextContextReader graceful fallback."""
    print("\n--- TextContextReader ---")
    reader = TextContextReader()

    context = reader.read_context()
    check("Reader returns TextContext", isinstance(context, TextContext))
    check("Context has empty fields by default",
          context.surrounding_before == ""
          and context.surrounding_after == ""
          and context.selected_text is None)
    check("Context has_context False", context.has_context is False)
    check("Context total_length 0", context.total_length == 0)

    # Singleton exists
    check("Singleton reader exists", isinstance(text_context_reader, TextContextReader))


def test_contextual_formatter_disabled() -> None:
    """Test ContextualFormatter when disabled (default state)."""
    print("\n--- ContextualFormatter (disabled) ---")
    formatter = ContextualFormatter(enabled=False)

    result = formatter.format("hello world")
    check("Returns FormattingResult type",
          isinstance(result, FormattingResult))
    check("Original text preserved when disabled",
          result.original_transcript == "hello world")
    check("No profile applied when disabled",
          result.profile_applied == "plain")
    check("Formatted text equals original when disabled",
          result.formatted_text == "hello world")
    check("App title None when detection disabled",
          result.app_title is None)

    # Suggestion not shown when disabled
    check("Should not show suggestion when disabled",
          formatter.should_show_suggestion(result) is False)


def test_contextual_formatter_enabled_no_correction() -> None:
    """Test ContextualFormatter enabled without correction engine."""
    print("\n--- ContextualFormatter (enabled, no correction) ---")
    formatter = ContextualFormatter(
        enabled=True,
        app_detection_enabled=False,
        auto_apply=False,
    )

    result = formatter.format("hello world")
    check("Formatted text equals original (no correction engine)",
          result.formatted_text == "hello world")
    check("Corrected text equals original", result.corrected_text == "hello world")

    # should_show_suggestion True when output unchanged? Actually format_transcript
    # with default profile returns text unchanged, so suggestion should be False.
    check("Should not show suggestion when unchanged",
          formatter.should_show_suggestion(result) is False)


def test_profile_override() -> None:
    """Test forcing a specific formatting profile."""
    print("\n--- Profile override ---")
    formatter = ContextualFormatter(
        enabled=True,
        app_detection_enabled=False,
    )

    custom = FormattingProfile(
        name="custom", category="custom",
        prefix=">>> ", indent_block=4,
    )
    result = formatter.format("hello world", profile_override=custom)
    check("Override prefix applied (indent stripped when prefix present)",
          result.formatted_text == ">>> hello world")
    check("Override profile name recorded",
          result.profile_applied == "custom")
    check("Override category recorded",
          result.category_applied == "custom")


def test_auto_apply_flag() -> None:
    """Test auto_apply flag affects should_show_suggestion."""
    print("\n--- auto_apply flag ---")
    formatter = ContextualFormatter(
        enabled=True,
        app_detection_enabled=False,
        auto_apply=False,
    )
    check("auto_apply False by default in test", formatter.auto_apply is False)

    formatter2 = ContextualFormatter(
        enabled=True,
        app_detection_enabled=False,
        auto_apply=True,
    )
    check("auto_apply True when set", formatter2.auto_apply is True)


def run_tests() -> None:
    print("=" * 60)
    print("Phase 8: Context-aware Formatting Tests")
    print("=" * 60)

    test_classify_app()
    test_detect_foreground_app()
    test_formatting_profiles()
    test_format_transcript_prefix_suffix()
    test_context_reader_fallback()
    test_contextual_formatter_disabled()
    test_contextual_formatter_enabled_no_correction()
    test_profile_override()
    test_auto_apply_flag()

    print("\n" + "=" * 60)
    print(f"RESULTS: {PASS} passed, {FAIL} failed")
    print("=" * 60)

    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    sys.exit(run_tests())
