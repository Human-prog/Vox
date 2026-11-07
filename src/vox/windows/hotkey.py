"""Phase 9 — Global hotkey management via Win32 RegisterHotKey.

Registers system-wide keyboard shortcuts (e.g. Ctrl+Shift+V) that trigger
dictation start/stop. Uses a dedicated thread with a Win32 message pump so
hotkeys work globally even when Project Vox doesn't have a focused window.

Design principles:
- No keylogging: only the registered hotkey is captured, never all keys
- Configurable: key combo comes from settings (HotkeyConfig)
- Safe: hotkey registration failures are reported, never silently ignored
- Thread-safe: registration/unregistration from any thread
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wintypes
import threading
from typing import Callable, Optional

from vox.core.errors import WindowsIntegrationError
from vox.core.logging import get_logger

logger = get_logger("windows.hotkey")

# Win32 constants
WM_HOTKEY = 0x0312
MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
MOD_NOREPEAT = 0x4000

# Virtual key codes
VK_SPACE = 0x20
VK_ESCAPE = 0x1B
VK_RETURN = 0x0D
VK_TAB = 0x09
VK_BACK = 0x08
VK_DELETE = 0x2E
VK_LEFT = 0x25
VK_UP = 0x26
VK_RIGHT = 0x27
VK_DOWN = 0x28
VK_HOME = 0x24
VK_END = 0x23
VK_PRIOR = 0x21  # Page Up
VK_NEXT = 0x22   # Page Down
VK_INSERT = 0x2D
VK_F1 = 0x70
VK_F2 = 0x71
VK_F3 = 0x72
VK_F4 = 0x73
VK_F5 = 0x74
VK_F6 = 0x75
VK_F7 = 0x76
VK_F8 = 0x77
VK_F9 = 0x78
VK_F10 = 0x79
VK_F11 = 0x7A
VK_F12 = 0x7B

# Map of key names to virtual key codes
KEY_NAME_TO_VK: dict[str, int] = {
    "space": VK_SPACE,
    "esc": VK_ESCAPE,
    "escape": VK_ESCAPE,
    "enter": VK_RETURN,
    "return": VK_RETURN,
    "tab": VK_TAB,
    "backspace": VK_BACK,
    "delete": VK_DELETE,
    "left": VK_LEFT,
    "up": VK_UP,
    "right": VK_RIGHT,
    "down": VK_DOWN,
    "home": VK_HOME,
    "end": VK_END,
    "pageup": VK_PRIOR,
    "pagedown": VK_NEXT,
    "insert": VK_INSERT,
    "f1": VK_F1,
    "f2": VK_F2,
    "f3": VK_F3,
    "f4": VK_F4,
    "f5": VK_F5,
    "f6": VK_F6,
    "f7": VK_F7,
    "f8": VK_F8,
    "f9": VK_F9,
    "f10": VK_F10,
    "f11": VK_F11,
    "f12": VK_F12,
}

MODIFIER_NAMES: dict[str, int] = {
    "ctrl": MOD_CONTROL,
    "control": MOD_CONTROL,
    "shift": MOD_SHIFT,
    "alt": MOD_ALT,
    "win": MOD_WIN,
    "windows": MOD_WIN,
}

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32


def parse_key_combo(combo: str) -> tuple[int, int]:
    """Parse a key combo string like ``"ctrl+shift+v"``.

    Returns ``(modifiers, vk)`` suitable for ``RegisterHotKey``.

    Raises ``ValueError`` if the combo cannot be parsed.
    """
    parts = [p.strip().lower() for p in combo.split("+") if p.strip()]
    if not parts:
        raise ValueError(f"Empty key combo: {combo!r}")

    modifiers = 0
    key_name: Optional[str] = None

    for part in parts:
        if part in MODIFIER_NAMES:
            modifiers |= MODIFIER_NAMES[part]
        else:
            if key_name is not None:
                raise ValueError(
                    f"Multiple keys in combo: {combo!r} (already have {key_name!r})"
                )
            key_name = part

    if key_name is None:
        raise ValueError(f"No key specified in combo: {combo!r}")

    # Single letter/digit -> use ASCII code
    if len(key_name) == 1 and key_name.isalnum():
        vk = ord(key_name.upper())
    elif key_name in KEY_NAME_TO_VK:
        vk = KEY_NAME_TO_VK[key_name]
    else:
        raise ValueError(f"Unknown key: {key_name!r} in combo {combo!r}")

    return modifiers, vk


class GlobalHotkeyManager:
    """Manages global hotkeys via Win32 RegisterHotKey.

    Runs a dedicated thread with a message-only window that receives
    WM_HOTKEY messages and dispatches to registered callbacks.

    Parameters
    ----------
    enabled : bool
        Whether hotkey registration is active. When False, register_hotkey
        is a no-op (returns -1).
    """

    def __init__(self, enabled: bool = False) -> None:
        self._enabled = enabled
        self._thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()
        self._msg_ready = threading.Event()
        # Maps hotkey id -> (modifiers, vk, callback)
        self._callbacks: dict[int, tuple[int, int, Callable[[], None]]] = {}
        # Pending registrations before pump starts: list of (key_combo, callback)
        self._pending: list[tuple[str, Callable[[], None]]] = []
        self._next_id = 1
        self._lock = threading.Lock()
        self._hwnd: Optional[int] = None

    @property
    def enabled(self) -> bool:
        return self._enabled

    def start(self) -> None:
        """Start the hotkey message pump thread."""
        if not self._enabled:
            logger.debug("Hotkey manager disabled — not starting message pump")
            return
        if self._thread is not None and self._thread.is_alive():
            return

        self._stop_event.clear()
        self._thread = threading.Thread(
            target=self._message_pump, name="vox-hotkey", daemon=True
        )
        self._thread.start()
        # Wait for the message pump to be ready before returning
        self._msg_ready.wait(timeout=5.0)
        logger.info("Global hotkey manager started")

    def stop(self) -> None:
        """Stop the hotkey message pump and unregister all hotkeys."""
        self._stop_event.set()
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=5.0)
        self._thread = None
        self._hwnd = None
        self._callbacks.clear()
        self._next_id = 1
        logger.info("Global hotkey manager stopped")

    def register_hotkey(self, key_combo: str, callback: Callable[[], None]) -> int:
        """Register a global hotkey.

        Parameters
        ----------
        key_combo : str
            Key combination like ``"ctrl+shift+v"``.
        callback : callable
            Function called when the hotkey is pressed.

        Returns
        -------
        int
            Hotkey id (>= 1) on success, -1 if disabled or failed.
        """
        if not self._enabled:
            logger.debug("Hotkey manager disabled — not registering %s", key_combo)
            return -1

        try:
            modifiers, vk = parse_key_combo(key_combo)
        except ValueError as exc:
            logger.error("Invalid key combo %s: %s", key_combo, exc)
            return -1

        with self._lock:
            hotkey_id = self._next_id
            self._next_id += 1

            if self._hwnd is not None:
                try:
                    if user32.RegisterHotKey(self._hwnd, hotkey_id, modifiers, vk):
                        self._callbacks[hotkey_id] = (modifiers, vk, callback)
                        logger.info(
                            "Registered hotkey id=%d combo=%s (mod=0x%X, vk=0x%X)",
                            hotkey_id, key_combo, modifiers, vk,
                        )
                        return hotkey_id
                    else:
                        err = ctypes.GetLastError()
                        logger.error(
                            "RegisterHotKey failed for %s: error %d", key_combo, err
                        )
                        return -1
                except Exception as exc:
                    logger.error("Exception registering hotkey %s: %s", key_combo, exc)
                    return -1
            else:
                # Message pump not yet running; queue for later
                self._pending.append((key_combo, callback))
                logger.warning(
                    "Hotkey %s queued (pump not started); id=%d",
                    key_combo, hotkey_id,
                )
                return hotkey_id

    def unregister_hotkey(self, hotkey_id: int) -> None:
        """Unregister a previously registered hotkey."""
        with self._lock:
            if self._hwnd is not None:
                try:
                    user32.UnregisterHotKey(self._hwnd, hotkey_id)
                except Exception as exc:
                    logger.warning("UnregisterHotKey failed for id=%d: %s", hotkey_id, exc)
            self._callbacks.pop(hotkey_id, None)

    # -- internal ----------------------------------------------------------

    def _message_pump(self) -> None:
        """Thread entry: creates a message-only window and runs GetMessage."""
        try:
            self._run_message_pump()
        except Exception as exc:
            logger.exception("Hotkey message pump crashed: %s", exc)
        finally:
            self._msg_ready.set()
            self._stop_event.set()

    def _run_message_pump(self) -> None:
        """Create a message-only window and dispatch WM_HOTKEY messages."""
        # WNDPROC callback type
        WNDPROC = ctypes.WINFUNCTYPE(
            wintypes.LRESULT,
            wintypes.HWND,
            wintypes.UINT,
            wintypes.WPARAM,
            wintypes.LPARAM,
        )

        @WNDPROC
        def wnd_proc(hwnd, msg, wparam, lparam):
            if msg == WM_HOTKEY:
                hotkey_id = wparam
                entry = self._callbacks.get(hotkey_id)
                if entry is not None:
                    # entry is (modifiers, vk, callback)
                    callback = entry[2]
                    try:
                        callback()
                    except Exception as exc:
                        logger.error("Hotkey callback raised: %s", exc)
                return 0
            elif msg == 0x0002:  # WM_DESTROY
                user32.PostQuitMessage(0)
                return 0
            return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

        # Register a window class
        hinst = kernel32.GetModuleHandleW(None)
        class_name = "VoxHotkeyWindow"

        wnd_class = wintypes.WNDCLASSEXW()
        wnd_class.cbSize = ctypes.sizeof(wnd_class)
        wnd_class.lpfnWndProc = wnd_proc
        wnd_class.hInstance = hinst
        wnd_class.lpszClassName = class_name

        if not user32.RegisterClassExW(ctypes.byref(wnd_class)):
            err = ctypes.GetLastError()
            if err != 1410:  # ERROR_CLASS_ALREADY_EXISTS
                raise WindowsIntegrationError(
                    f"Failed to register window class: error {err}"
                )

        # Create message-only window (HWND_MESSAGE = -3)
        hwnd = user32.CreateWindowExW(
            0,
            class_name,
            "Vox Hotkey Sink",
            0,  # WS_OVERLAPPED
            0, 0, 0, 0,
            wintypes.HWND(-3),  # HWND_MESSAGE
            None,
            hinst,
            None,
        )

        if hwnd == 0:
            err = ctypes.GetLastError()
            raise WindowsIntegrationError(
                f"Failed to create message window: error {err}"
            )

        with self._lock:
            self._hwnd = hwnd

        # Register any hotkeys queued before the pump started
        with self._lock:
            pending = list(self._pending)
            self._pending.clear()

        for key_combo, callback in pending:
            try:
                modifiers, vk = parse_key_combo(key_combo)
                # Re-assign id (pending ids were already assigned but registration
                # was deferred). We re-register with a fresh id.
                new_id = self._next_id
                self._next_id += 1
                if user32.RegisterHotKey(self._hwnd, new_id, modifiers, vk):
                    self._callbacks[new_id] = (modifiers, vk, callback)
                    logger.info(
                        "Registered deferred hotkey id=%d combo=%s",
                        new_id, key_combo,
                    )
                else:
                    err = ctypes.GetLastError()
                    logger.error(
                        "Deferred RegisterHotKey failed for %s: error %d",
                        key_combo, err,
                    )
            except ValueError as exc:
                logger.error("Invalid deferred key combo %s: %s", key_combo, exc)

        self._msg_ready.set()

        # Message loop
        msg = wintypes.MSG()
        while not self._stop_event.is_set():
            result = user32.GetMessageW(ctypes.byref(msg), None, 0, 0)
            if result == 0:  # WM_QUIT
                break
            if result == -1:
                err = ctypes.GetLastError()
                logger.error("GetMessage failed: error %d", err)
                break
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))

        # Cleanup
        with self._lock:
            for hotkey_id in list(self._callbacks.keys()):
                try:
                    user32.UnregisterHotKey(hwnd, hotkey_id)
                except Exception:
                    pass
            self._hwnd = None
            self._callbacks.clear()

        user32.DestroyWindow(hwnd)
        user32.UnregisterClassW(class_name, hinst)


# Singleton instance (disabled by default — opt-in feature).
global_hotkey_manager = GlobalHotkeyManager(enabled=False)


# ============================================================================
# Push-to-talk monitor
# ============================================================================

# GetAsyncKeyState: high bit (0x8000) set means key is currently down.
_KEY_DOWN_MASK = 0x8000


def _vk_for_combo(combo: str) -> list[int]:
    """Return the list of virtual key codes for a key combo.

    For ``\"ctrl+shift+v"`` this returns ``[VK_CONTROL, VK_SHIFT, VK_V]``.
    Modifiers map to their VK codes; single letters/digits use ASCII.
    """
    parts = [p.strip().lower() for p in combo.split("+") if p.strip()]
    if not parts:
        raise ValueError(f"Empty key combo: {combo!r}")

    vks: list[int] = []
    for part in parts:
        if part in MODIFIER_NAMES:
            # Map modifier names to their VK codes
            mod_to_vk = {
                "ctrl": 0x11,   # VK_CONTROL
                "control": 0x11,
                "shift": 0x10,  # VK_SHIFT
                "alt": 0x12,    # VK_MENU
                "win": 0x5B,    # VK_LWIN
                "windows": 0x5B,
            }
            vks.append(mod_to_vk[part])
        else:
            if len(part) == 1 and part.isalnum():
                vks.append(ord(part.upper()))
            elif part in KEY_NAME_TO_VK:
                vks.append(KEY_NAME_TO_VK[part])
            else:
                raise ValueError(f"Unknown key: {part!r} in combo {combo!r}")
    return vks


class PushToTalkMonitor:
    """Polls ``GetAsyncKeyState`` to detect push-to-talk key press/release.

    Unlike ``RegisterHotKey`` (press only), this monitor detects both key-down
    and key-up edges so that holding the push-to-talk key records continuously
    and releasing it stops recording.

    Parameters
    ----------
    key_combo : str
        Key combination like ``\"ctrl+shift+v"``.
    on_press : callable
        Called when all keys in the combo are first pressed (edge).
    on_release : callable
        Called when any key in the combo is released (edge).
    poll_interval_s : float
        Seconds between key-state polls (default 0.05 = 50 ms).
    """

    def __init__(
        self,
        key_combo: str,
        on_press: Callable[[], None],
        on_release: Callable[[], None],
        poll_interval_s: float = 0.05,
    ) -> None:
        try:
            self._vks = _vk_for_combo(key_combo)
        except ValueError as exc:
            raise ValueError(f"Invalid push-to-talk combo {key_combo!r}: {exc}") from exc
        self._on_press = on_press
        self._on_release = on_release
        self._poll_interval_s = poll_interval_s
        self._running = False
        self._thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()
        self._pressed = False
        self._lock = threading.Lock()

    @property
    def is_pressed(self) -> bool:
        with self._lock:
            return self._pressed

    def start(self) -> None:
        """Begin polling key state in a background thread."""
        if self._running:
            return
        self._stop_event.clear()
        self._running = True
        self._thread = threading.Thread(
            target=self._poll_loop, name="vox-push-to-talk", daemon=True
        )
        self._thread.start()
        logger.debug("Push-to-talk monitor started for vks=%s", self._vks)

    def stop(self) -> None:
        """Stop the polling thread."""
        if not self._running:
            return
        self._running = False
        self._stop_event.set()
        if self._thread is not None:
            self._thread.join(timeout=2.0)
        self._thread = None
        with self._lock:
            self._pressed = False
        logger.debug("Push-to-talk monitor stopped")

    def _poll_loop(self) -> None:
        while self._running and not self._stop_event.is_set():
            # All keys must be held down for push-to-talk to be active.
            all_down = all(
                bool(user32.GetAsyncKeyState(vk) & _KEY_DOWN_MASK) for vk in self._vks
            )
            with self._lock:
                was_pressed = self._pressed
            if all_down and not was_pressed:
                with self._lock:
                    self._pressed = True
                try:
                    self._on_press()
                except Exception as exc:
                    logger.error("Push-to-talk on_press callback raised: %s", exc)
            elif not all_down and was_pressed:
                with self._lock:
                    self._pressed = False
                try:
                    self._on_release()
                except Exception as exc:
                    logger.error("Push-to-talk on_release callback raised: %s", exc)
            self._stop_event.wait(self._poll_interval_s)
