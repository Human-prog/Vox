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
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSplitter,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

# Make sure src is on the path when running standalone
if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from vox.admin.components import (
    DataCard,
    DangerButton,
    DataTable,
    FormCheckBox,
    FormCombo,
    FormInput,
    GhostButton,
    LevelMeter,
    LogViewer,
    NavItem,
    PageHeader,
    PrimaryButton,
    SectionCard,
    SecondaryButton,
    SidebarNav,
    StatusBadge,
)
from vox.admin.theme import stylesheet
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

    Pages (sidebar navigation):
        Overview      - System status, ASR engine, audio devices, privacy defaults
        Privacy       - Data inventory, deletion, retention enforcement
        Settings      - Configuration editor (mode, hotkey, toggles)
        Dictionary    - Personal dictionary: view, add, remove, import, export
        Diagnostics   - Debug log viewer, system info
        Security      - Encryption status, key management, vault
        Models        - ASR model management
        Audio         - Audio input devices, live level meter
    """

    PAGE_IDS = [
        "overview",
        "privacy",
        "settings",
        "dictionary",
        "diagnostics",
        "security",
        "models",
        "audio",
    ]

    def __init__(
        self,
        manager: Optional[DictationManager] = None,
        settings=None,
        parent=None,
    ):
        super().__init__(parent)
        self.setWindowTitle("Project Vox — Admin Console")
        self.resize(1100, 720)

        self.manager = manager
        self.settings = settings

        self._setup_ui()
        self._apply_stylesheet()
        self._refresh_all()

        # Poll status every 2 seconds for live updates
        self._status_timer = QTimer(self)
        self._status_timer.timeout.connect(self._refresh_overview)
        self._status_timer.start(2000)

    # ------------------------------------------------------------------ UI --

    def _setup_ui(self) -> None:
        """Set up the admin console UI with the full design system."""
        self.setWindowTitle("Project Vox - Admin Console")
        self.setMinimumSize(1024, 720)
        self.resize(1024, 720)

        # Apply the design system stylesheet
        self.setStyleSheet(stylesheet())

        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # ---- Sidebar ----
        self.sidebar = SidebarNav()
        self.sidebar.add_section(
            "General",
            [
                ("overview", "Overview", "🏠"),
                ("privacy", "Privacy & Data", "🔒"),
                ("settings", "Settings", "⚙️"),
            ],
        )
        self.sidebar.add_section(
            "Data",
            [
                ("dictionary", "Personal Dictionary", "📖"),
                ("diagnostics", "Diagnostics", "🩺"),
            ],
        )
        self.sidebar.add_section(
            "Advanced",
            [
                ("security", "Security", "🛡️"),
                ("models", "Models", "🧠"),
                ("audio", "Audio", "🎙️"),
            ],
        )
        self.sidebar.pageChanged.connect(self._on_page_changed)
        root.addWidget(self.sidebar)

        # ---- Stacked pages ----
        self.stack = QStackedWidget()
        self.stack.setObjectName("pageContainer")
        self.pages: dict[str, QWidget] = {}

        for page_id in self.PAGE_IDS:
            builder = getattr(self, f"_build_{page_id}_page")
            page = builder()
            self.pages[page_id] = page
            self.stack.addWidget(page)

        root.addWidget(self.stack, 1)

        # Initialize to overview
        self.sidebar.set_active_page("overview")
        self.stack.setCurrentWidget(self.pages["overview"])

    def _apply_stylesheet(self) -> None:
        """Apply the global design system stylesheet."""
        self.setStyleSheet(stylesheet())

    def _on_page_changed(self, page_id: str) -> None:
        page = self.pages.get(page_id)
        if page:
            self.stack.setCurrentWidget(page)

    # -------------------------------------------------------- Page builders --

    def _build_overview_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(16)

        # Header
        header = PageHeader(
            "Overview",
            "System status, ASR engine, audio devices, and privacy defaults at a glance.",
        )
        layout.addWidget(header)

        # Status cards row
        cards_row = QHBoxLayout()
        cards_row.setSpacing(16)

        self.card_engine = DataCard("ASR Engine", "—", "Model loading state")
        self.card_dictation = DataCard("Dictation", "—", "Running / stopped")
        self.card_model = DataCard("Model", "—", "Loaded model info")
        self.card_audio = DataCard("Audio Device", "—", "Default input device")
        self.card_privacy = DataCard("Privacy Defaults", "—", "All settings privacy-safe?")

        for card in (
            self.card_engine,
            self.card_dictation,
            self.card_model,
            self.card_audio,
            self.card_privacy,
        ):
            cards_row.addWidget(card, 1)

        layout.addLayout(cards_row)

        # Quick actions
        actions_card = SectionCard("Quick Actions")
        actions_layout = QHBoxLayout()
        actions_layout.setSpacing(10)

        self.btn_load_model = PrimaryButton("Load ASR Model")
        self.btn_load_model.clicked.connect(self._load_model)
        actions_layout.addWidget(self.btn_load_model)

        self.btn_start_dict = PrimaryButton("Start Dictation")
        self.btn_start_dict.clicked.connect(self._start_dictation)
        actions_layout.addWidget(self.btn_start_dict)

        self.btn_stop_dict = DangerButton("Stop Dictation")
        self.btn_stop_dict.clicked.connect(self._stop_dictation)
        actions_layout.addWidget(self.btn_stop_dict)

        actions_layout.addStretch()
        actions_card.content.addLayout(actions_layout)
        layout.addWidget(actions_card)

        layout.addStretch()
        return page

    def _build_privacy_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(16)

        header = PageHeader(
            "Privacy & Data",
            "View data inventory, verify privacy defaults, and manage retention.",
        )
        layout.addWidget(header)

        # Data inventory
        inv_card = SectionCard("Data Inventory")
        self.inv_table = DataTable(
            ["Location", "Description", "Exists", "Size", "Records"]
        )
        inv_card.content.addWidget(self.inv_table)
        layout.addWidget(inv_card)

        # Privacy defaults
        defaults_card = SectionCard("Privacy Defaults Verification")
        self.defaults_table = DataTable(["Setting", "Privacy-Safe?"])
        defaults_card.content.addWidget(self.defaults_table)
        layout.addWidget(defaults_card)

        # Actions
        actions_card = SectionCard("Actions")
        actions_layout = QHBoxLayout()
        actions_layout.setSpacing(10)

        btn_delete = DangerButton("Delete All My Data")
        btn_delete.clicked.connect(self._delete_all_data)
        actions_layout.addWidget(btn_delete)

        btn_retain = SecondaryButton("Enforce Retention Policies")
        btn_retain.clicked.connect(self._enforce_retention)
        actions_layout.addWidget(btn_retain)

        actions_layout.addStretch()
        actions_card.content.addLayout(actions_layout)
        layout.addWidget(actions_card)

        layout.addStretch()
        return page

    def _build_settings_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(16)

        header = PageHeader(
            "Settings",
            "Configure transcription mode, hotkey, and opt-in toggles.",
        )
        layout.addWidget(header)

        # Mode
        mode_card = SectionCard("Transcription Mode")
        mode_layout = QHBoxLayout()
        mode_layout.setSpacing(10)

        self.mode_combo = FormCombo(["Verbatim", "Clean", "Professional"])
        self.mode_combo.currentTextChanged.connect(self._on_mode_changed)
        mode_layout.addWidget(QLabel("Mode:"))
        mode_layout.addWidget(self.mode_combo)
        mode_layout.addStretch()
        mode_card.content.addLayout(mode_layout)
        layout.addWidget(mode_card)

        # Hotkey
        hotkey_card = SectionCard("Hotkey")
        hotkey_layout = QHBoxLayout()
        hotkey_layout.setSpacing(10)

        self.hotkey_edit = FormInput("e.g., ctrl+shift+v")
        self.hotkey_edit.editingFinished.connect(self._on_hotkey_changed)
        hotkey_layout.addWidget(QLabel("Push-to-talk:"))
        hotkey_layout.addWidget(self.hotkey_edit)
        hotkey_layout.addStretch()
        hotkey_card.content.addLayout(hotkey_layout)
        layout.addWidget(hotkey_card)

        # Toggles
        toggles_card = SectionCard("Opt-in Toggles")
        self.correction_cb = FormCheckBox("Correction enabled")
        self.app_detection_cb = FormCheckBox("App detection")
        self.review_cb = FormCheckBox("Correction review & undo")
        self.format_cb = FormCheckBox("Context-aware formatting")
        self.local_ai_cb = FormCheckBox("Local AI (Ollama)")
        self.save_transcripts_cb = FormCheckBox("Save transcripts")
        self.save_audio_cb = FormCheckBox("Save audio")
        self.telemetry_cb = FormCheckBox("Telemetry")
        self.microphone_recording_cb = FormCheckBox("Microphone recording")

        for cb in (
            self.correction_cb,
            self.app_detection_cb,
            self.review_cb,
            self.format_cb,
            self.local_ai_cb,
            self.save_transcripts_cb,
            self.save_audio_cb,
            self.telemetry_cb,
            self.microphone_recording_cb,
        ):
            cb.stateChanged.connect(self._on_toggle_changed)
            toggles_card.content.addWidget(cb)

        layout.addWidget(toggles_card)

        # Save button
        btn_save = PrimaryButton("Save Settings")
        btn_save.clicked.connect(self._save_settings)
        layout.addWidget(btn_save)

        layout.addStretch()
        return page

    def _build_dictionary_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(16)

        header = PageHeader(
            "Personal Dictionary",
            "Manage custom terms: add, remove, import, and export.",
        )
        layout.addWidget(header)

        # Terms table
        table_card = SectionCard("Dictionary Terms")
        self.terms_table = DataTable(
            ["Term", "Preferred Spelling", "Category", "Added", "Usage"]
        )
        table_card.content.addWidget(self.terms_table)
        layout.addWidget(table_card)

        # Add term
        add_card = SectionCard("Add Term")
        add_layout = QHBoxLayout()
        add_layout.setSpacing(10)

        self.term_edit = FormInput("term (e.g., 'gmail')")
        self.spelling_edit = FormInput("preferred spelling")
        self.category_edit = FormInput("category (e.g., proper_noun)")

        add_layout.addWidget(self.term_edit)
        add_layout.addWidget(self.spelling_edit)
        add_layout.addWidget(self.category_edit)

        btn_add = PrimaryButton("Add")
        btn_add.clicked.connect(self._add_term)
        add_layout.addWidget(btn_add)

        add_card.content.addLayout(add_layout)
        layout.addWidget(add_card)

        # Actions
        actions_card = SectionCard("Actions")
        actions_layout = QHBoxLayout()
        actions_layout.setSpacing(10)

        btn_remove = DangerButton("Remove Selected")
        btn_remove.clicked.connect(self._remove_term)
        actions_layout.addWidget(btn_remove)

        btn_export = SecondaryButton("Export JSON")
        btn_export.clicked.connect(self._export_terms)
        actions_layout.addWidget(btn_export)

        btn_import = SecondaryButton("Import JSON")
        btn_import.clicked.connect(self._import_terms)
        actions_layout.addWidget(btn_import)

        actions_layout.addStretch()
        actions_card.content.addLayout(actions_layout)
        layout.addWidget(actions_card)

        layout.addStretch()
        return page

    def _build_diagnostics_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(16)

        header = PageHeader(
            "Diagnostics",
            "System information and debug log viewer.",
        )
        layout.addWidget(header)

        # System info
        info_card = SectionCard("System Information")
        self.info_text = LogViewer(max_lines=500)
        self.info_text.setMaximumHeight(200)
        info_card.content.addWidget(self.info_text)
        layout.addWidget(info_card)

        # Debug log
        log_card = SectionCard("Debug Log (vox-debug.log)")
        self.log_text = LogViewer(max_lines=2000)
        log_card.content.addWidget(self.log_text)

        btn_refresh_log = GhostButton("Refresh Log")
        btn_refresh_log.clicked.connect(self._refresh_log)
        log_card.content.addWidget(btn_refresh_log)

        layout.addWidget(log_card)

        layout.addStretch()
        return page

    def _build_security_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(16)

        header = PageHeader(
            "Security",
            "Voice data encryption at rest, key management, and encrypted vault.",
        )
        layout.addWidget(header)

        # Encryption status
        enc_card = SectionCard("Voice Data Encryption at Rest")
        self.enc_status = QLabel("Encryption: checking…")
        self.enc_key_info = QLabel("Key: —")
        self.enc_vault_info = QLabel("Vault records: —")
        enc_card.content.addWidget(self.enc_status)
        enc_card.content.addWidget(self.enc_key_info)
        enc_card.content.addWidget(self.enc_vault_info)
        layout.addWidget(enc_card)

        # Key management
        key_card = SectionCard("Key Management")
        btn_rotate = SecondaryButton("Rotate Encryption Key")
        btn_rotate.setToolTip(
            "Generate a new encryption key. Existing vault data encrypted with "
            "the old key will become unrecoverable unless re-encrypted first."
        )
        btn_rotate.clicked.connect(self._rotate_key)
        key_card.content.addWidget(btn_rotate)
        layout.addWidget(key_card)

        # Vault operations
        vault_card = SectionCard("Encrypted Voice Vault")
        self.vault_keys_list = LogViewer(max_lines=100)
        self.vault_keys_list.setMaximumHeight(120)
        vault_card.content.addWidget(self.vault_keys_list)

        btn_wipe = DangerButton("Wipe Entire Vault (Irreversible)")
        btn_wipe.clicked.connect(self._wipe_vault)
        vault_card.content.addWidget(btn_wipe)

        layout.addWidget(vault_card)

        # Secure memory
        mem_card = SectionCard("Secure Memory Handling")
        mem_info = QLabel(
            "Audio buffers are securely zeroed (via Windows SecureZeroMemory) "
            "immediately after transcription and before garbage collection. "
            "This prevents voice samples from lingering in RAM or swap."
        )
        mem_info.setWordWrap(True)
        mem_card.content.addWidget(mem_info)
        layout.addWidget(mem_card)

        layout.addStretch()
        return page

    def _build_models_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(16)

        header = PageHeader(
            "Models",
            "Manage ASR models: view available, load, and unload.",
        )
        layout.addWidget(header)

        # Available models
        models_card = SectionCard("Available ASR Models")
        self.models_table = DataTable(["Model Name", "Size", "Compute", "Status"])
        models_card.content.addWidget(self.models_table)
        layout.addWidget(models_card)

        # Model actions
        actions_card = SectionCard("Model Actions")
        actions_layout = QHBoxLayout()
        actions_layout.setSpacing(10)

        self.model_combo = FormCombo(["tiny.int8", "base.int8", "small.int8"], editable=True)
        actions_layout.addWidget(QLabel("Model:"))
        actions_layout.addWidget(self.model_combo)

        btn_load_model = PrimaryButton("Load Model")
        btn_load_model.clicked.connect(self._load_selected_model)
        actions_layout.addWidget(btn_load_model)

        btn_unload_model = SecondaryButton("Unload Model")
        btn_unload_model.clicked.connect(self._unload_model)
        actions_layout.addWidget(btn_unload_model)

        actions_layout.addStretch()
        actions_card.content.addLayout(actions_layout)
        layout.addWidget(actions_card)

        layout.addStretch()
        return page

    def _build_audio_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(16)

        header = PageHeader(
            "Audio",
            "Audio input devices and live input level meter.",
        )
        layout.addWidget(header)

        # Input devices
        devices_card = SectionCard("Audio Input Devices")
        self.audio_table = DataTable(["Device Name", "Index", "Sample Rate", "Status"])
        devices_card.content.addWidget(self.audio_table)
        layout.addWidget(devices_card)

        # Live level meter
        level_card = SectionCard("Live Input Level")
        self.level_meter = LevelMeter()
        level_card.content.addWidget(self.level_meter)

        self.level_text = QLabel("Level: 0.00")
        level_card.content.addWidget(self.level_text)

        btn_refresh_audio = GhostButton("Refresh Devices")
        btn_refresh_audio.clicked.connect(self._refresh_audio)
        level_card.content.addWidget(btn_refresh_audio)

        layout.addWidget(level_card)

        layout.addStretch()
        return page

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

        self.card_engine.set_value("loaded" if loaded else "not loaded")
        self.card_dictation.set_value(f"{'running' if running else 'stopped'} (mode: {mode})")
        self.card_model.set_value("tiny.int8 (faster-whisper, CPU)")

        # Audio device
        try:
            import sounddevice as sd

            devices = sd.query_devices()
            default_in = sd.default.device[0]
            dev_name = devices[default_in]["name"] if default_in is not None else "—"
            self.card_audio.set_value(f"{dev_name} (idx {default_in})")
        except Exception:
            self.card_audio.set_value("unavailable")

        # Privacy defaults
        defaults = privacy_manager.verify_defaults()
        all_safe = all(defaults.values())
        self.card_privacy.set_value("ALL PRIVACY-SAFE" if all_safe else "SOME NOT PRIVACY-SAFE")

        # Update button states
        if self.manager is not None:
            self.btn_load_model.setEnabled(not loaded)
            self.btn_start_dict.setEnabled(loaded and not running)
            self.btn_stop_dict.setEnabled(running)

    def _refresh_privacy(self) -> None:
        # Inventory table
        inventory = privacy_manager.get_data_inventory()
        rows = []
        for entry in inventory.entries:
            rows.append(
                [
                    entry.location,
                    entry.description,
                    "Yes" if entry.exists else "No",
                    f"{entry.size_bytes:,} bytes" if entry.size_bytes is not None else "—",
                    f"{entry.record_count:,}" if entry.record_count is not None else "—",
                ]
            )
        self.inv_table.set_rows(rows)

        # Defaults table
        defaults = privacy_manager.verify_defaults()
        rows = []
        for key, safe in defaults.items():
            rows.append([key, "✓ Yes" if safe else "✗ No"])
        self.defaults_table.set_rows(rows)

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
        self.review_cb.setChecked(self.settings.correction.enable_correction_review)
        self.format_cb.setChecked(self.settings.formatting.enabled)
        self.local_ai_cb.setChecked(self.settings.correction.use_local_ai)
        self.save_transcripts_cb.setChecked(self.settings.privacy.save_transcripts)
        self.save_audio_cb.setChecked(self.settings.privacy.save_audio)
        self.telemetry_cb.setChecked(self.settings.privacy.telemetry)
        self.microphone_recording_cb.setChecked(self.settings.privacy.microphone_recording_allowed)

        # Propagate live flags to the dictation manager (if attached)
        if self.manager is not None:
            self.manager.history_enabled = self.settings.correction.enable_correction_review
            self.manager.formatting_enabled = self.settings.formatting.enabled
            self.manager.app_detection_enabled = self.settings.privacy.app_detection
            self.manager.surrounding_text_enabled = self.settings.privacy.read_surrounding_text
            self.manager.auto_apply_formatting = self.settings.formatting.auto_apply_formatting

    def _refresh_dictionary(self) -> None:
        terms = personalization_manager.list_terms()
        rows = []
        for entry in terms:
            rows.append(
                [
                    entry.term,
                    entry.preferred_spelling,
                    entry.category,
                    "—",
                    str(entry.usage_count or 0),
                ]
            )
        self.terms_table.set_rows(rows)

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
        self.info_text.set_lines(info_lines)

        # Debug log
        debug_log = app_dirs.logs / "debug.log"
        if debug_log.exists():
            try:
                text = debug_log.read_text(encoding="utf-8", errors="replace")
                lines = text.splitlines()
                self.log_text.set_lines(lines[-200:])
            except Exception as exc:
                self.log_text.set_lines([f"Error reading debug log: {exc}"])
        else:
            self.log_text.set_lines(["No debug log found."])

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
            self.vault_keys_list.set_lines(keys if keys else ["(empty)"])
        except Exception as exc:
            self.enc_vault_info.setText(f"Vault records: error ({exc})")
            self.vault_keys_list.set_lines([""])

    def _refresh_models(self) -> None:
        # Discover available models in HF cache + app models dir
        from vox.core.config import get_app_dirs
        app_dirs = get_app_dirs()
        cache_dir = app_dirs.models / "whisper"

        available = []
        if cache_dir.exists():
            for entry in cache_dir.iterdir():
                if entry.is_dir() and "faster-whisper" in entry.name:
                    parts = entry.name.split("--")
                    model_name = parts[-1] if parts else entry.name
                    available.append(model_name)

        loaded_model = None
        if self.manager is not None and self.manager.is_loaded:
            try:
                loaded_model = self.manager._engine._asr.model_id
            except AttributeError:
                loaded_model = None

        rows = []
        for name in available:
            status = "Loaded" if loaded_model == name else "Not loaded"
            rows.append([name, "~80 MB", "int8 (CPU)", status])
        self.models_table.set_rows(rows)

        # Update combo box
        current = self.model_combo.currentText()
        self.model_combo.clear()
        self.model_combo.addItems(available or ["tiny.int8", "base.int8", "small.int8"])
        if current in available:
            self.model_combo.setCurrentText(current)

        if self.manager is not None:
            self.model_combo.setEnabled(not self.manager.is_loaded)

    def _refresh_audio(self) -> None:
        try:
            import sounddevice as sd

            devices = sd.query_devices()
            default_idx = sd.default.device[0]
        except Exception:
            devices = []
            default_idx = None

        rows = []
        for i, dev in enumerate(devices):
            if dev.get("max_input_channels", 0) > 0:
                idx = i
                name = dev.get("name", "Unknown")
                sr = int(dev.get("default_samplerate", 0))
                status = "Default" if idx == default_idx else "Available"
                rows.append([name, str(idx), f"{sr} Hz", status])
        self.audio_table.set_rows(rows)

        # Update level meter from capture if running
        if self.manager is not None and self.manager.is_running:
            try:
                capture = self.manager._engine._capture
                if capture is not None:
                    level = capture.level()
                    self.level_meter.set_level(level)
                    self.level_text.setText(f"Level: {level:.3f}")
            except AttributeError:
                pass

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
        self.settings.correction.enable_correction_review = self.review_cb.isChecked()
        self.settings.formatting.enabled = self.format_cb.isChecked()
        self.settings.correction.use_local_ai = self.local_ai_cb.isChecked()
        self.settings.privacy.save_transcripts = self.save_transcripts_cb.isChecked()
        self.settings.privacy.save_audio = self.save_audio_cb.isChecked()
        self.settings.privacy.telemetry = self.telemetry_cb.isChecked()
        self.settings.privacy.microphone_recording_allowed = self.microphone_recording_cb.isChecked()

        # Propagate live flags to the dictation manager (if attached)
        if self.manager is not None:
            self.manager.history_enabled = self.settings.correction.enable_correction_review
            self.manager.formatting_enabled = self.settings.formatting.enabled
            self.manager.app_detection_enabled = self.settings.privacy.app_detection
            self.manager.surrounding_text_enabled = self.settings.privacy.read_surrounding_text
            self.manager.auto_apply_formatting = self.settings.formatting.auto_apply_formatting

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


def main() -> int:
    """Standalone entry point for the admin console."""
    app = QApplication(sys.argv)
    app.setApplicationName("Project Vox Admin")
    app.setStyleSheet(stylesheet())
    console = AdminConsole()
    console.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
