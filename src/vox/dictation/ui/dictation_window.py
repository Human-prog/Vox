"""PySide6 UI for the dictation app (Phase 12).

Main window with real-time transcription controls, mode selection,
transcript display, and personal dictionary integration.
"""

from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtWidgets import (
    QMainWindow,
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QPushButton,
    QLabel,
    QTextEdit,
    QComboBox,
    QGroupBox,
    QLineEdit,
    QToolBar,
    QStatusBar,
)
from PySide6.QtCore import Qt, Slot

# Make sure src is on the path when running standalone
if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from vox.core.debug_logging import debug_logger  # noqa: E402
from vox.personalization.interface import DictionaryEntry  # noqa: E402
from vox.core.config import TranscriptionMode  # noqa: E402


class DictationWindow(QMainWindow):
    """Main window for the real-time dictation app.

    Parameters
    ----------
    manager : DictationManager | None
        The dictation manager backend. If not provided, a new one is created.
    settings : SettingsModel | None
        Application settings. Provides default mode and UI preferences.
    parent : QWidget | None
        Parent widget.
    """

    def __init__(
        self,
        manager: "DictationManager | None" = None,
        settings: "SettingsModel | None" = None,
        parent=None,
    ):
        super().__init__(parent)
        self.setWindowTitle("Project Vox — Real-Time Dictation")
        self.resize(900, 700)

        # Core components (dependency injection)
        from vox.dictation.manager import DictationManager as _DM

        self.manager = manager or _DM(enabled=False)
        self.settings = settings
        self.debug_logger = debug_logger

        # UI layout
        central_widget = QWidget()
        self.setCentralWidget(central_widget)
        main_layout = QVBoxLayout(central_widget)

        # --- Top toolbar ---
        toolbar = QToolBar()
        self.addToolBar(toolbar)
        toolbar.setMovable(False)

        start_btn = QPushButton("🎤 Start Dictation")
        start_btn.setToolTip("Begin real-time transcription")
        start_btn.clicked.connect(self.start_dictation)
        toolbar.addWidget(start_btn)

        stop_btn = QPushButton("⏹ Stop Dictation")
        stop_btn.setToolTip("Pause and finalize transcription")
        stop_btn.clicked.connect(self.stop_dictation)
        toolbar.addWidget(stop_btn)

        mode_combo = QComboBox()
        mode_combo.addItems(["Verbatim", "Clean", "Professional"])
        mode_combo.setCurrentText("Clean")
        mode_combo.currentTextChanged.connect(self.change_mode)
        toolbar.addWidget(mode_combo)

        load_model_btn = QPushButton("Load tiny.int8 Model")
        load_model_btn.setToolTip("Load the ASR transcription model")
        load_model_btn.clicked.connect(self.load_model)
        toolbar.addWidget(load_model_btn)

        # --- Middle: transcript display ---
        transcript_group = QGroupBox("Live Transcript")
        transcript_layout = QVBoxLayout(transcript_group)
        self.transcript_text = QTextEdit()
        self.transcript_text.setReadOnly(True)
        self.transcript_text.setPlaceholderText("Start dictation to see live transcription...")
        transcript_layout.addWidget(self.transcript_text)
        main_layout.addWidget(transcript_group)

        # --- Bottom: controls ---
        bottom_layout = QHBoxLayout()

        # Mode selector (already in toolbar, but also here for convenience)
        mode_label = QLabel("Mode: Clean")
        mode_label.setStyleSheet("font-weight: bold")
        bottom_layout.addWidget(mode_label)

        # Start/Stop buttons (already in toolbar)
        bottom_layout.addStretch()

        # Personalization section
        personalization_group = QGroupBox("Personal Dictionary")
        personalization_layout = QVBoxLayout(personalization_group)

        self.personal_terms_edit = QLineEdit()
        self.personal_terms_edit.setPlaceholderText("e.g., 'gmail'")
        personalization_layout.addWidget(self.personal_terms_edit)

        term_buttons = QHBoxLayout()
        add_btn = QPushButton("Add Term")
        add_btn.clicked.connect(self.add_personal_term)
        term_buttons.addWidget(add_btn)

        clear_btn = QPushButton("Clear All")
        clear_btn.clicked.connect(self.clear_personal_terms)
        term_buttons.addWidget(clear_btn)

        personalization_layout.addLayout(term_buttons)
        bottom_layout.addWidget(personalization_group)

        # Settings section
        settings_group = QGroupBox("Debug Log")
        settings_layout = QVBoxLayout(settings_group)
        settings_layout.addWidget(QLabel("See console for debug output"))
        settings_layout.addStretch()
        bottom_layout.addWidget(settings_group)

        main_layout.addLayout(bottom_layout)

        # Status bar
        self.status_bar = QStatusBar()
        self.setStatusBar(self.status_bar)
        self.status_bar.showMessage("Ready — start dictation")

    # --- Actions ---

    @Slot()
    def load_model(self):
        """Load the ASR model."""
        self.debug_logger.info("Loading ASR model tiny.int8", "info")
        try:
            self.manager.load_model("tiny.int8")
            self.status_bar.showMessage("Model loaded — ready to dictate")
        except Exception as exc:
            self.debug_logger.error(f"Failed to load model: {exc}", "error")
            self.status_bar.showMessage(f"Model load failed: {exc}")

    @Slot()
    def start_dictation(self):
        """Start real-time dictation."""
        if not self.manager.is_loaded:
            self.status_bar.showMessage("Load model first")
            return
        if self.manager.is_running:
            self.status_bar.showMessage("Already dictating")
            return

        # Wire callbacks to update UI
        self.manager.set_callbacks(
            on_partial=self._on_partial,
            on_final=self._on_final,
        )
        self.debug_logger.info("Starting dictation", "info")
        self.manager.start()
        self.status_bar.showMessage("Dictation started — speak now")

    @Slot()
    def stop_dictation(self):
        """Stop dictation."""
        if not self.manager.is_running:
            self.status_bar.showMessage("Not dictating")
            return
        self.manager.stop()
        self.status_bar.showMessage("Dictation stopped")

    @Slot(str)
    def change_mode(self, mode_text: str):
        """Change the correction mode."""
        mode_map = {
            "Verbatim": TranscriptionMode.VERBATIM,
            "Clean": TranscriptionMode.CLEAN,
            "Professional": TranscriptionMode.PROFESSIONAL,
        }
        self.manager.mode = mode_map[mode_text]
        self.mode_label.setText(f"Mode: {mode_text}")
        self.debug_logger.info(f"Mode set to {mode_text}", "info")
        self.status_bar.showMessage(f"Mode set to {mode_text}")

    @Slot()
    def add_personal_term(self):
        """Add a term to the personal dictionary."""
        term = self.personal_terms_edit.text().strip()
        if not term:
            self.status_bar.showMessage("Enter a term first")
            return
        if self.personalization.get_term(term):
            self.status_bar.showMessage(f"'{term}' already in dictionary")
            return
        entry = DictionaryEntry(
            term=term,
            preferred_spelling=term,
            category="proper_noun",
        )
        self.personalization.add_term(entry)
        self.personal_terms_edit.clear()
        self.debug_logger.info(f"Added term: {term}", "info")
        self.status_bar.showMessage(f"Added term: {term}")

    @Slot()
    def clear_personal_terms(self):
        """Clear the personal dictionary."""
        self.personalization.clear_all()
        self.debug_logger.info("Cleared personal dictionary", "info")
        self.status_bar.showMessage("Personal dictionary cleared")

    def _on_partial(self, raw_text: str):
        """Handle partial transcript from engine."""
        self.update_partial(raw_text)
        self.debug_logger.debug(f"Partial: {raw_text}", "debug")

    def _on_final(self, raw_text: str, corrected_text: str):
        """Handle final transcript from engine."""
        self.update_final(raw_text, corrected_text)
        self.debug_logger.info(
            f"Final: raw='{raw_text}' corrected='{corrected_text}'",
            "info",
        )
        self.status_bar.showMessage("Segment finalized")

    # -- Public update methods (called by VoxApp callbacks) ----------------

    def update_partial(self, raw_text: str) -> None:
        """Update the transcript display with a partial result."""
        self.transcript_text.setPlainText(raw_text)

    def update_final(self, raw_text: str, corrected_text: str) -> None:
        """Update the transcript display with a final result."""
        display = f"{raw_text}\n→ {corrected_text}\n---\n"
        current = self.transcript_text.toPlainText()
        self.transcript_text.setPlainText(current + display)



if __name__ == "__main__":
    from PySide6.QtWidgets import QApplication

    app = QApplication(sys.argv)
    window = DictationWindow()
    window.show()
    sys.exit(app.exec())