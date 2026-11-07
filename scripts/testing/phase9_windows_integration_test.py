#!/usr/bin/env python3
"""Phase 9 — Windows Integration tests.

Tests:
1. parse_key_combo: key combo string -> Win32 modifiers + VK
2. FocusManager: capture / verify / clear lifecycle
3. TextInserter: clipboard-based + SendInput insertion (mocked where needed)
4. OverlayState: data integrity
5. FloatingOverlay: enable/disable, show/hide/destroy
6. WindowsIntegrationManager: protocol compliance
7. GlobalHotkeyManager: init, enabled/disabled states
"""

from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from vox.core.errors import WindowsIntegrationError
from vox.windows.focus import FocusManager, focus_manager
from vox.windows.hotkey import (
    GlobalHotkeyManager,
    parse_key_combo,
    global_hotkey_manager,
)
from vox.windows.insertion import TextInserter, text_inserter
from vox.windows.manager import (
    WindowsIntegrationManager,
    windows_integration,
)
from vox.windows.interface import OverlayState, WindowsIntegration
from vox.windows.overlay import (
    FloatingOverlay,
    floating_overlay,
    STATE_COLORS,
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


# =====================================================================
# 1. parse_key_combo
# =====================================================================
def test_parse_key_combo() -> None:
    print("\n--- parse_key_combo ---")

    # ctrl+shift+v -> MOD_CONTROL | MOD_SHIFT = 0x6
    mod, vk = parse_key_combo("ctrl+shift+v")
    check("ctrl+shift+v modifiers", mod == 0x0006)
    check("ctrl+shift+v key", vk == ord("V"))

    # ctrl+alt+space
    mod, vk = parse_key_combo("ctrl+alt+space")
    check("ctrl+alt+space modifiers", mod == 0x0003)
    check("ctrl+alt+space key", vk == 0x20)

    # f12 alone
    mod, vk = parse_key_combo("f12")
    check("f12 modifiers", mod == 0)
    check("f12 key", vk == 0x7B)

    # shift+f1
    mod, vk = parse_key_combo("shift+f1")
    check("shift+f1 modifiers", mod == 0x0004)
    check("shift+f1 key", vk == 0x70)

    # win+r
    mod, vk = parse_key_combo("win+r")
    check("win+r modifiers", mod == 0x0008)
    check("win+r key", vk == ord("R"))

    # Case insensitive
    mod2, vk2 = parse_key_combo("CTRL+SHIFT+V")
    check("Case insensitive", mod2 == 0x0006 and vk2 == ord("V"))

    # Spaces around +
    mod3, vk3 = parse_key_combo("ctrl + shift + v")
    check("Spaces around +", mod3 == 0x0006 and vk3 == ord("V"))

    # Invalid: modifier only (no key)
    try:
        parse_key_combo("ctrl")
        check("Modifier-only raises ValueError", False)
    except ValueError:
        check("Modifier-only raises ValueError", True)

    # Invalid: empty string
    try:
        parse_key_combo("")
        check("Empty string raises ValueError", False)
    except ValueError:
        check("Empty string raises ValueError", True)

    # Invalid: unknown key
    try:
        parse_key_combo("ctrl+unknownkey")
        check("Unknown key raises ValueError", False)
    except ValueError:
        check("Unknown key raises ValueError", True)

    # Invalid: multiple keys
    try:
        parse_key_combo("a+b")
        check("Multiple keys raises ValueError", False)
    except ValueError:
        check("Multiple keys raises ValueError", True)


# =====================================================================
# 2. FocusManager
# =====================================================================
def test_focus_manager() -> None:
    print("\n--- FocusManager ---")
    fm = FocusManager()

    # Initially no capture
    check("No capture initially", fm.verify() is False)

    # Capture returns HWND (may be 0 if no foreground window)
    hwnd = fm.capture()
    check("Capture returns int or None", hwnd is None or isinstance(hwnd, int))

    # After capture, verify should match (same process, no focus change)
    if hwnd is not None:
        check("Verify after capture returns True", fm.verify() is True)
    else:
        check("Verify with no capture returns False", fm.verify() is False)

    # Verify with explicit hwnd
    if hwnd is not None:
        check("Verify with explicit matching hwnd", fm.verify(hwnd) is True)
        check("Verify with wrong hwnd returns False", fm.verify(999999) is False)

    # Clear
    fm.clear()
    check("Verify after clear returns False", fm.verify() is False)

    # Restore with no capture returns False
    check("Restore with no capture returns False", fm.restore() is False)

    # Singleton exists
    check("focus_manager singleton exists", isinstance(focus_manager, FocusManager))


# =====================================================================
# 3. TextInserter
# =====================================================================
def test_text_inserter() -> None:
    print("\n--- TextInserter ---")
    inserter = TextInserter(use_clipboard=True, restore_delay_s=0.01)

    # Empty text is a no-op
    try:
        inserter.insert("")
        check("Empty text is no-op", True)
    except Exception:
        check("Empty text is no-op", False)

    # Singleton exists
    check("text_inserter singleton exists", isinstance(text_inserter, TextInserter))

    # Test with mocked clipboard + SendInput
    with patch.object(inserter, "_insert_via_clipboard") as mock_clip:
        inserter.insert("hello world")
        check("Clipboard path called for non-empty text", mock_clip.called)

    with patch.object(inserter, "_insert_via_clipboard") as mock_clip:
        with patch.object(inserter, "_insert_via_sendinput") as mock_si:
            mock_clip.side_effect = Exception("clipboard fail")
            inserter.insert("fallback test")
            check("Falls back to SendInput on clipboard failure", mock_si.called)

    # Both fail -> WindowsIntegrationError
    with patch.object(inserter, "_insert_via_clipboard") as mock_clip:
        with patch.object(inserter, "_insert_via_sendinput") as mock_si:
            mock_clip.side_effect = Exception("clipboard fail")
            mock_si.side_effect = Exception("sendinput fail")
            try:
                inserter.insert("should fail")
                check("Raises WindowsIntegrationError when both fail", False)
            except WindowsIntegrationError:
                check("Raises WindowsIntegrationError when both fail", True)
            except Exception:
                check("Raises WindowsIntegrationError when both fail", False)


# =====================================================================
# 4. OverlayState
# =====================================================================
def test_overlay_state() -> None:
    print("\n--- OverlayState ---")
    state = OverlayState()
    check("Default: no states active", not any([state.ready, state.recording, state.processing, state.completed, state.error]))
    check("Default: empty message", state.message == "")

    state.recording = True
    state.message = "Listening..."
    check("Recording state", state.recording is True)
    check("Message set", state.message == "Listening...")

    state2 = OverlayState(ready=True, message="Ready")
    check("Constructor args", state2.ready is True and state2.message == "Ready")


# =====================================================================
# 5. FloatingOverlay
# =====================================================================
def test_floating_overlay() -> None:
    print("\n--- FloatingOverlay ---")
    overlay = FloatingOverlay(enabled=False)
    check("Disabled by default", overlay.enabled is False)

    # Show when disabled should be no-op
    overlay.show(OverlayState(recording=True, message="Recording"))
    check("Show when disabled is no-op (no crash)", True)

    overlay.hide()
    check("Hide when disabled is no-op (no crash)", True)

    overlay.destroy()
    check("Destroy when disabled is no-op (no crash)", True)

    # Singleton exists
    check("floating_overlay singleton exists", isinstance(floating_overlay, FloatingOverlay))

    # State colors exist
    check("STATE_COLORS has recording", "recording" in STATE_COLORS)
    check("STATE_COLORS has ready", "ready" in STATE_COLORS)
    check("STATE_COLORS has processing", "processing" in STATE_COLORS)
    check("STATE_COLORS has completed", "completed" in STATE_COLORS)
    check("STATE_COLORS has error", "error" in STATE_COLORS)


# =====================================================================
# 6. WindowsIntegrationManager
# =====================================================================
def test_windows_integration_manager() -> None:
    print("\n--- WindowsIntegrationManager ---")
    wim = WindowsIntegrationManager(enabled=False)

    # Disabled: all operations are no-ops or return defaults
    check("enabled False", wim._enabled is False)
    check("register_hotkey returns -1 when disabled", wim.register_hotkey("ctrl+shift+v", lambda: None) == -1)
    check("get_foreground_app returns '' when disabled", wim.get_foreground_app() == "")

    # Overlay show/hide when disabled
    wim.show_overlay(OverlayState(recording=True))
    check("show_overlay when disabled is no-op", True)
    wim.hide_overlay()
    check("hide_overlay when disabled is no-op", True)

    # insert_text when disabled
    try:
        wim.insert_text("hello")
        check("insert_text when disabled is no-op", True)
    except Exception:
        check("insert_text when disabled is no-op", False)

    # start/stop when disabled
    try:
        wim.start()
        check("start when disabled is no-op", True)
    except Exception:
        check("start when disabled is no-op", False)
    wim.stop()
    check("stop when disabled is no-op", True)

    # Protocol compliance
    check("Implements WindowsIntegration protocol", isinstance(wim, WindowsIntegration))

    # Singleton exists
    check("windows_integration singleton exists", isinstance(windows_integration, WindowsIntegrationManager))


# =====================================================================
# 7. GlobalHotkeyManager
# =====================================================================
def test_global_hotkey_manager() -> None:
    print("\n--- GlobalHotkeyManager ---")
    ghm = GlobalHotkeyManager(enabled=False)
    check("enabled False", ghm.enabled is False)

    # register_hotkey when disabled returns -1
    result = ghm.register_hotkey("ctrl+shift+v", lambda: None)
    check("register_hotkey disabled returns -1", result == -1)

    ghm.stop()
    check("stop when not started is no-op", True)

    # Singleton exists
    check("global_hotkey_manager singleton exists", isinstance(global_hotkey_manager, GlobalHotkeyManager))


def run_tests() -> None:
    print("=" * 60)
    print("Phase 9: Windows Integration Tests")
    print("=" * 60)

    test_parse_key_combo()
    test_focus_manager()
    test_text_inserter()
    test_overlay_state()
    test_floating_overlay()
    test_windows_integration_manager()
    test_global_hotkey_manager()

    print("\n" + "=" * 60)
    print(f"RESULTS: {PASS} passed, {FAIL} failed")
    print("=" * 60)

    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    sys.exit(run_tests())
