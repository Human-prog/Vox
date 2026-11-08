"""PySide6 floating overlay window for recording state (Phase 13).

Displays a small always-on-top window showing the current dictation
state (ready / recording / processing / completed / error). Positioned
in the bottom-right corner of the screen. Opt-in and disabled by default.
"""

from __future__ import annotations

from PySide6.QtWidgets import QWidget, QLabel, QVBoxLayout
from PySide6.QtCore import Qt, QTimer

from vox.windows.interface import OverlayState


class OverlayWindow(QWidget):
    """Small always-on-top overlay showing recording state.

    The overlay is a frameless, always-on-top window positioned in the
    bottom-right corner of the screen. Its background color changes
    based on the current recording state.
    """

    STATE_STYLES: dict[str, str] = {
        "ready": (
            "background-color: #008000; color: white; "
            "font-size: 16px; font-weight: bold;"
        ),
        "recording": (
            "background-color: #FF0000; color: white; "
            "font-size: 16px; font-weight: bold;"
        ),
        "processing": (
            "background-color: #FFA500; color: white; "
            "font-size: 16px; font-weight: bold;"
        ),
        "completed": (
            "background-color: #0000FF; color: white; "
            "font-size: 16px; font-weight: bold;"
        ),
        "error": (
            "background-color: #800080; color: white; "
            "font-size: 16px; font-weight: bold;"
        ),
    }

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowFlags(
            Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.resize(220, 70)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)

        self.label = QLabel("Ready")
        self.label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.label.setStyleSheet(
            "font-size: 16px; font-weight: bold; color: white;"
        )
        layout.addWidget(self.label)

        # Auto-hide timer for "completed" state
        self._timer = QTimer(self)
        self._timer.timeout.connect(self.hide)
        self._timer.setSingleShot(True)

    def show_state(self, state: OverlayState) -> None:
        """Update overlay with the given state."""
        if state.error:
            self._set_state("error", state.message or "Error")
        elif state.processing:
            self._set_state("processing", state.message or "Processing")
        elif state.recording:
            self._set_state("recording", state.message or "Recording")
        elif state.completed:
            self._set_state("completed", state.message or "Done")
            self._timer.start(1500)  # Auto-hide after 1.5s
        elif state.ready:
            self._set_state("ready", state.message or "Ready")
        else:
            self.hide()

    def _set_state(self, state_key: str, message: str) -> None:
        self.label.setText(message)
        self.label.setStyleSheet(
            "font-size: 16px; font-weight: bold; color: white;"
        )
        self.setStyleSheet(self.STATE_STYLES.get(state_key, ""))
        self.show()

    def hide(self) -> None:
        self._timer.stop()
        super().hide()
