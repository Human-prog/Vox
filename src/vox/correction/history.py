"""Phase 12 — Correction history: local, reviewable, undoable record of
every correction applied by the deterministic pipeline.

Design principles
-----------------
- Local-first: history lives in the same SQLite database as settings and
  the personal dictionary under %LOCALAPPDATA%\\Project Vox. Nothing is
  uploaded or sent outside the process.
- Reviewable: every correction is recorded with category, original text,
  corrected text, character span, confidence, and timestamp so a user or
  admin UI can surface pending corrections for review.
- Undoable: reversing a correction marks it ``reversed`` and returns the
  original text so the caller (DictationManager) can restore it in the
  target application via stable text insertion.
- Opt-in: recording is enabled by default but can be switched off
  (``CorrectionHistoryManager.enabled``); gated by
  ``CorrectionConfig.enable_correction_review`` in settings.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from vox.core.config import get_app_dirs
from vox.core.errors import StorageError
from vox.core.logging import get_logger
from vox.storage.database import SCHEMA, close_connection, get_connection

logger = get_logger("correction.history")


@dataclass
class CorrectionRecord:
    """A single recorded correction awaiting (or having undergone) review.

    Attributes
    ----------
    id : int | None
        Row id assigned on insert; None for unsaved records.
    timestamp : str
        ISO-8601 UTC timestamp when the correction was recorded.
    category : str
        Correction category (e.g. 'filler', 'repetition', 'grammar',
        'self_correction').
    original : str
        Text before the correction (what was originally dictated).
    corrected : str
        Text after the correction (what was inserted).
    start_char : int
        Start character index of the original text within the segment.
    end_char : int
        End character index (exclusive) of the original text within the
        segment.
    confidence : float
        Confidence score of the correction (0.0–1.0).
    segment_id : str | None
        Optional identifier of the dictation segment this correction
        belongs to.
    applied : bool
        Whether the corrected text was inserted into the target app.
    reversed : bool
        Whether the correction has been reversed (original text
        restored).
    """

    id: Optional[int] = None
    timestamp: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )
    category: str = ""
    original: str = ""
    corrected: str = ""
    start_char: int = 0
    end_char: int = 0
    confidence: float = 0.0
    segment_id: Optional[str] = None
    applied: bool = False
    reversed: bool = False

    @property
    def pending(self) -> bool:
        """True if the correction has been applied but not reversed."""
        return self.applied and not self.reversed


class CorrectionHistoryManager:
    """SQLite-backed store for correction history with review/undo support.

    Parameters
    ----------
    enabled : bool
        Whether corrections are recorded. Disabled = no-op recording
        (history can still be queried for previously recorded entries).
    db_path : Path | None
        Explicit database path. Defaults to the app data SQLite database
        (``get_app_dirs().data / "vox.db"``). Used by tests.
    """

    def __init__(
        self,
        enabled: bool = True,
        db_path: Optional[Path] = None,
    ) -> None:
        self.enabled = enabled
        self._db_path = db_path

    # -- connection ----------------------------------------------------------

    def _connect(self) -> sqlite3.Connection:
        if self._db_path is not None:
            self._db_path.parent.mkdir(parents=True, exist_ok=True)
            conn = sqlite3.connect(str(self._db_path), timeout=30)
            # Idempotent schema init for caller-supplied paths (tests,
            # tooling). The app database is initialized by get_connection().
            conn.executescript(SCHEMA)
        else:
            conn = get_connection()  # ensures schema incl. correction_history
        conn.row_factory = sqlite3.Row
        return conn

    # -- recording -----------------------------------------------------------

    def record(
        self,
        category: str,
        original: str,
        corrected: str,
        start_char: int,
        end_char: int,
        confidence: float,
        segment_id: Optional[str] = None,
    ) -> Optional[int]:
        """Record a single correction. Returns the new row id, or None when
        recording is disabled.
        """
        if not self.enabled:
            return None
        try:
            conn = self._connect()
            try:
                cur = conn.execute(
                    """
                    INSERT INTO correction_history
                        (timestamp, category, original, corrected,
                         start_char, end_char, confidence, segment_id,
                         applied, reversed)
                    VALUES (datetime('now'), ?, ?, ?, ?, ?, ?, ?, 0, 0)
                    """,
                    (
                        category,
                        original,
                        corrected,
                        int(start_char),
                        int(end_char),
                        float(confidence),
                        segment_id,
                    ),
                )
                conn.commit()
                lastrowid = cur.lastrowid
                return int(lastrowid if lastrowid is not None else 0)
            finally:
                close_connection(conn)
        except sqlite3.Error as exc:
            logger.warning("Failed to record correction: %s", exc)
            raise StorageError(f"Failed to record correction: {exc}") from exc

    def record_many(
        self,
        corrections: list,
        segment_id: Optional[str] = None,
    ) -> list[int]:
        """Record many corrections (duck-typed: each item must expose
        ``category``, ``original``, ``corrected``, ``start_char``,
        ``end_char``, ``confidence`` attributes, e.g. ``Correction``).

        Returns the list of new row ids (empty when recording disabled).
        """
        if not self.enabled or not corrections:
            return []
        ids: list[int] = []
        try:
            conn = self._connect()
            try:
                for c in corrections:
                    cur = conn.execute(
                        """
                        INSERT INTO correction_history
                            (timestamp, category, original, corrected,
                             start_char, end_char, confidence, segment_id,
                             applied, reversed)
                        VALUES (datetime('now'), ?, ?, ?, ?, ?, ?, ?, 0, 0)
                        """,
                        (
                            c.category,
                            c.original,
                            c.corrected,
                            int(c.start_char),
                            int(c.end_char),
                            float(c.confidence),
                            segment_id,
                        ),
                    )
                    ids.append(int(cur.lastrowid))
                conn.commit()
            finally:
                close_connection(conn)
        except sqlite3.Error as exc:
            logger.warning("Failed to record corrections: %s", exc)
            raise StorageError(f"Failed to record corrections: {exc}") from exc
        return ids

    # -- queries -------------------------------------------------------------

    def get(self, record_id: int) -> Optional[CorrectionRecord]:
        """Return the record with ``record_id``, or None if absent."""
        try:
            conn = self._connect()
            try:
                cur = conn.execute(
                    "SELECT * FROM correction_history WHERE id = ?",
                    (record_id,),
                )
                row = cur.fetchone()
            finally:
                close_connection(conn)
        except sqlite3.Error as exc:
            logger.warning("Failed to read correction %d: %s", record_id, exc)
            raise StorageError(f"Failed to read correction {record_id}: {exc}") from exc
        if row is None:
            return None
        return self._row_to_record(row)

    def list_pending(self, limit: int = 100) -> list[CorrectionRecord]:
        """Applied-but-not-reversed corrections, newest first (review queue)."""
        return self._query(
            "SELECT * FROM correction_history WHERE applied = 1 AND reversed = 0 "
            "ORDER BY timestamp DESC LIMIT ?",
            (limit,),
        )

    def list_applied(self, limit: int = 100) -> list[CorrectionRecord]:
        """All applied corrections (including reversed), newest first."""
        return self._query(
            "SELECT * FROM correction_history WHERE applied = 1 "
            "ORDER BY timestamp DESC LIMIT ?",
            (limit,),
        )

    def list_all(self, limit: int = 200) -> list[CorrectionRecord]:
        """Every recorded correction, newest first."""
        return self._query(
            "SELECT * FROM correction_history ORDER BY timestamp DESC LIMIT ?",
            (limit,),
        )

    def _query(self, sql: str, params: tuple) -> list[CorrectionRecord]:
        try:
            conn = self._connect()
            try:
                cur = conn.execute(sql, params)
                rows = cur.fetchall()
            finally:
                close_connection(conn)
        except sqlite3.Error as exc:
            logger.warning("Failed to query correction history: %s", exc)
            raise StorageError(f"Failed to query correction history: {exc}") from exc
        return [self._row_to_record(row) for row in rows]

    @staticmethod
    def _row_to_record(row: sqlite3.Row) -> CorrectionRecord:
        return CorrectionRecord(
            id=row["id"],
            timestamp=row["timestamp"],
            category=row["category"],
            original=row["original"],
            corrected=row["corrected"],
            start_char=row["start_char"],
            end_char=row["end_char"],
            confidence=row["confidence"],
            segment_id=row["segment_id"],
            applied=bool(row["applied"]),
            reversed=bool(row["reversed"]),
        )

    # -- mutation (review / undo) --------------------------------------------

    def mark_applied(self, record_id: int) -> bool:
        """Mark a correction as applied (inserted into the target app).

        Returns True if a row was updated.
        """
        try:
            conn = self._connect()
            try:
                cur = conn.execute(
                    "UPDATE correction_history SET applied = 1 WHERE id = ?",
                    (record_id,),
                )
                conn.commit()
                return (cur.rowcount or 0) > 0
            finally:
                close_connection(conn)
        except sqlite3.Error as exc:
            logger.warning("Failed to mark correction applied: %s", exc)
            raise StorageError(
                f"Failed to mark correction {record_id} applied: {exc}"
            ) from exc

    def mark_applied_many(self, record_ids: list[int]) -> int:
        """Mark multiple corrections as applied. Returns count updated."""
        if not record_ids:
            return 0
        try:
            conn = self._connect()
            try:
                cur = conn.executemany(
                    "UPDATE correction_history SET applied = 1 WHERE id = ?",
                    [(rid,) for rid in record_ids],
                )
                conn.commit()
                return cur.rowcount or 0
            finally:
                close_connection(conn)
        except sqlite3.Error as exc:
            logger.warning("Failed to mark corrections applied: %s", exc)
            raise StorageError(f"Failed to mark corrections applied: {exc}") from exc

    def reverse(self, record_id: int) -> Optional[str]:
        """Reverse (undo) a correction.

        Marks the record ``reversed = 1`` and returns the ``original`` text
        so the caller can restore it in the target application. Returns None
        if the record is absent or already reversed.
        """
        record = self.get(record_id)
        if record is None:
            return None
        if record.reversed:
            return None
        try:
            conn = self._connect()
            try:
                conn.execute(
                    "UPDATE correction_history SET reversed = 1 WHERE id = ?",
                    (record_id,),
                )
                conn.commit()
            finally:
                close_connection(conn)
        except sqlite3.Error as exc:
            logger.warning("Failed to reverse correction %d: %s", record_id, exc)
            raise StorageError(f"Failed to reverse correction {record_id}: {exc}") from exc
        logger.debug("Reversed correction id=%d category=%s", record_id, record.category)
        return record.original

    def clear_history(self) -> int:
        """Delete all correction history. Returns the number of rows deleted."""
        try:
            conn = self._connect()
            try:
                cur = conn.execute("DELETE FROM correction_history")
                conn.commit()
                return cur.rowcount or 0
            finally:
                close_connection(conn)
        except sqlite3.Error as exc:
            logger.warning("Failed to clear correction history: %s", exc)
            raise StorageError(f"Failed to clear correction history: {exc}") from exc

    def prune_older_than(self, days: int) -> int:
        """Delete recorded corrections older than ``days`` days. Returns count."""
        try:
            conn = self._connect()
            try:
                cur = conn.execute(
                    """
                    DELETE FROM correction_history
                    WHERE timestamp < datetime('now', ?)
                    """,
                    (f"-{days} days",),
                )
                conn.commit()
                return cur.rowcount or 0
            finally:
                close_connection(conn)
        except sqlite3.Error as exc:
            logger.warning("Failed to prune correction history: %s", exc)
            raise StorageError(f"Failed to prune correction history: {exc}") from exc


# ---------------------------------------------------------------------------
# (get_connection and SCHEMA are imported at the top of this module.)
# ---------------------------------------------------------------------------
