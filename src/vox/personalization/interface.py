"""Abstract interface for the personalization system.

Holds the personal dictionary, correction learning preferences, and
contextual vocabulary. All data is stored locally and never uploaded.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol, runtime_checkable


@dataclass
class DictionaryEntry:
    term: str
    preferred_spelling: str
    category: str = "general"
    usage_count: int = 0


@runtime_checkable
class PersonalizationManager(Protocol):
    """Any personalization backend must implement this protocol."""

    def add_term(self, entry: DictionaryEntry) -> None:
        """Add or update a personal dictionary term."""

    def get_term(self, term: str) -> DictionaryEntry | None:
        """Look up a term by its spoken form."""

    def list_terms(self, category: str | None = None) -> list[DictionaryEntry]:
        """List all dictionary terms, optionally filtered by category."""

    def remove_term(self, term: str) -> bool:
        """Remove a term. Returns True if it existed."""

    def record_correction(self, original: str, corrected: str, context: str) -> None:
        """Record a user-approved correction for potential learning."""

    def export_terms(self) -> list[dict]:
        """Export all terms as plain dicts (for backup/import)."""

    def import_terms(self, terms: list[dict]) -> int:
        """Import terms; returns count imported."""

    def clear_all(self) -> None:
        """Delete all personalization data (privacy: user-controlled reset)."""
