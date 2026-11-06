"""Main application class (Phase 1).

Owns the application lifecycle: configuration, settings, SQLite storage,
event bus, and the lazy-initialized subsystem interfaces (audio, transcription,
correction, personalization, Windows integration). Coordinates startup and
clean shutdown.
"""

from __future__ import annotations

from typing import Any, Optional

from vox.core.config import SettingsModel, default_settings, get_app_dirs
from vox.core.errors import VoxError
from vox.core.events import EventBus
from vox.core.logging import get_logger, setup_logging
from vox.settings.manager import load_settings, save_settings
from vox.storage.database import close_connection, get_connection

logger = get_logger("app")


class VoxApp:
    """Project Vox application core."""

    def __init__(self) -> None:
        setup_logging()
        logger.info("Project Vox starting (phase 1 foundation)")

        self.event_bus = EventBus()
        self.settings = default_settings()
        self._db_conn: object = None
        self._running = False

        # Subsystem interfaces (set lazily during startup; kept optional so the
        # app can start even if a subsystem backend is not yet implemented).
        self.audio: Any = None
        self.transcription: Any = None
        self.correction: Any = None
        self.personalization: Any = None
        self.windows: Any = None

    # -- lifecycle ----------------------------------------------------------

    def start(self) -> None:
        """Initialize configuration, storage, and subsystems."""
        if self._running:
            return
        self._running = True

        # Load persisted settings (fall back to defaults).
        try:
            self.settings = load_settings()
            logger.info("Settings loaded")
        except Exception as exc:  # pragma: no cover - defensive
            logger.warning("Failed to load settings, using defaults: %s", exc)
            self.settings = default_settings()

        # Initialize SQLite storage.
        try:
            self._db_conn = get_connection()
            logger.info("SQLite storage initialized")
        except Exception as exc:
            logger.error("Storage initialization failed: %s", exc)
            # Non-fatal: personalization/history simply won't persist.
            self._db_conn = None

        logger.info("Project Vox started")

    def shutdown(self) -> None:
        """Clean shutdown: save settings, close storage, stop subsystems."""
        logger.info("Project Vox shutting down")
        try:
            save_settings(self.settings)
            logger.info("Settings saved")
        except Exception as exc:
            logger.error("Failed to save settings: %s", exc)

        # Stop any active recording.
        if self.audio is not None and getattr(self.audio, "state", None):
            try:
                if self.audio.state().recording:
                    self.audio.cancel_recording()
            except Exception as exc:
                logger.warning("Error cancelling recording on shutdown: %s", exc)

        if self._db_conn is not None:
            close_connection(self._db_conn)
            self._db_conn = None

        self._running = False
        logger.info("Project Vox stopped")

    @property
    def running(self) -> bool:
        return self._running

    def is_ready(self) -> bool:
        """True when the app is ready to dictate (audio device available)."""
        if self.audio is None:
            return False
        try:
            return self.audio.current_device() is not None
        except Exception:
            return False
