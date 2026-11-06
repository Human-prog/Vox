"""Abstract interface for Windows integration.

Handles global hotkeys, the floating overlay, text insertion into other
applications, and focus preservation. Kept in a separate module so
Windows-specific code never leaks into the core pipeline.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol, runtime_checkable


@dataclass
class OverlayState:
    ready: bool = False
    recording: bool = False
    processing: bool = False
    completed: bool = False
    error: bool = False
    message: str = ""


@runtime_checkable
class WindowsIntegration(Protocol):
    """Any Windows integration implementation must follow this protocol."""

    def register_hotkey(self, key_combo: str, callback) -> int:
        """Register a global hotkey. Returns a hotkey id."""

    def unregister_hotkey(self, hotkey_id: int) -> None:
        """Unregister a previously registered hotkey."""

    def show_overlay(self, state: OverlayState) -> None:
        """Update the floating recording indicator."""

    def hide_overlay(self) -> None:
        """Hide the floating overlay."""

    def insert_text(self, text: str) -> None:
        """Insert text into the currently focused Windows text field."""

    def get_foreground_app(self) -> str:
        """Return the identity of the foreground application (opt-in context)."""
