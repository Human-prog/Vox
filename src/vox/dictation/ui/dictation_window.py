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
    QListWidget,
    QCheckBox,
)
from PySide6.QtCore import Qt, Slot

# Make sure src is on the path when running standalone
if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from vox.core.debug_logging import debug_logger  # noqa: E402
from vox.personalization.interface import DictionaryEntry  # noqa: E402
from vox.personalization.manager import PersonalizationManagerImpl  # noqa: E402
from vox.core.config import TranscriptionMode  # noqa: E402
from vox.settings.manager import load_settings, save_settings  # noqa: E402
from vox.privacy.manager import privacy_manager  # noqa: E402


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
        self.personalization = PersonalizationManagerImpl()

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
        self.mode_label = QLabel("Mode: Clean")
        self.mode_label.setStyleSheet("font-weight: bold")
        bottom_layout.addWidget(self.mode_label)

        # Start/Stop buttons (already in toolbar)
        bottom_layout.addStretch()

        # Personalization section
        personalization_group = QGroupBox("Personal Dictionary")
        personalization_layout = QVBoxLayout(personalization_group)

        self.personal_terms_edit = QLineEdit()
        self.personal_terms_edit.setPlaceholderText("e.g., 'gmail'")
        personalization_layout.addWidget(self.personal_terms_edit)

        # Terms list display
        self.terms_list = QListWidget()
        self.terms_list.setMaximumHeight(100)
        self._refresh_terms_list()
        personalization_layout.addWidget(self.terms_list)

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
        settings_group = QGroupBox("Settings")
        settings_layout = QVBoxLayout(settings_group)

        # Mode setting
        mode_row = QHBoxLayout()
        mode_row.addWidget(QLabel("Correction mode:"))
        self.settings_mode_combo = QComboBox()
        self.settings_mode_combo.addItems(["Verbatim", "Clean", "Professional"])
        self.settings_mode_combo.setCurrentText(
            self.settings.transcription.mode.value if self.settings else "Clean"
        )
        self.settings_mode_combo.currentTextChanged.connect(self._on_settings_mode_changed)
        mode_row.addWidget(self.settings_mode_combo)
        settings_layout.addLayout(mode_row)

        # Hotkey setting
        hotkey_row = QHBoxLayout()
        hotkey_row.addWidget(QLabel("Hotkey:"))
        self.settings_hotkey_edit = QLineEdit()
        self.settings_hotkey_edit.setPlaceholderText("e.g., ctrl+shift+v")
        self.settings_hotkey_edit.setText(
            self.settings.hotkey.push_to_talk if self.settings else "ctrl+shift+v"
        )
        hotkey_row.addWidget(self.settings_hotkey_edit)
        settings_layout.addLayout(hotkey_row)

        # Opt-in toggles (from SettingsModel)
        toggle_row = QHBoxLayout()
        self.correction_cb = QCheckBox("Correction enabled")
        self.correction_cb.setChecked(
            self.settings.correction.enabled if self.settings else True
        )
        self.app_detection_cb = QCheckBox("App detection")
        self.app_detection_cb.setChecked(
            self.settings.privacy.app_detection if self.settings else False
        )
        self.local_ai_cb = QCheckBox("Local AI (Ollama)")
        self.local_ai_cb.setChecked(
            self.settings.correction.use_local_ai if self.settings else False
        )
        toggle_row.addWidget(self.correction_cb)
        toggle_row.addWidget(self.app_detection_cb)
        toggle_row.addWidget(self.local_ai_cb)
        settings_layout.addLayout(toggle_row)

        # Save button
        save_btn = QPushButton("Save Settings")
        save_btn.clicked.connect(self.save_settings)
        settings_layout.addWidget(save_btn)

        # Privacy section
        privacy_group = QGroupBox("Privacy & Data")
        privacy_layout = QVBoxLayout(privacy_group)

        self.privacy_info_label = QLabel()
        self.privacy_info_label.setWordWrap(True)
        self._refresh_privacy_info()
        privacy_layout.addWidget(self.privacy_info_label)

        delete_btn = QPushButton("Delete All My Data")
        delete_btn.setStyleSheet(
            "QPushButton { color: #cc0000; font-weight: bold; }"
        )
        delete_btn.setToolTip(
            "Irreversibly delete all stored settings, personal dictionary, "
            "correction history, and logs. Nothing is uploaded — data is simply "
            "removed from this machine."
        )
        delete_btn.clicked.connect(self.delete_all_data)
        privacy_layout.addWidget(delete_btn)

        retain_btn = QPushButton("Enforce Retention Policies")
        retain_btn.clicked.connect(self.enforce_retention)
        privacy_layout.addWidget(retain_btn)

        bottom_layout.addWidget(privacy_group)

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
        self._refresh_terms_list()
        self.debug_logger.info(f"Added term: {term}", "info")
        self.status_bar.showMessage(f"Added term: {term}")

    @Slot()
    def clear_personal_terms(self):
        """Clear the personal dictionary."""
        self.personalization.clear_all()
        self._refresh_terms_list()
        self.debug_logger.info("Cleared personal dictionary", "info")
        self.status_bar.showMessage("Personal dictionary cleared")

    def _refresh_terms_list(self):
        """Refresh the terms list widget from the personal dictionary."""
        self.terms_list.clear()
        try:
            terms = self.personalization.list_terms()
            for entry in terms:
                self.terms_list.addItem(f"{entry.term} → {entry.preferred_spelling}")
        except Exception as exc:  # pragma: no cover - defensive
            self.debug_logger.warn(f"Failed to refresh terms list: {exc}", "warning")

    def _on_settings_mode_changed(self, mode_text: str):
        """Handle settings mode combo change."""
        mode_map = {
            "Verbatim": TranscriptionMode.VERBATIM,
            "Clean": TranscriptionMode.CLEAN,
            "Professional": TranscriptionMode.PROFESSIONAL,
        }
        self.manager.mode = mode_map[mode_text]
        self.mode_label.setText(f"Mode: {mode_text}")
        self.debug_logger.info(f"Settings mode set to {mode_text}", "info")

    def save_settings(self):
        """Save settings from the UI to the settings model and persist."""
        if self.settings is None:
            return
        # Update transcription mode
        mode_map = {
            "Verbatim": TranscriptionMode.VERBATIM,
            "Clean": TranscriptionMode.CLEAN,
            "Professional": TranscriptionMode.PROFESSIONAL,
        }
        self.settings.transcription.mode = mode_map[self.settings_mode_combo.currentText()]
        # Update hotkey
        self.settings.hotkey.push_to_talk = self.settings_hotkey_edit.text().strip() or "ctrl+shift+v"
        # Update opt-in toggles
        self.settings.correction.enabled = self.correction_cb.isChecked()
        self.settings.privacy.app_detection = self.app_detection_cb.isChecked()
        self.settings.correction.use_local_ai = self.local_ai_cb.isChecked()
        # Persist
        try:
            save_settings(self.settings)
            self.debug_logger.info("Settings saved", "info")
            self.status_bar.showMessage("Settings saved")
        except Exception as exc:
            self.debug_logger.error(f"Failed to save settings: {exc}", "error")
            self.status_bar.showMessage(f"Settings save failed: {exc}")

    def _refresh_privacy_info(self):
        """Refresh the privacy info label with current data inventory."""
        inventory = privacy_manager.get_data_inventory()
        lines = []
        for entry in inventory.entries:
            size_str = f" ({entry.size_bytes} bytes)" if entry.size_bytes is not None else ""
            count_str = f" — {entry.record_count} records" if entry.record_count is not None else ""
            status = "exists" if entry.exists else "not present"
            lines.append(f"• {entry.location}: {entry.description} [{status}{size_str}{count_str}]")
        defaults = privacy_manager.verify_defaults()
        all_private = all(defaults.values())
        lines.append("")
        lines.append(f"Privacy defaults: {'ALL PRIVACY-SAFE' if all_private else 'SOME DEFAULTS NOT PRIVACY-SAFE'}")
        self.privacy_info_label.setText("\n".join(lines))

    def delete_all_data(self):
        """Delete all personal data stored by Project Vox."""
        from PySide6.QtWidgets import QMessageBox

        reply = QMessageBox.question(
            self,
            "Delete All Data?",
            "This will irreversibly delete all stored settings, personal "
            "dictionary terms, correction history, and log files from this "
            "machine. Nothing is uploaded — data is simply removed locally. "
            "This cannot be undone. Continue?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            self.status_bar.showMessage("Data deletion cancelled")
            return

        results = privacy_manager.delete_all_data()
        failed = [k for k, v in results.items() if not v]
        if failed:
            self.debug_logger.warn(
                f"Partial data deletion: failed for {failed}", "warn"
            )
            self.status_bar.showMessage(f"Data deletion partially failed: {', '.join(failed)}")
        else:
            self.debug_logger.info("All personal data deleted (privacy: user-requested)", "info")
            self.status_bar.showMessage("All personal data deleted")
        self._refresh_privacy_info()
        self._refresh_terms_list()

    def enforce_retention(self):
        """Enforce retention policies on stored data."""
        removed = privacy_manager.enforce_retention()
        total = removed["log_files"] + removed["correction_records"]
        self.debug_logger.info(
            f"Retention enforced: removed {removed['log_files']} log files, "
            f"{removed['correction_records']} correction records",
            "info",
        )
        self.status_bar.showMessage(
            f"Retention enforced: removed {total} items"
        )
        self._refresh_privacy_info()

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