"""Admin console for Project Vox (Phase 17 — Advanced Features).

Provides an administrative interface for:
- System status monitoring (ASR engine, audio devices, dictation state)
- Privacy & data management (inventory, deletion, retention)
- Configuration management (settings editor)
- Personal dictionary administration (view/edit/remove/import/export)
- Diagnostics (debug logs, system info, model status)

All data is local-first; nothing is uploaded or sent outside the process.
"""

from __future__ import annotations

import json
import os
import platform
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from PySide6.QtCore import Qt, QTimer, Slot
from PySide6.QtGui import QFont, QTextCursor
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSplitter,
    QTabWidget,
    QTableWidget,
    QTableWidgetItem,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

# Make sure src is on the path when running standalone
if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from vox.core.config import get_app_dirs, TranscriptionMode  # noqa: E402
from vox.core.debug_logging import debug_logger  # noqa: E402
from vox.core.logging import get_logger  # noqa: E402
from vox.dictation.manager import DictationManager  # noqa: E402
from vox.personalization.manager import personalization_manager  # noqa: E402
from vox.personalization.interface import DictionaryEntry  # noqa: E402
from vox.privacy.manager import privacy_manager  # noqa: E402
from vox.security import voice_encryption, voice_vault  # noqa: E402
from vox.settings.manager import load_settings, save_settings  # noqa: E402
from vox.storage.database import close_connection, get_connection  # noqa: E402

logger = get_logger("admin.console")


class AdminConsole(QWidget):
    """Admin console window for Project Vox.

    Tabs:
        Overview     - System status, ASR engine, audio devices, privacy defaults
        Privacy      - Data inventory, deletion, retention enforcement
        Settings     - Configuration editor (mode, hotkey, toggles)
        Dictionary   - Personal dictionary: view, add, remove, import, export
        Diagnostics  - Debug log viewer, system info
    """

    def __init__(
        self,
        manager: Optional[DictationManager] = None,
        settings=None,
        parent=None,
    ):
        super().__init__(parent)
        self.setWindowTitle("Project Vox — Admin Console")
        self.resize(900, 650)

        self.manager = manager
        self.settings = settings

        self._setup_ui()
        self._refresh_all()

        # Poll status every 2 seconds for live updates
        self._status_timer = QTimer(self)
        self._status_timer.timeout.connect(self._refresh_overview)
        self._status_timer.start(2000)

    # ------------------------------------------------------------------ UI --

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)

        # Header
        header = QLabel("Project Vox — Admin Console")
        header.setStyleSheet("font-size: 18px; font-weight: bold; color: var(--foreground);")
        header.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(header)

        subtitle = QLabel("Local-first system administration · nothing leaves this machine")
        subtitle.setStyleSheet("font-size: 12px; color: var(--muted-foreground);")
        subtitle.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(subtitle)

        layout.addSpacing(10)

        # Tab widget
        self.tabs = QTabWidget()
        self.tabs.setTabPosition(QTabWidget.TabPosition.North)

        self.tab_overview = self._build_overview_tab()
        self.tab_privacy = self._build_privacy_tab()
        self.tab_settings = self._build_settings_tab()
        self.tab_dictionary = self._build_dictionary_tab()
        self.tab_diagnostics = self._build_diagnostics_tab()
        self.tab_security = self._build_security_tab()
        self.tab_models = self._build_models_tab()
        self.tab_audio = self._build_audio_tab()

        self.tabs.addTab(self.tab_overview, "Overview")
        self.tabs.addTab(self.tab_privacy, "Privacy & Data")
        self.tabs.addTab(self.tab_settings, "Settings")
        self.tabs.addTab(self.tab_dictionary, "Personal Dictionary")
        self.tabs.addTab(self.tab_diagnostics, "Diagnostics")
        self.tabs.addTab(self.tab_security, "Security")
        self.tabs.addTab(self.tab_models, "Models")
        self.tabs.addTab(self.tab_audio, "Audio Diagnostics")

        layout.addWidget(self.tabs)

        # Footer actions
        footer = QHBoxLayout()
        refresh_btn = QPushButton("Refresh All")
        refresh_btn.clicked.connect(self._refresh_all)
        footer.addWidget(refresh_btn)

        close_btn = QPushButton("Close")
        close_btn.clicked.connect(self.close)
        footer.addWidget(close_btn)

        layout.addLayout(footer)

    # ------------------------------------------------------------- Overview --

    def _build_overview_tab(self) -> QWidget:
        widget = QWidget()
        layout = QVBoxLayout(widget)

        # System status group
        status_group = QGroupBox("System Status")
        status_layout = QVBoxLayout(status_group)

        self.status_engine = QLabel("ASR Engine: —")
        self.status_dictation = QLabel("Dictation: —")
        self.status_model = QLabel("Model: —")
        self.status_audio = QLabel("Audio Device: —")
        self.status_privacy = QLabel("Privacy Defaults: —")

        for lbl in (
            self.status_engine,
            self.status_dictation,
            self.status_model,
            self.status_audio,
            self.status_privacy,
        ):
            status_layout.addWidget(lbl)

        layout.addWidget(status_group)

        # Quick actions group
        actions_group = QGroupBox("Quick Actions")
        actions_layout = QHBoxLayout(actions_group)

        self.btn_load_model = QPushButton("Load ASR Model")
        self.btn_load_model.clicked.connect(self._load_model)
        actions_layout.addWidget(self.btn_load_model)

        self.btn_start_dict = QPushButton("Start Dictation")
        self.btn_start_dict.clicked.connect(self._start_dictation)
        actions_layout.addWidget(self.btn_start_dict)

        self.btn_stop_dict = QPushButton("Stop Dictation")
        self.btn_stop_dict.clicked.connect(self._stop_dictation)
        actions_layout.addWidget(self.btn_stop_dict)

        layout.addWidget(actions_group)
        layout.addStretch()
        return widget

    # ------------------------------------------------------------- Privacy --

    def _build_privacy_tab(self) -> QWidget:
        widget = QWidget()
        layout = QVBoxLayout(widget)

        # Inventory table
        inv_group = QGroupBox("Data Inventory")
        inv_layout = QVBoxLayout(inv_group)

        self.inv_table = QTableWidget()
        self.inv_table.setColumnCount(5)
        self.inv_table.setHorizontalHeaderLabels(
            ["Location", "Description", "Exists", "Size", "Records"]
        )
        self.inv_table.horizontalHeader().setSectionResizeMode(
            QHeaderView.ResizeMode.Stretch
        )
        inv_layout.addWidget(self.inv_table)

        layout.addWidget(inv_group)

        # Privacy defaults
        defaults_group = QGroupBox("Privacy Defaults Verification")
        defaults_layout = QVBoxLayout(defaults_group)

        self.defaults_table = QTableWidget()
        self.defaults_table.setColumnCount(2)
        self.defaults_table.setHorizontalHeaderLabels(["Setting", "Privacy-Safe?"])
        self.defaults_table.horizontalHeader().setSectionResizeMode(
            QHeaderView.ResizeMode.Stretch
        )
        defaults_layout.addWidget(self.defaults_table)

        layout.addWidget(defaults_group)

        # Actions
        actions_layout = QHBoxLayout()

        btn_delete = QPushButton("Delete All My Data")
        btn_delete.setStyleSheet("QPushButton { color: #dc2626; font-weight: bold; }")
        btn_delete.clicked.connect(self._delete_all_data)
        actions_layout.addWidget(btn_delete)

        btn_retain = QPushButton("Enforce Retention Policies")
        btn_retain.clicked.connect(self._enforce_retention)
        actions_layout.addWidget(btn_retain)

        layout.addLayout(actions_layout)
        layout.addStretch()
        return widget

    # ------------------------------------------------------------- Settings --

    def _build_settings_tab(self) -> QWidget:
        widget = QWidget()
        layout = QVBoxLayout(widget)

        # Mode
        mode_group = QGroupBox("Transcription Mode")
        mode_layout = QHBoxLayout(mode_group)

        self.mode_combo = QComboBox()
        self.mode_combo.addItems(["Verbatim", "Clean", "Professional"])
        self.mode_combo.currentTextChanged.connect(self._on_mode_changed)
        mode_layout.addWidget(QLabel("Mode:"))
        mode_layout.addWidget(self.mode_combo)
        mode_layout.addStretch()
        layout.addWidget(mode_group)

        # Hotkey
        hotkey_group = QGroupBox("Hotkey")
        hotkey_layout = QHBoxLayout(hotkey_group)

        self.hotkey_edit = QLineEdit()
        self.hotkey_edit.setPlaceholderText("e.g., ctrl+shift+v")
        self.hotkey_edit.editingFinished.connect(self._on_hotkey_changed)
        hotkey_layout.addWidget(QLabel("Push-to-talk:"))
        hotkey_layout.addWidget(self.hotkey_edit)
        hotkey_layout.addStretch()
        layout.addWidget(hotkey_group)

        # Toggles
        toggles_group = QGroupBox("Opt-in Toggles")
        toggles_layout = QVBoxLayout(toggles_group)

        self.correction_cb = QCheckBox("Correction enabled")
        self.app_detection_cb = QCheckBox("App detection")
        self.local_ai_cb = QCheckBox("Local AI (Ollama)")
        self.save_transcripts_cb = QCheckBox("Save transcripts")
        self.save_audio_cb = QCheckBox("Save audio")
        self.telemetry_cb = QCheckBox("Telemetry")
        self.microphone_recording_cb = QCheckBox("Microphone recording")

        for cb in (
            self.correction_cb,
            self.app_detection_cb,
            self.local_ai_cb,
            self.save_transcripts_cb,
            self.save_audio_cb,
            self.telemetry_cb,
            self.microphone_recording_cb,
        ):
            cb.stateChanged.connect(self._on_toggle_changed)
            toggles_layout.addWidget(cb)

        layout.addWidget(toggles_group)

        btn_save = QPushButton("Save Settings")
        btn_save.clicked.connect(self._save_settings)
        layout.addWidget(btn_save)

        layout.addStretch()
        return widget

    # ------------------------------------------------------------ Dictionary --

    def _build_dictionary_tab(self) -> QWidget:
        widget = QWidget()
        layout = QVBoxLayout(widget)

        # Terms table
        table_group = QGroupBox("Dictionary Terms")
        table_layout = QVBoxLayout(table_group)

        self.terms_table = QTableWidget()
        self.terms_table.setColumnCount(5)
        self.terms_table.setHorizontalHeaderLabels(
            ["Term", "Preferred Spelling", "Category", "Added", "Usage"]
        )
        self.terms_table.horizontalHeader().setSectionResizeMode(
            QHeaderView.ResizeMode.Stretch
        )
        table_layout.addWidget(self.terms_table)

        layout.addWidget(table_group)

        # Add term
        add_group = QGroupBox("Add Term")
        add_layout = QHBoxLayout(add_group)

        self.term_edit = QLineEdit()
        self.term_edit.setPlaceholderText("term (e.g., 'gmail')")
        add_layout.addWidget(self.term_edit)

        self.spelling_edit = QLineEdit()
        self.spelling_edit.setPlaceholderText("preferred spelling")
        add_layout.addWidget(self.spelling_edit)

        self.category_edit = QLineEdit()
        self.category_edit.setPlaceholderText("category (e.g., proper_noun)")
        add_layout.addWidget(self.category_edit)

        btn_add = QPushButton("Add")
        btn_add.clicked.connect(self._add_term)
        add_layout.addWidget(btn_add)

        layout.addWidget(add_group)

        # Actions
        actions_layout = QHBoxLayout()

        btn_remove = QPushButton("Remove Selected")
        btn_remove.clicked.connect(self._remove_term)
        actions_layout.addWidget(btn_remove)

        btn_export = QPushButton("Export JSON")
        btn_export.clicked.connect(self._export_terms)
        actions_layout.addWidget(btn_export)

        btn_import = QPushButton("Import JSON")
        btn_import.clicked.connect(self._import_terms)
        actions_layout.addWidget(btn_import)

        layout.addLayout(actions_layout)
        layout.addStretch()
        return widget

    # ------------------------------------------------------------ Diagnostics --

    def _build_diagnostics_tab(self) -> QWidget:
        widget = QWidget()
        layout = QVBoxLayout(widget)

        # System info
        info_group = QGroupBox("System Information")
        info_layout = QVBoxLayout(info_group)

        self.info_text = QTextEdit()
        self.info_text.setReadOnly(True)
        self.info_text.setMaximumHeight(200)
        info_layout.addWidget(self.info_text)

        layout.addWidget(info_group)

        # Debug log
        log_group = QGroupBox("Debug Log (vox-debug.log)")
        log_layout = QVBoxLayout(log_group)

        self.log_text = QTextEdit()
        self.log_text.setReadOnly(True)
        log_layout.addWidget(self.log_text)

        btn_refresh_log = QPushButton("Refresh Log")
        btn_refresh_log.clicked.connect(self._refresh_log)
        log_layout.addWidget(btn_refresh_log)

        layout.addWidget(log_group)
        return widget

    # ------------------------------------------------------------------ Refresh

    def _refresh_all(self) -> None:
        self._refresh_overview()
        self._refresh_privacy()
        self._refresh_settings()
        self._refresh_dictionary()
        self._refresh_diagnostics()
        self._refresh_security()
        self._refresh_models()
        self._refresh_audio()

    def _refresh_overview(self) -> None:
        # ASR engine / dictation state
        if self.manager is not None:
            loaded = self.manager.is_loaded
            running = self.manager.is_running
            mode = self.manager.mode.value if self.manager else "—"
        else:
            loaded = False
            running = False
            mode = "—"

        self.status_engine.setText(f"ASR Engine: {'loaded' if loaded else 'not loaded'}")
        self.status_dictation.setText(
            f"Dictation: {'running' if running else 'stopped'} (mode: {mode})"
        )
        self.status_model.setText("Model: tiny.int8 (faster-whisper, CPU)")

        # Audio device
        try:
            import sounddevice as sd

            devices = sd.query_devices()
            default_in = sd.default.device[0]
            dev_name = devices[default_in]["name"] if default_in is not None else "—"
            self.status_audio.setText(f"Audio Device: {dev_name} (idx {default_in})")
        except Exception:
            self.status_audio.setText("Audio Device: unavailable")

        # Privacy defaults
        defaults = privacy_manager.verify_defaults()
        all_safe = all(defaults.values())
        self.status_privacy.setText(
            f"Privacy Defaults: {'ALL PRIVACY-SAFE' if all_safe else 'SOME NOT PRIVACY-SAFE'}"
        )

        # Update button states
        if self.manager is not None:
            self.btn_load_model.setEnabled(not loaded)
            self.btn_start_dict.setEnabled(loaded and not running)
            self.btn_stop_dict.setEnabled(running)

    def _refresh_privacy(self) -> None:
        # Inventory table
        inventory = privacy_manager.get_data_inventory()
        self.inv_table.setRowCount(len(inventory.entries))
        for i, entry in enumerate(inventory.entries):
            self.inv_table.setItem(i, 0, QTableWidgetItem(entry.location))
            self.inv_table.setItem(i, 1, QTableWidgetItem(entry.description))
            self.inv_table.setItem(
                i, 2, QTableWidgetItem("Yes" if entry.exists else "No")
            )
            self.inv_table.setItem(
                i, 3,
                QTableWidgetItem(
                    f"{entry.size_bytes:,} bytes"
                    if entry.size_bytes is not None else "—"
                ),
            )
            self.inv_table.setItem(
                i, 4,
                QTableWidgetItem(
                    f"{entry.record_count:,}" if entry.record_count is not None else "—"
                ),
            )

        # Defaults table
        defaults = privacy_manager.verify_defaults()
        self.defaults_table.setRowCount(len(defaults))
        for i, (key, safe) in enumerate(defaults.items()):
            self.defaults_table.setItem(i, 0, QTableWidgetItem(key))
            item = QTableWidgetItem("✓ Yes" if safe else "✗ No")
            item.setForeground(
                Qt.GlobalColor.darkGreen if safe else Qt.GlobalColor.red
            )
            self.defaults_table.setItem(i, 1, item)

    def _refresh_settings(self) -> None:
        if self.settings is None:
            self.settings = load_settings()

        # Mode
        mode_map_rev = {
            "verbatim": "Verbatim",
            "clean": "Clean",
            "professional": "Professional",
        }
        self.mode_combo.setCurrentText(
            mode_map_rev.get(self.settings.transcription.mode.value, "Clean")
        )

        # Hotkey
        self.hotkey_edit.setText(self.settings.hotkey.push_to_talk or "ctrl+shift+v")

        # Toggles
        self.correction_cb.setChecked(self.settings.correction.enabled)
        self.app_detection_cb.setChecked(self.settings.privacy.app_detection)
        self.local_ai_cb.setChecked(self.settings.correction.use_local_ai)
        self.save_transcripts_cb.setChecked(self.settings.privacy.save_transcripts)
        self.save_audio_cb.setChecked(self.settings.privacy.save_audio)
        self.telemetry_cb.setChecked(self.settings.privacy.telemetry)

    def _refresh_dictionary(self) -> None:
        terms = personalization_manager.list_terms()
        self.terms_table.setRowCount(len(terms))
        for i, entry in enumerate(terms):
            self.terms_table.setItem(i, 0, QTableWidgetItem(entry.term))
            self.terms_table.setItem(
                i, 1, QTableWidgetItem(entry.preferred_spelling)
            )
            self.terms_table.setItem(i, 2, QTableWidgetItem(entry.category))
            self.terms_table.setItem(i, 3, QTableWidgetItem("—"))
            self.terms_table.setItem(
                i, 4, QTableWidgetItem(str(entry.usage_count or 0))
            )

    def _refresh_diagnostics(self) -> None:
        # System info
        app_dirs = get_app_dirs()
        info_lines = [
            f"Platform: {platform.system()} {platform.release()} ({platform.machine()})",
            f"Python: {sys.version.split()[0]}",
            f"App Dir: {app_dirs.config.parent}",
            f"Config Dir: {app_dirs.config}",
            f"Data Dir: {app_dirs.data}",
            f"Logs Dir: {app_dirs.logs}",
            f"Models Dir: {app_dirs.models}",
            f"Debug Logger DLL: {'present' if (Path(__file__).resolve().parents[3] / 'native' / 'vox_debug_logger.dll').exists() else 'missing'}",
        ]
        self.info_text.setPlainText("\n".join(info_lines))

        # Debug log
        debug_log = app_dirs.logs / "debug.log"
        if debug_log.exists():
            try:
                text = debug_log.read_text(encoding="utf-8", errors="replace")
                # Show last 200 lines
                lines = text.splitlines()
                self.log_text.setPlainText("\n".join(lines[-200:]))
                cursor = self.log_text.textCursor()
                cursor.movePosition(QTextCursor.MoveOperation.End)
                self.log_text.setTextCursor(cursor)
            except Exception as exc:
                self.log_text.setPlainText(f"Error reading debug log: {exc}")
        else:
            self.log_text.setPlainText("No debug log found.")

    # ------------------------------------------------------------------ Actions

    @Slot()
    def _load_model(self) -> None:
        if self.manager is None:
            QMessageBox.warning(self, "Not Available", "Dictation manager not available.")
            return
        try:
            self.manager.load_model("tiny.int8")
            self._refresh_overview()
            debug_logger.info("Admin: loaded ASR model tiny.int8", "info")
        except Exception as exc:
            QMessageBox.critical(self, "Model Load Failed", str(exc))

    @Slot()
    def _start_dictation(self) -> None:
        if self.manager is None:
            return
        try:
            self.manager.start()
            self._refresh_overview()
        except Exception as exc:
            QMessageBox.critical(self, "Start Failed", str(exc))

    @Slot()
    def _stop_dictation(self) -> None:
        if self.manager is None:
            return
        self.manager.stop()
        self._refresh_overview()

    @Slot()
    def _on_mode_changed(self, text: str) -> None:
        mode_map = {
            "Verbatim": TranscriptionMode.VERBATIM,
            "Clean": TranscriptionMode.CLEAN,
            "Professional": TranscriptionMode.PROFESSIONAL,
        }
        if self.manager is not None:
            self.manager.mode = mode_map[text]
        if self.settings is not None:
            self.settings.transcription.mode = mode_map[text]

    @Slot()
    def _on_hotkey_changed(self) -> None:
        if self.settings is not None:
            self.settings.hotkey.push_to_talk = (
                self.hotkey_edit.text().strip() or "ctrl+shift+v"
            )

    @Slot()
    def _on_toggle_changed(self) -> None:
        if self.settings is None:
            return
        self.settings.correction.enabled = self.correction_cb.isChecked()
        self.settings.privacy.app_detection = self.app_detection_cb.isChecked()
        self.settings.correction.use_local_ai = self.local_ai_cb.isChecked()
        self.settings.privacy.save_transcripts = self.save_transcripts_cb.isChecked()
        self.settings.privacy.save_audio = self.save_audio_cb.isChecked()
        self.settings.privacy.telemetry = self.telemetry_cb.isChecked()
        self.settings.privacy.microphone_recording_allowed = self.microphone_recording_cb.isChecked()

    @Slot()
    def _save_settings(self) -> None:
        if self.settings is None:
            return
        try:
            save_settings(self.settings)
            QMessageBox.information(self, "Settings", "Settings saved successfully.")
            debug_logger.info("Admin: settings saved", "info")
        except Exception as exc:
            QMessageBox.critical(self, "Save Failed", str(exc))

    @Slot()
    def _add_term(self) -> None:
        term = self.term_edit.text().strip()
        if not term:
            QMessageBox.warning(self, "Missing Term", "Enter a term first.")
            return
        spelling = self.spelling_edit.text().strip() or term
        category = self.category_edit.text().strip() or "proper_noun"

        entry = DictionaryEntry(
            term=term,
            preferred_spelling=spelling,
            category=category,
        )
        personalization_manager.add_term(entry)
        self.term_edit.clear()
        self.spelling_edit.clear()
        self.category_edit.clear()
        self._refresh_dictionary()

    @Slot()
    def _remove_term(self) -> None:
        row = self.terms_table.currentRow()
        if row < 0:
            QMessageBox.warning(self, "No Selection", "Select a term to remove.")
            return
        term = self.terms_table.item(row, 0).text()
        personalization_manager.remove_term(term)
        self._refresh_dictionary()

    @Slot()
    def _export_terms(self) -> None:
        terms = personalization_manager.export_terms()

        path, _ = QFileDialog.getSaveFileName(
            self, "Export Dictionary", "vox_dictionary.json", "JSON (*.json)"
        )
        if path:
            try:
                Path(path).write_text(
                    json.dumps(terms, indent=2), encoding="utf-8"
                )
                QMessageBox.information(
                    self, "Exported", f"Exported {len(terms)} terms to {path}"
                )
            except Exception as exc:
                QMessageBox.critical(self, "Export Failed", str(exc))

    @Slot()
    def _import_terms(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Import Dictionary", "", "JSON (*.json)"
        )
        if path:
            try:
                data = json.loads(Path(path).read_text(encoding="utf-8"))
                imported = personalization_manager.import_terms(data)
                self._refresh_dictionary()
                QMessageBox.information(
                    self, "Imported", f"Imported {imported} terms."
                )
            except Exception as exc:
                QMessageBox.critical(self, "Import Failed", str(exc))

    @Slot()
    def _delete_all_data(self) -> None:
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
            return

        results = privacy_manager.delete_all_data()
        failed = [k for k, v in results.items() if not v]
        if failed:
            QMessageBox.warning(
                self, "Partial Deletion",
                f"Deletion partially failed for: {', '.join(failed)}"
            )
        else:
            QMessageBox.information(self, "Deleted", "All personal data deleted.")
        self._refresh_all()

    @Slot()
    def _enforce_retention(self) -> None:
        removed = privacy_manager.enforce_retention()
        total = removed["log_files"] + removed["correction_records"]
        QMessageBox.information(
            self, "Retention Enforced",
            f"Removed {removed['log_files']} log files and "
            f"{removed['correction_records']} correction records "
            f"({total} total)."
        )
        self._refresh_privacy()

    @Slot()
    def _refresh_log(self) -> None:
        self._refresh_diagnostics()

    # ---------------------------------------------------------------- Security

    def _build_security_tab(self) -> QWidget:
        widget = QWidget()
        layout = QVBoxLayout(widget)

        # Encryption status group
        enc_group = QGroupBox("Voice Data Encryption at Rest")
        enc_layout = QVBoxLayout(enc_group)

        self.enc_status = QLabel("Encryption: checking…")
        enc_layout.addWidget(self.enc_status)

        self.enc_key_info = QLabel("Key: —")
        enc_layout.addWidget(self.enc_key_info)

        self.enc_vault_info = QLabel("Vault records: —")
        enc_layout.addWidget(self.enc_vault_info)

        layout.addWidget(enc_group)

        # Key management group
        key_group = QGroupBox("Key Management")
        key_layout = QVBoxLayout(key_group)

        btn_rotate = QPushButton("Rotate Encryption Key")
        btn_rotate.setToolTip(
            "Generate a new encryption key. Existing vault data encrypted with "
            "the old key will become unrecoverable unless re-encrypted first."
        )
        btn_rotate.clicked.connect(self._rotate_key)
        key_layout.addWidget(btn_rotate)

        layout.addWidget(key_group)

        # Vault operations group
        vault_group = QGroupBox("Encrypted Voice Vault")
        vault_layout = QVBoxLayout(vault_group)

        self.vault_keys_list = QTextEdit()
        self.vault_keys_list.setReadOnly(True)
        self.vault_keys_list.setMaximumHeight(120)
        vault_layout.addWidget(self.vault_keys_list)

        btn_wipe = QPushButton("Wipe Entire Vault (Irreversible)")
        btn_wipe.setStyleSheet("QPushButton { color: #dc2626; font-weight: bold; }")
        btn_wipe.clicked.connect(self._wipe_vault)
        vault_layout.addWidget(btn_wipe)

        layout.addWidget(vault_group)

        # Secure memory group
        mem_group = QGroupBox("Secure Memory Handling")
        mem_layout = QVBoxLayout(mem_group)

        mem_info = QLabel(
            "Audio buffers are securely zeroed (via Windows SecureZeroMemory) "
            "immediately after transcription and before garbage collection. "
            "This prevents voice samples from lingering in RAM or swap."
        )
        mem_info.setWordWrap(True)
        mem_layout.addWidget(mem_info)

        layout.addWidget(mem_group)
        layout.addStretch()
        return widget

    def _refresh_security(self) -> None:
        # Encryption status
        available = voice_encryption.is_available()
        self.enc_status.setText(
            f"Encryption: {'AVAILABLE (Fernet/AES-128)' if available else 'UNAVAILABLE'}"
        )

        # Key info
        from vox.core.config import get_app_dirs
        key_path = get_app_dirs().config / "voice.key"
        if key_path.exists():
            size = key_path.stat().st_size
            self.enc_key_info.setText(f"Key: present ({size} bytes, local only)")
        else:
            self.enc_key_info.setText("Key: not yet created")

        # Vault info
        try:
            keys = voice_vault.list_keys()
            self.enc_vault_info.setText(f"Vault records: {len(keys)}")
            self.vault_keys_list.setPlainText("\n".join(keys) if keys else "(empty)")
        except Exception as exc:
            self.enc_vault_info.setText(f"Vault records: error ({exc})")
            self.vault_keys_list.setPlainText("")

    @Slot()
    def _rotate_key(self) -> None:
        reply = QMessageBox.question(
            self,
            "Rotate Encryption Key?",
            "Rotating the encryption key generates a new key file. Any voice data "
            "previously encrypted with the old key will become unrecoverable. "
            "This is intended for key compromise scenarios or key retirement. "
            "Continue?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return
        try:
            # Remove old key so a new one is generated on next use
            from vox.core.config import get_app_dirs
            key_path = get_app_dirs().config / "voice.key"
            if key_path.exists():
                key_path.unlink()
            # Re-initialize encryption (forces new key generation)
            voice_encryption._initialized = False
            voice_encryption._ensure_initialized()
            QMessageBox.information(self, "Key Rotated", "New encryption key generated.")
            self._refresh_security()
        except Exception as exc:
            QMessageBox.critical(self, "Key Rotation Failed", str(exc))

    @Slot()
    def _wipe_vault(self) -> None:
        reply = QMessageBox.question(
            self,
            "Wipe Voice Vault?",
            "This will permanently delete all encrypted voice vault records. "
            "This cannot be undone. Continue?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return
        try:
            count = voice_vault.wipe()
            QMessageBox.information(
                self, "Vault Wiped", f"{count} vault record(s) deleted."
            )
            self._refresh_security()
        except Exception as exc:
            QMessageBox.critical(self, "Vault Wipe Failed", str(exc))

    # ----------------------------------------------------------------- Models --

    def _build_models_tab(self) -> QWidget:
        widget = QWidget()
        layout = QVBoxLayout(widget)

        # Available models list
        models_group = QGroupBox("Available ASR Models")
        models_layout = QVBoxLayout(models_group)

        self.models_table = QTableWidget()
        self.models_table.setColumnCount(4)
        self.models_table.setHorizontalHeaderLabels(
            ["Model Name", "Size", "Compute", "Status"]
        )
        self.models_table.horizontalHeader().setSectionResizeMode(
            QHeaderView.ResizeMode.Stretch
        )
        models_layout.addWidget(self.models_table)

        layout.addWidget(models_group)

        # Model actions
        actions_group = QGroupBox("Model Actions")
        actions_layout = QHBoxLayout(actions_group)

        self.model_combo = QComboBox()
        self.model_combo.addItems(["tiny.int8", "base.int8", "small.int8"])
        self.model_combo.setEditable(True)
        actions_layout.addWidget(QLabel("Model:"))
        actions_layout.addWidget(self.model_combo)

        btn_load_model = QPushButton("Load Model")
        btn_load_model.clicked.connect(self._load_selected_model)
        actions_layout.addWidget(btn_load_model)

        btn_unload_model = QPushButton("Unload Model")
        btn_unload_model.clicked.connect(self._unload_model)
        actions_layout.addWidget(btn_unload_model)

        layout.addWidget(actions_group)
        layout.addStretch()
        return widget

    def _refresh_models(self) -> None:
        # Discover available models in HF cache + app models dir
        from vox.core.config import get_app_dirs
        app_dirs = get_app_dirs()
        cache_dir = app_dirs.models / "whisper"

        available = []
        if cache_dir.exists():
            for entry in cache_dir.iterdir():
                if entry.is_dir() and "faster-whisper" in entry.name:
                    # Extract model name from path like models--Systran--faster-whisper-tiny
                    parts = entry.name.split("--")
                    model_name = parts[-1] if parts else entry.name
                    available.append(model_name)

        loaded_model = None
        if self.manager is not None and self.manager.is_loaded:
            try:
                loaded_model = self.manager._engine._asr.model_id
            except AttributeError:
                loaded_model = None

        self.models_table.setRowCount(len(available))
        for i, name in enumerate(available):
            self.models_table.setItem(i, 0, QTableWidgetItem(name))
            self.models_table.setItem(i, 1, QTableWidgetItem("~80 MB"))
            self.models_table.setItem(i, 2, QTableWidgetItem("int8 (CPU)"))
            status = "Loaded" if loaded_model == name else "Not loaded"
            item = QTableWidgetItem(status)
            if loaded_model == name:
                item.setForeground(Qt.GlobalColor.darkGreen)
            self.models_table.setItem(i, 3, item)

        # Update combo box
        current = self.model_combo.currentText()
        self.model_combo.clear()
        self.model_combo.addItems(available or ["tiny.int8", "base.int8", "small.int8"])
        if current in available:
            self.model_combo.setCurrentText(current)

        if self.manager is not None:
            self.model_combo.setEnabled(not self.manager.is_loaded)

    @Slot()
    def _load_selected_model(self) -> None:
        model_name = self.model_combo.currentText().strip()
        if not model_name:
            QMessageBox.warning(self, "No Model", "Enter a model name.")
            return
        if self.manager is None:
            QMessageBox.warning(self, "Not Available", "Dictation manager not available.")
            return
        try:
            self.manager.load_model(model_name)
            self._refresh_models()
            self._refresh_overview()
        except Exception as exc:
            QMessageBox.critical(self, "Model Load Failed", str(exc))

    @Slot()
    def _unload_model(self) -> None:
        if self.manager is None:
            return
        try:
            self.manager.unload_model()
            self._refresh_models()
            self._refresh_overview()
        except Exception as exc:
            QMessageBox.critical(self, "Model Unload Failed", str(exc))

    # ------------------------------------------------------------------ Audio --

    def _build_audio_tab(self) -> QWidget:
        widget = QWidget()
        layout = QVBoxLayout(widget)

        # Input devices list
        devices_group = QGroupBox("Audio Input Devices")
        devices_layout = QVBoxLayout(devices_group)

        self.audio_table = QTableWidget()
        self.audio_table.setColumnCount(4)
        self.audio_table.setHorizontalHeaderLabels(
            ["Device Name", "Index", "Sample Rate", "Status"]
        )
        self.audio_table.horizontalHeader().setSectionResizeMode(
            QHeaderView.ResizeMode.Stretch
        )
        devices_layout.addWidget(self.audio_table)

        layout.addWidget(devices_group)

        # Live level meter
        level_group = QGroupBox("Live Input Level")
        level_layout = QVBoxLayout(level_group)

        self.level_meter = QProgressBar()
        self.level_meter.setRange(0, 1000)
        self.level_meter.setValue(0)
        level_layout.addWidget(self.level_meter)

        self.level_text = QLabel("Level: 0.00")
        level_layout.addWidget(self.level_text)

        btn_refresh_audio = QPushButton("Refresh Devices")
        btn_refresh_audio.clicked.connect(self._refresh_audio)
        level_layout.addWidget(btn_refresh_audio)

        layout.addWidget(level_group)
        layout.addStretch()
        return widget

    def _refresh_audio(self) -> None:
        try:
            import sounddevice as sd

            devices = sd.query_devices()
            default_idx = sd.default.device[0]
        except Exception:
            devices = []
            default_idx = None

        self.audio_table.setRowCount(len(devices))
        for i, dev in enumerate(devices):
            if dev.get("max_input_channels", 0) > 0:
                idx = i
                name = dev.get("name", "Unknown")
                sr = int(dev.get("default_samplerate", 0))
                status = "Default" if idx == default_idx else "Available"
                self.audio_table.setItem(i, 0, QTableWidgetItem(name))
                self.audio_table.setItem(i, 1, QTableWidgetItem(str(idx)))
                self.audio_table.setItem(i, 2, QTableWidgetItem(f"{sr} Hz"))
                item = QTableWidgetItem(status)
                if idx == default_idx:
                    item.setForeground(Qt.GlobalColor.darkGreen)
                self.audio_table.setItem(i, 3, item)

        # Update level meter from capture if running
        if self.manager is not None and self.manager.is_running:
            try:
                capture = self.manager._engine._capture
                if capture is not None:
                    level = capture.level()
                    self.level_meter.setValue(int(level * 1000))
                    self.level_text.setText(f"Level: {level:.3f}")
            except AttributeError:
                pass

def main() -> int:
    """Standalone entry point for the admin console."""
    app = QApplication(sys.argv)
    app.setApplicationName("Project Vox Admin")
    console = AdminConsole()
    console.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
