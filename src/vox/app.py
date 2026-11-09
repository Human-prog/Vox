"""VoxApp — Application shell for Project Vox (Phase 13).

Coordinates all subsystems:

- Settings persistence (load/save via SQLite)
- PySide6 UI window (DictationWindow)
- Dictation engine backend (DictationManager)
- Windows integration (hotkeys, overlay, focus verification)
- System tray icon

All features are opt-in and disabled by default. Nothing records keys,
monitors the clipboard continuously, or sends data outside the process.
"""

from __future__ import annotations

import sys
from typing import Optional

from PySide6.QtWidgets import QApplication, QSystemTrayIcon, QMenu
from PySide6.QtGui import QIcon, QAction
from PySide6.QtCore import QTimer

from vox.admin.console import AdminConsole  # noqa: E402
from vox.core.config import SettingsModel
from vox.core.debug_logging import debug_logger
from vox.core.logging import get_logger
from vox.dictation.manager import DictationManager
from vox.dictation.streaming import PartialTranscript, FinalTranscript
from vox.settings.manager import load_settings, save_settings
from vox.windows.manager import WindowsIntegrationManager, windows_integration
from vox.windows.interface import OverlayState

logger = get_logger("vox.app")


class VoxApp:
    """Main application shell.

    Coordinates:

    - Settings persistence
    - PySide6 UI window
    - Dictation engine (backend)
    - Windows integration (hotkeys, overlay, focus)
    - System tray

    Lifecycle::

        app = VoxApp()
        app.initialize()
        exit_code = app.run()
        app.shutdown()
    """

    def __init__(self) -> None:
        self._settings: Optional[SettingsModel] = None
        self._qt_app: Optional[QApplication] = None
        self._window = None  # type: ignore[assignment]  # DictationWindow
        self._overlay = None  # type: ignore[assignment]  # OverlayWindow
        self._tray = None  # type: ignore[assignment]  # QSystemTrayIcon
        self._manager = DictationManager(enabled=False)
        self._admin_console = None  # type: ignore[assignment]  # AdminConsole
        self._wi: WindowsIntegrationManager = windows_integration
        self._hotkey_id: Optional[int] = None

    # -- lifecycle ----------------------------------------------------------

    def initialize(self) -> None:
        """Initialize all subsystems in dependency order."""
        # 1. Load settings
        self._settings = load_settings()
        debug_logger.info("VoxApp initialized with settings", "info")

        # 2. Create Qt application
        self._qt_app = QApplication(sys.argv)
        self._qt_app.setApplicationName("Project Vox")
        self._qt_app.setQuitOnLastWindowClosed(False)

        # 3. Create UI window (lazy import to avoid circular imports)
        from vox.dictation.ui.dictation_window import DictationWindow

        self._window = DictationWindow(
            manager=self._manager,
            settings=self._settings,
        )

        # 4. Create overlay window (lazy import)
        from vox.dictation.ui.overlay_window import OverlayWindow

        self._overlay = OverlayWindow()

        # 4.5. Create admin console (lazy import)
        self._admin_console = AdminConsole(
            manager=self._manager,
            settings=self._settings,
        )

        # 5. Wire dictation callbacks to UI
        self._manager.set_callbacks(
            on_partial=self._on_partial,
            on_final=self._on_final,
        )

        # 6. Setup system tray
        self._setup_tray()

        # 7. Setup Windows integration hotkeys
        self._setup_hotkeys()

        # 8. Show window
        self._window.show()

        # 9. Set overlay to ready state
        self._overlay.show_state(
            OverlayState(ready=True, message="Ready")
        )

    def run(self) -> int:
        """Run the Qt application event loop."""
        if self._qt_app is None:
            raise RuntimeError("Call initialize() before run()")
        return self._qt_app.exec()

    def shutdown(self) -> None:
        """Shutdown all subsystems and save settings."""
        # Save settings
        if self._settings is not None:
            try:
                save_settings(self._settings)
            except Exception as exc:  # pragma: no cover - defensive
                logger.warning("Failed to save settings on shutdown: %s", exc)

        # Stop dictation if running
        if self._manager.is_running:
            self._manager.stop()

        # Close admin console if open
        if self._admin_console is not None:
            try:
                self._admin_console.close()
            except Exception:  # pragma: no cover - defensive
                pass

        # Stop Windows integration
        try:
            self._wi.stop()
        except Exception as exc:  # pragma: no cover - defensive
            logger.warning("Error stopping Windows integration: %s", exc)

        # Quit Qt app
        if self._qt_app is not None:
            self._qt_app.quit()

        debug_logger.info("VoxApp shutdown complete", "info")

    # -- dictation callbacks ------------------------------------------------

    def _on_partial(self, raw_text: str) -> None:
        """Handle partial transcript from the dictation engine."""
        if self._window is not None:
            self._window.update_partial(raw_text)
        if self._overlay is not None:
            self._overlay.show_state(
                OverlayState(recording=True, message=raw_text[:40])
            )

    def _on_final(self, raw_text: str, corrected_text: str) -> None:
        """Handle final transcript from the dictation engine."""
        if self._window is not None:
            self._window.update_final(raw_text, corrected_text)
        if self._overlay is not None:
            self._overlay.show_state(
                OverlayState(completed=True, message="Done")
            )

    # -- hotkeys ------------------------------------------------------------

    def _setup_hotkeys(self) -> None:
        """Register global hotkeys from settings."""
        if not self._wi._enabled:
            return

        combo = self._settings.hotkey.push_to_talk if self._settings else "ctrl+shift+v"
        self._hotkey_id = self._wi.register_dictation_toggle(
            combo, self._toggle_dictation
        )

    def _toggle_dictation(self) -> None:
        """Toggle dictation on/off via global hotkey."""
        if self._manager.is_running:
            self._manager.stop()
            if self._overlay is not None:
                self._overlay.show_state(
                    OverlayState(ready=True, message="Ready")
                )
        else:
            self._manager.start()
            if self._overlay is not None:
                self._overlay.show_state(
                    OverlayState(recording=True, message="Recording")
                )

    def _show_admin_console(self) -> None:
        """Show the admin console window."""
        if self._admin_console is not None:
            self._admin_console.show()
            self._admin_console.raise_()
            self._admin_console.activateWindow()

    # -- system tray --------------------------------------------------------

    def _setup_tray(self) -> None:
        """Create system tray icon and context menu."""
        if self._qt_app is None:
            return

        self._tray = QSystemTrayIcon()
        self._tray.setIcon(QIcon())

        menu = QMenu()

        show_action = QAction("Show", self._qt_app)
        show_action.triggered.connect(self._window.show)
        menu.addAction(show_action)

        admin_action = QAction("Admin Console", self._qt_app)
        admin_action.triggered.connect(self._show_admin_console)
        menu.addAction(admin_action)

        menu.addSeparator()

        quit_action = QAction("Quit", self._qt_app)
        quit_action.triggered.connect(self.shutdown)
        menu.addAction(quit_action)

        self._tray.setContextMenu(menu)
        self._tray.show()


def main() -> int:
    """Application entry point.

    Returns the process exit code.
    """
    app = VoxApp()
    app.initialize()
    try:
        return app.run()
    finally:
        app.shutdown()


if __name__ == "__main__":
    sys.exit(main())
