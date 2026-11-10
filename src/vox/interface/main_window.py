"""Main desktop window (Phase 1).

PySide6 interface with:
- Project Vox branding
- Start / Stop dictation buttons
- Microphone status
- Transcription preview
- Correction preview
- Settings access

The UI contains no transcription or correction logic — it only drives the
audio capture and displays results published on the event bus.
"""

from __future__ import annotations

import sys

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPlainTextEdit,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from vox.audio.capture import AudioCapture
from vox.audio.devices import AudioDevice
from vox.core.app import VoxApp
from vox.core.events import Event
from vox.core.logging import get_logger

logger = get_logger("interface")


class MainWindow(QMainWindow):
    def __init__(self, app: VoxApp) -> None:
        super().__init__()
        self._app = app
        self._capture: AudioCapture | None = None
        self.setWindowTitle("Project Vox — Local-First Voice Dictation")
        self.resize(820, 560)

        self._build_ui()
        self._wire_events()
        self._refresh_devices()

        # Poll audio state for the level meter / duration while recording.
        self._poll_timer = QTimer(self)
        self._poll_timer.setInterval(150)
        self._poll_timer.timeout.connect(self._poll_audio_state)
        self._poll_timer.start()

        logger.debug("Main window initialized")

    # -- UI construction ---------------------------------------------------

    def _build_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)

        # Branding header.
        header = QLabel("Project Vox")
        header_font = QFont()
        header_font.setPointSize(24)
        header_font.setBold(True)
        header.setFont(header_font)
        header.setAlignment(Qt.AlignmentFlag.AlignCenter)
        sub = QLabel("Local-first voice dictation, transcription & correction")
        sub.setAlignment(Qt.AlignmentFlag.AlignCenter)
        sub.setStyleSheet("color: #888;")
        root.addWidget(header)
        root.addWidget(sub)

        # Controls row.
        ctrl = QHBoxLayout()
        self.btn_start = QPushButton("▶ Start Dictation")
        self.btn_stop = QPushButton("■ Stop Dictation")
        self.btn_stop.setEnabled(False)
        self._btn_style()
        ctrl.addWidget(self.btn_start)
        ctrl.addWidget(self.btn_stop)
        ctrl.addStretch(1)
        root.addLayout(ctrl)

        # Microphone & status.
        mic_group = QGroupBox("Microphone")
        mic_layout = QHBoxLayout(mic_group)
        self.mic_combo = QComboBox()
        self.mic_combo.setMinimumWidth(300)
        self.btn_refresh = QPushButton("↻ Refresh")
        self.lbl_status = QLabel("Status: ready")
        self.lbl_level = QLabel("Level: —")
        self.lbl_duration = QLabel("Duration: 0.0 s")
        mic_layout.addWidget(QLabel("Device:"))
        mic_layout.addWidget(self.mic_combo)
        mic_layout.addWidget(self.btn_refresh)
        mic_layout.addStretch(1)
        mic_layout.addWidget(self.lbl_status)
        mic_layout.addWidget(self.lbl_level)
        mic_layout.addWidget(self.lbl_duration)
        root.addWidget(mic_group)

        # Transcription / correction previews.
        preview = QGridLayout()
        self.txt_raw = QPlainTextEdit()
        self.txt_raw.setPlaceholderText("Raw transcript appears here...")
        self.txt_raw.setReadOnly(True)
        self.txt_raw.setMaximumBlockCount(500)
        self.txt_corrected = QPlainTextEdit()
        self.txt_corrected.setPlaceholderText("Corrected transcript appears here...")
        self.txt_corrected.setReadOnly(True)
        self.txt_corrected.setMaximumBlockCount(500)
        preview.addWidget(QLabel("Raw transcript"), 0, 0)
        preview.addWidget(QLabel("Corrected transcript"), 0, 1)
        preview.addWidget(self.txt_raw, 1, 0)
        preview.addWidget(self.txt_corrected, 1, 1)
        preview.setColumnStretch(0, 1)
        preview.setColumnStretch(1, 1)
        root.addLayout(preview, stretch=1)

        # Footer: settings + copy.
        foot = QHBoxLayout()
        self.btn_settings = QPushButton("Settings…")
        self.btn_copy = QPushButton("Copy corrected text")
        self.btn_copy.setEnabled(False)
        foot.addWidget(self.btn_settings)
        foot.addStretch(1)
        foot.addWidget(self.btn_copy)
        root.addLayout(foot)

        self.statusBar().showMessage("Project Vox ready — no cloud APIs, no subscriptions")

    def _btn_style(self) -> None:
        self.btn_start.setStyleSheet("padding: 6px 14px; font-weight: bold;")
        self.btn_stop.setStyleSheet("padding: 6px 14px; font-weight: bold;")

    # -- wiring ------------------------------------------------------------

    def _wire_events(self) -> None:
        self.btn_start.clicked.connect(self._on_start)
        self.btn_stop.clicked.connect(self._on_stop)
        self.btn_refresh.clicked.connect(self._refresh_devices)
        self.btn_settings.clicked.connect(self._on_settings)
        self.btn_copy.clicked.connect(self._on_copy)
        self._app.event_bus.subscribe("audio.state", self._on_audio_state)
        self._app.event_bus.subscribe("audio.level", self._on_audio_level)

    # -- device list -------------------------------------------------------

    def _refresh_devices(self) -> None:
        self.mic_combo.blockSignals(True)
        self.mic_combo.clear()
        self._device_map: list[AudioDevice] = []
        try:
            devices = self._app.audio.list_devices() if self._app.audio else []
        except Exception as exc:
            logger.error("Failed to list devices: %s", exc)
            devices = []
            self.lbl_status.setText("Status: no microphones available")
        for d in devices:
            label = f"{d.name} ({d.host_api})"
            if d.is_default:
                label += " — default"
            self.mic_combo.addItem(label, d.index)
            self._device_map.append(d)
        self.mic_combo.blockSignals(False)
        if devices:
            self.lbl_status.setText(f"Status: {len(devices)} microphone(s) available")
        else:
            self.lbl_status.setText("Status: no microphones available")

    def _selected_device(self) -> AudioDevice | None:
        idx = self.mic_combo.currentIndex()
        if 0 <= idx < len(self._device_map):
            return self._device_map[idx]
        return None

    # -- actions -----------------------------------------------------------

    def _ensure_capture(self) -> AudioCapture:
        if self._capture is None:
            self._capture = AudioCapture(event_bus=self._app.event_bus)
        return self._capture

    def _on_start(self) -> None:
        device = self._selected_device()
        if device is None:
            self.lbl_status.setText("Status: no microphone selected")
            return
        cap = self._ensure_capture()
        try:
            cap.select_device(device)
            cap.start_recording(sample_rate=16000)
            self.btn_start.setEnabled(False)
            self.btn_stop.setEnabled(True)
            self.mic_combo.setEnabled(False)
            self.btn_refresh.setEnabled(False)
            self.lbl_status.setText(f"Status: recording from {device.name}")
            self.txt_raw.setPlainText("")
            self.txt_corrected.setPlainText("")
            self.btn_copy.setEnabled(False)
        except Exception as exc:
            logger.error("Failed to start recording: %s", exc)
            self.lbl_status.setText(f"Status: error — {exc}")

    def _on_stop(self) -> None:
        cap = self._capture
        if cap is None:
            return
        try:
            audio = cap.stop_recording()
            self.btn_start.setEnabled(True)
            self.btn_stop.setEnabled(False)
            self.mic_combo.setEnabled(True)
            self.btn_refresh.setEnabled(True)
            self.lbl_status.setText(f"Status: captured {audio.duration_s:.1f} s")
            self.lbl_duration.setText(f"Duration: {audio.duration_s:.1f} s")
            # Transcription/correction wired in Phase 4/5; placeholder now.
            self.txt_raw.setPlainText(
                "[Transcription backend not yet wired — Phase 4]\n"
                f"Captured {len(audio.samples)} samples at {audio.sample_rate} Hz "
                f"({audio.duration_s:.2f} s)."
            )
        except Exception as exc:
            logger.error("Failed to stop recording: %s", exc)
            self.lbl_status.setText(f"Status: error — {exc}")

    def _on_settings(self) -> None:
        self.statusBar().showMessage("Settings panel: Phase 12", 3000)

    def _on_copy(self) -> None:
        text = self.txt_corrected.toPlainText().strip()
        if text:
            QApplication.clipboard().setText(text)
            self.statusBar().showMessage("Corrected text copied to clipboard", 3000)

    # -- event handlers ----------------------------------------------------

    def _on_audio_state(self, event: Event) -> None:
        p = event.payload or {}
        if p.get("error"):
            self.lbl_status.setText(f"Status: error — {p['error']}")
        elif p.get("recording"):
            self.lbl_status.setText("Status: recording")
            dev = p.get("device") or ""
            self.lbl_level.setText(f"Level: — | {dev}")
        else:
            self.lbl_status.setText("Status: ready")

    def _on_audio_level(self, event: Event) -> None:
        level = (event.payload or {}).get("level", 0.0)
        self.lbl_level.setText(f"Level: {level:.3f}")

    def _poll_audio_state(self) -> None:
        if self._capture is None:
            return
        st = self._capture.state()
        if st.recording:
            self.lbl_duration.setText(f"Duration: {st.duration_s:.1f} s")

    def closeEvent(self, event) -> None:  # noqa: N802 (Qt override)
        self._poll_timer.stop()
        if self._capture is not None and self._capture.state().recording:
            self._capture.cancel_recording()
        self._app.shutdown()
        event.accept()


def run_ui() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("Project Vox")
    app.setOrganizationName("Project Vox")

    vox_app = VoxApp()
    vox_app.start()

    # Lazy-create audio capture now that the app is running.
    vox_app.audio = AudioCapture(event_bus=vox_app.event_bus)

    window = MainWindow(vox_app)
    window.show()
    try:
        return app.exec()
    finally:
        vox_app.shutdown()
