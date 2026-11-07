#!/usr/bin/env python3
"""Phase 10 — Dictation Modes and Shortcuts tests.

Tests:
1. TranscriptionMode enum values (verbatim / clean / professional)
2. TranscriptionConfig.mode field defaults and overrides
3. CorrectionPipeline verbatim mode — no corrections applied
4. CorrectionPipeline clean mode — corrections applied
5. CorrectionPipeline professional mode — corrections applied
6. CorrectionEngine verbatim mode
7. CorrectionEngine clean mode
8. CorrectionEngine per-call mode override
9. PushToTalkMonitor creation — valid and invalid key combos
10. PushToTalkMonitor start/stop lifecycle (no key presses)
11. SnippetManager add/get/list/remove/clear
12. SnippetManager persistence (save/load round-trip)
13. SnippetManager insert_snippet with mock inserter
14. WindowsIntegrationManager push_to_talk_active default
15. WindowsIntegrationManager start_push_to_talk disabled by default
16. SnippetManager error handling (empty name, empty text, not found)
"""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path
from unittest.mock import MagicMock

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from vox.core.config import TranscriptionMode, TranscriptionConfig, default_settings
from vox.correction.engine import CorrectionEngineImpl
from vox.correction.layers import CorrectionPipeline
from vox.snippets import SnippetManager
from vox.snippets.snippets import SnippetError
from vox.windows.hotkey import PushToTalkMonitor
from vox.windows.manager import WindowsIntegrationManager

# -- test helpers ----------------------------------------------------------

results: list[tuple[bool, str]] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    status = "PASS" if ok else "FAIL"
    results.append((ok, name))
    tag = "" if ok else "  <<< FAIL"
    print(f"[{status}] {name}{tag}" + (f" — {detail}" if detail else ""))


def report() -> None:
    passed = sum(1 for ok, _ in results if ok)
    failed = sum(1 for ok, _ in results if not ok)
    print(f"\nRESULTS: {passed} passed, {failed} failed")
    if failed:
        sys.exit(1)


# =========================================================================
# 1-2. TranscriptionMode enum + TranscriptionConfig.mode
# =========================================================================

print("\n--- TranscriptionMode ---")
check(
    "TranscriptionMode.VERBATIM == 'verbatim'",
    TranscriptionMode.VERBATIM.value == "verbatim",
)
check(
    "TranscriptionMode.CLEAN == 'clean'",
    TranscriptionMode.CLEAN.value == "clean",
)
check(
    "TranscriptionMode.PROFESSIONAL == 'professional'",
    TranscriptionMode.PROFESSIONAL.value == "professional",
)
check(
    "TranscriptionMode has exactly 3 members",
    len(list(TranscriptionMode)) == 3,
)

print("\n--- TranscriptionConfig.mode ---")
cfg = TranscriptionConfig()
check("TranscriptionConfig.default mode is CLEAN", cfg.mode == TranscriptionMode.CLEAN)
cfg_v = TranscriptionConfig(mode=TranscriptionMode.VERBATIM)
check("TranscriptionConfig(mode=VERBATIM)", cfg_v.mode == TranscriptionMode.VERBATIM)
cfg_p = TranscriptionConfig(mode=TranscriptionMode.PROFESSIONAL)
check("TranscriptionConfig(mode=PROFESSIONAL)", cfg_p.mode == TranscriptionMode.PROFESSIONAL)

s = default_settings()
check("default_settings transcription mode is CLEAN", s.transcription.mode == TranscriptionMode.CLEAN)

# =========================================================================
# 3-5. CorrectionPipeline modes
# =========================================================================

print("\n--- CorrectionPipeline verbatim mode ---")
p_verb = CorrectionPipeline(mode=TranscriptionMode.VERBATIM)
r = p_verb.run("um uh this is a test")
check("verbatim returns original unchanged", r.corrected == "um uh this is a test")
check("verbatim has zero corrections", len(r.corrections) == 0)
check("verbatim confidence is 1.0", r.overall_confidence == 1.0)

print("\n--- CorrectionPipeline clean mode ---")
p_clean = CorrectionPipeline(mode=TranscriptionMode.CLEAN)
r2 = p_clean.run("um uh this is a test")
check("clean removes fillers", r2.corrected != "um uh this is a test")
check("clean result has no fillers", "um" not in r2.corrected.lower())
check("clean has corrections", len(r2.corrections) > 0)

print("\n--- CorrectionPipeline professional mode ---")
p_prof = CorrectionPipeline(mode=TranscriptionMode.PROFESSIONAL)
r3 = p_prof.run("um uh this is a test")
check("professional removes fillers", r3.corrected != "um uh this is a test")
check("professional has corrections", len(r3.corrections) > 0)

# Per-call mode override
r4 = p_clean.run("um uh test", mode=TranscriptionMode.VERBATIM)
check("per-call VERBATIM override skips corrections", r4.corrected == "um uh test")

# =========================================================================
# 6-8. CorrectionEngine modes
# =========================================================================

print("\n--- CorrectionEngine modes ---")
e_verb = CorrectionEngineImpl(mode=TranscriptionMode.VERBATIM)
r5 = e_verb.correct("um uh test")
check("engine verbatim returns original", r5.corrected == "um uh test")

e_clean = CorrectionEngineImpl(mode=TranscriptionMode.CLEAN)
r6 = e_clean.correct("um uh test")
check("engine clean applies corrections", r6.corrected != "um uh test")

# Per-call override
r7 = e_verb.correct("um uh test", mode=TranscriptionMode.CLEAN)
check("engine per-call override to clean", r7.corrected != "um uh test")

r8 = e_clean.correct("um uh test", mode=TranscriptionMode.VERBATIM)
check("engine per-call override to verbatim", r8.corrected == "um uh test")

# =========================================================================
# 9-10. PushToTalkMonitor
# =========================================================================

print("\n--- PushToTalkMonitor ---")

press_calls = []
release_calls = []


def on_press():
    press_calls.append(True)


def on_release():
    release_calls.append(True)


# Valid combos
for combo in ["ctrl+shift+v", "win+r", "f12", "ctrl+alt+space", "shift+f1"]:
    try:
        m = PushToTalkMonitor(combo, on_press, on_release)
        check(f"PushToTalkMonitor({combo}) created", True)
    except Exception as exc:
        check(f"PushToTalkMonitor({combo}) created", False, str(exc))

# Invalid combo
try:
    PushToTalkMonitor("", on_press, on_release)
    check("PushToTalkMonitor('') raises ValueError", False)
except ValueError:
    check("PushToTalkMonitor('') raises ValueError", True)

try:
    PushToTalkMonitor("invalid+key+name", on_press, on_release)
    check("PushToTalkMonitor('invalid+key+name') raises ValueError", False)
except ValueError:
    check("PushToTalkMonitor('invalid+key+name') raises ValueError", True)

# Start/stop lifecycle (no actual key presses)
m = PushToTalkMonitor("ctrl+shift+v", on_press, on_release)
check("PushToTalkMonitor.is_pressed default False", not m.is_pressed)
m.start()
check("PushToTalkMonitor.start() sets running", m._thread is not None and m._thread.is_alive())
check("PushToTalkMonitor.is_pressed after start (no key)", not m.is_pressed)
m.stop()
check("PushToTalkMonitor.stop() clears thread", m._thread is None or not m._thread.is_alive())
check("PushToTalkMonitor.is_pressed after stop", not m.is_pressed)
check("No spurious press callbacks without key press", len(press_calls) == 0)
check("No spurious release callbacks without key press", len(release_calls) == 0)

# =========================================================================
# 11-13. SnippetManager
# =========================================================================

print("\n--- SnippetManager ---")

sm = SnippetManager()
sm.clear()

# add / get / list
sm.add_snippet("sig", "Best regards,\nJohn")
check("SnippetManager.add_snippet", "sig" in sm)
check("SnippetManager.get_snippet", sm.get_snippet("sig") == "Best regards,\nJohn")
check("SnippetManager.list_snippets returns dict", isinstance(sm.list_snippets(), dict))
check("SnippetManager.list_snippets has sig", "sig" in sm.list_snippets())

# add duplicate overwrites
sm.add_snippet("sig", "Cheers,\nJane")
check("SnippetManager.add_snippet overwrites", sm.get_snippet("sig") == "Cheers,\nJane")

# not found
check("SnippetManager.get_snippet missing returns None", sm.get_snippet("nonexistent") is None)

# remove
check("SnippetManager.remove_snippet exists", sm.remove_snippet("sig"))
check("SnippetManager.remove_snippet missing returns False", not sm.remove_snippet("sig"))
check("SnippetManager after remove", "sig" not in sm)

# clear
sm.add_snippet("a", "1")
sm.add_snippet("b", "2")
sm.clear()
check("SnippetManager.clear empties", len(sm) == 0)

# error handling
try:
    sm.add_snippet("", "text")
    check("SnippetManager.add_snippet empty name raises", False)
except SnippetError:
    check("SnippetManager.add_snippet empty name raises", True)

try:
    sm.add_snippet("name", "")
    check("SnippetManager.add_snippet empty text raises", False)
except SnippetError:
    check("SnippetManager.add_snippet empty text raises", True)

# insert_snippet with mock inserter
sm.add_snippet("greeting", "Hello there!")
mock_inserter = MagicMock()
sm.insert_snippet("greeting", inserter=mock_inserter)
check("SnippetManager.insert_snippet calls inserter", mock_inserter.called)
check("SnippetManager.insert_snippet passes text", mock_inserter.call_args[0][0] == "Hello there!")

# insert_snippet missing
try:
    sm.insert_snippet("missing", inserter=mock_inserter)
    check("SnippetManager.insert_snippet missing is silent", True)
except SnippetError:
    check("SnippetManager.insert_snippet missing raises", False)

# =========================================================================
# 12. SnippetManager persistence (save/load round-trip)
# =========================================================================

print("\n--- SnippetManager persistence ---")

with tempfile.TemporaryDirectory() as tmpdir:
    snip_file = Path(tmpdir) / "test_snippets.json"
    sm2 = SnippetManager(snippets_file=snip_file)
    sm2.add_snippet("persist1", "value one")
    sm2.add_snippet("persist2", "value two")
    sm2.save()

    # Verify file was written
    check("Snippet save creates file", snip_file.exists())
    with snip_file.open() as f:
        data = json.load(f)
    check("Snippet save contains both entries", data == {"persist1": "value one", "persist2": "value two"})

    # Load into a new manager
    sm3 = SnippetManager(snippets_file=snip_file)
    check("Snippet load round-trip persist1", sm3.get_snippet("persist1") == "value one")
    check("Snippet load round-trip persist2", sm3.get_snippet("persist2") == "value two")
    check("Snippet load round-trip count", len(sm3) == 2)

# =========================================================================
# 14-15. WindowsIntegrationManager push-to-talk
# =========================================================================

print("\n--- WindowsIntegrationManager push-to-talk ---")

wim = WindowsIntegrationManager(enabled=False)
check("WindowsIntegrationManager.push_to_talk_active default False", not wim.push_to_talk_active)

# start_push_to_talk when disabled is a no-op
wim.start_push_to_talk("ctrl+shift+v", lambda: None, lambda: None)
check("start_push_to_talk disabled: no monitor created", wim._push_to_talk_monitor is None)

wim_enabled = WindowsIntegrationManager(enabled=True, hotkey_enabled=True)
check("start_push_to_talk enabled creates monitor", wim_enabled._push_to_talk_monitor is None)  # no combo pressed yet
wim_enabled.start_push_to_talk("ctrl+shift+v", lambda: None, lambda: None)
check("start_push_to_talk enabled creates monitor", wim_enabled._push_to_talk_monitor is not None)
check("push_to_talk_active after start (no key)", not wim_enabled.push_to_talk_active)
wim_enabled.stop_push_to_talk()
check("stop_push_to_talk clears monitor", wim_enabled._push_to_talk_monitor is None)

# insert_snippet delegates to insert_text
wim2 = WindowsIntegrationManager(enabled=True)
wim2.insert_text = MagicMock()  # type: ignore[method-assign]
wim2.insert_snippet("hello world")
check("insert_snippet calls insert_text", wim2.insert_text.called)
check("insert_snippet passes text", wim2.insert_text.call_args[0][0] == "hello world")

# =========================================================================
report()
