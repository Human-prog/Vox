"""SQLite-backed personalization manager for Project Vox.

Implements the PersonalizationManager protocol using the local SQLite
database. All data is stored locally and never uploaded or used for
external training. Terms persist between sessions.
"""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from vox.core.config import get_app_dirs
from vox.core.errors import StorageError
from vox.core.logging import get_logger
from vox.personalization.interface import (
    DictionaryEntry,
    PersonalizationManager,
)
from vox.storage.database import close_connection, get_connection

logger = get_logger("personalization")


class PersonalizationManagerImpl(PersonalizationManager):
    """SQLite implementation of PersonalizationManager.

    Stores dictionary entries and correction preferences in the local
    vox.db SQLite database. All persistence is local-first; nothing is
    uploaded.
    """

    def __init__(self) -> None:
        self._db_path: Path | None = None
        self._initialized = False

    def _ensure_initialized(self) -> None:
        """Open the database connection once to ensure schema exists."""
        if self._initialized:
            return
        try:
            conn = get_connection()
            close_connection(conn)
        except StorageError as exc:
            logger.warning("Could not initialize personalization DB: %s", exc)
        self._initialized = True

    # -- Dictionary term operations ---------------------------------------

    def add_term(self, entry: DictionaryEntry) -> None:
        self._ensure_initialized()
        conn = get_connection()
        try:
            conn.execute(
                "INSERT INTO personal_dictionary(term, preferred_spelling, category, added_at, usage_count) "
                "VALUES(?, ?, ?, datetime('now'), ?) "
                "ON CONFLICT(term) DO UPDATE SET "
                "preferred_spelling=excluded.preferred_spelling, "
                "category=excluded.category, usage_count=usage_count + 1",
                (
                    entry.term.lower(),
                    entry.preferred_spelling,
                    entry.category,
                    entry.usage_count,
                ),
            )
            conn.commit()
        finally:
            close_connection(conn)
        logger.info("Added dictionary term: %s -> %s", entry.term, entry.preferred_spelling)

    def get_term(self, term: str) -> Optional[DictionaryEntry]:
        self._ensure_initialized()
        conn = get_connection()
        try:
            row = conn.execute(
                "SELECT term, preferred_spelling, category, added_at, usage_count "
                "FROM personal_dictionary WHERE term = ?",
                (term.lower(),),
            ).fetchone()
        finally:
            close_connection(conn)
        if row is None:
            return None
        return DictionaryEntry(
            term=row["term"],
            preferred_spelling=row["preferred_spelling"],
            category=row["category"],
            usage_count=row["usage_count"],
        )

    def list_terms(self, category: Optional[str] = None) -> list[DictionaryEntry]:
        self._ensure_initialized()
        conn = get_connection()
        try:
            if category:
                rows = conn.execute(
                    "SELECT term, preferred_spelling, category, added_at, usage_count "
                    "FROM personal_dictionary WHERE category = ? ORDER BY term",
                    (category,),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT term, preferred_spelling, category, added_at, usage_count "
                    "FROM personal_dictionary ORDER BY term",
                ).fetchall()
        finally:
            close_connection(conn)
        return [
            DictionaryEntry(
                term=row["term"],
                preferred_spelling=row["preferred_spelling"],
                category=row["category"],
                usage_count=row["usage_count"],
            )
            for row in rows
        ]

    def remove_term(self, term: str) -> bool:
        self._ensure_initialized()
        conn = get_connection()
        try:
            cur = conn.execute(
                "DELETE FROM personal_dictionary WHERE term = ?", (term.lower(),)
            )
            conn.commit()
            removed = cur.rowcount > 0
        finally:
            close_connection(conn)
        if removed:
            logger.info("Removed dictionary term: %s", term)
        return removed

    # -- Correction preference recording ---------------------------------

    def record_correction(
        self, original: str, corrected: str, context: str = "general"
    ) -> None:
        self._ensure_initialized()
        conn = get_connection()
        try:
            conn.execute(
                "INSERT INTO correction_preferences(original, corrected, context, created_at, approved) "
                "VALUES(?, ?, ?, datetime('now'), 1)",
                (
                    original.lower(),  # lowercase original for consistent lookup
                    corrected,          # preserve corrected case (proper nouns, etc.)
                    context,
                ),
            )
            conn.commit()
        finally:
            close_connection(conn)
        logger.debug("Recorded correction: %r -> %r", original, corrected)

    def export_terms(self) -> list[dict]:
        self._ensure_initialized()
        conn = get_connection()
        try:
            rows = conn.execute(
                "SELECT term, preferred_spelling, category, added_at, usage_count "
                "FROM personal_dictionary ORDER BY term",
            ).fetchall()
        finally:
            close_connection(conn)
        return [
            {
                "term": row["term"],
                "preferred_spelling": row["preferred_spelling"],
                "category": row["category"],
                "added_at": row["added_at"],
                "usage_count": row["usage_count"],
            }
            for row in rows
        ]

    def import_terms(self, terms: list[dict]) -> int:
        self._ensure_initialized()
        imported = 0
        conn = get_connection()
        try:
            for entry in terms:
                conn.execute(
                    "INSERT INTO personal_dictionary(term, preferred_spelling, category, added_at, usage_count) "
                    "VALUES(?, ?, ?, datetime('now'), ?) "
                    "ON CONFLICT(term) DO UPDATE SET "
                    "preferred_spelling=excluded.preferred_spelling",
                    (
                        entry.get("term", "").lower(),
                        entry.get("preferred_spelling", ""),
                        entry.get("category", "general"),
                        entry.get("usage_count", 0),
                    ),
                )
                imported += 1
            conn.commit()
        finally:
            close_connection(conn)
        logger.info("Imported %d dictionary terms", imported)
        return imported

    def clear_all(self) -> None:
        self._ensure_initialized()
        conn = get_connection()
        try:
            conn.execute("DELETE FROM personal_dictionary")
            conn.execute("DELETE FROM correction_preferences")
            conn.commit()
        finally:
            close_connection(conn)
        logger.warning("Cleared all personalization data")


# Singleton instance for convenience.
personalization_manager = PersonalizationManagerImpl()