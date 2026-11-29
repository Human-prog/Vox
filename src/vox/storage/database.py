"""SQLite initialization for Project Vox local storage.

Stores settings, personal dictionary, and (optionally) transcript history.
Raw audio is never persisted to disk by default (privacy by design). All
tables live in a single SQLite database under the app data directory.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

from vox.core.config import get_app_dirs
from vox.core.errors import StorageError
from vox.core.logging import get_logger

logger = get_logger("storage")

SCHEMA_VERSION = 2

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS personal_dictionary (
    term TEXT PRIMARY KEY,
    preferred_spelling TEXT NOT NULL,
    category TEXT NOT NULL DEFAULT 'general',
    added_at TEXT NOT NULL DEFAULT (datetime('now')),
    usage_count INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS correction_preferences (
    original TEXT NOT NULL,
    corrected TEXT NOT NULL,
    context TEXT NOT NULL DEFAULT 'general',
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    approved INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS correction_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp TEXT NOT NULL DEFAULT (datetime('now')),
    category TEXT NOT NULL,
    original TEXT NOT NULL,
    corrected TEXT NOT NULL,
    start_char INTEGER NOT NULL,
    end_char INTEGER NOT NULL,
    confidence REAL NOT NULL,
    segment_id TEXT,
    applied INTEGER NOT NULL DEFAULT 0,
    reversed INTEGER NOT NULL DEFAULT 0
);

CREATE INDEX IF NOT EXISTS idx_personal_dictionary_category
    ON personal_dictionary(category);

CREATE INDEX IF NOT EXISTS idx_correction_history_segment
    ON correction_history(segment_id);

CREATE INDEX IF NOT EXISTS idx_correction_history_state
    ON correction_history(applied, reversed);
"""


def _db_path() -> Path:
    app_dirs = get_app_dirs()
    app_dirs.data.mkdir(parents=True, exist_ok=True)
    return app_dirs.data / "vox.db"


def get_connection() -> sqlite3.Connection:
    """Open (creating if necessary) the SQLite database and ensure schema."""
    try:
        conn = sqlite3.connect(str(_db_path()), timeout=30)
        conn.row_factory = sqlite3.Row
        conn.executescript(SCHEMA)
        # Record / migrate schema version (additive schema only — no
        # destructive migrations). Existing databases are brought forward
        # to the declared version by creating any missing tables above.
        cur = conn.execute(
            "SELECT value FROM meta WHERE key = ?", ("schema_version",)
        )
        row = cur.fetchone()
        if row is None:
            conn.execute(
                "INSERT INTO meta(key, value) VALUES (?, ?)",
                ("schema_version", str(SCHEMA_VERSION)),
            )
        elif int(row["value"]) < SCHEMA_VERSION:
            conn.execute(
                "UPDATE meta SET value = ? WHERE key = ?",
                (str(SCHEMA_VERSION), "schema_version"),
            )
        conn.commit()
        logger.debug("SQLite database ready: %s", _db_path())
        return conn
    except sqlite3.Error as exc:
        raise StorageError(f"Failed to initialize SQLite database: {exc}") from exc


def close_connection(conn: sqlite3.Connection) -> None:
    """Safely close a database connection."""
    try:
        conn.close()
    except sqlite3.Error as exc:
        logger.warning("Error closing database connection: %s", exc)
