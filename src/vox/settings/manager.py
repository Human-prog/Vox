"""Settings persistence layer.

Loads and saves the pydantic ``SettingsModel`` to SQLite. Falls back to
in-memory defaults if storage is unavailable, so the app never crashes purely
because settings can't be read/written.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone

from vox.core.config import SettingsModel, default_settings
from vox.core.errors import SettingsError, StorageError
from vox.core.logging import get_logger
from vox.storage.database import close_connection, get_connection

logger = get_logger("settings")


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def load_settings() -> SettingsModel:
    """Load settings from SQLite, returning defaults if none are stored."""
    try:
        conn = get_connection()
        try:
            row = conn.execute(
                "SELECT value FROM settings WHERE key = ?", ("app_settings",)
            ).fetchone()
        finally:
            close_connection(conn)
    except StorageError:
        logger.warning("Could not read settings; using defaults")
        return default_settings()

    if row is None:
        return default_settings()

    try:
        data = json.loads(row["value"])
        return SettingsModel.model_validate(data)
    except (json.JSONDecodeError, ValueError) as exc:
        logger.warning("Stored settings are invalid (%s); using defaults", exc)
        return default_settings()


def save_settings(settings: SettingsModel) -> None:
    """Persist settings to SQLite."""
    try:
        conn = get_connection()
        try:
            conn.execute(
                "INSERT INTO settings(key, value, updated_at) VALUES (?, ?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value, "
                "updated_at=excluded.updated_at",
                ("app_settings", settings.model_dump_json(), _now_iso()),
            )
            conn.commit()
        finally:
            close_connection(conn)
    except StorageError as exc:
        logger.error("Failed to persist settings: %s", exc)
        raise SettingsError(f"Failed to persist settings: {exc}") from exc
