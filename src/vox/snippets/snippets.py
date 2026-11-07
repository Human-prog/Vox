"""Phase 10 — Snippet manager for preset text insertion.

Snippets are name → text mappings stored locally in a JSON file.
They can be inserted into the focused Windows text field via the
WindowsIntegration subsystem. All data stays on-device.
"""

from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Callable, Optional

from vox.core.config import get_app_dirs
from vox.core.errors import VoxError
from vox.core.logging import get_logger

logger = get_logger("snippets")


class SnippetError(VoxError):
    """Raised when snippet operations fail."""


class SnippetManager:
    """Manages user-defined text snippets for fast insertion.

    Snippets persist to a JSON file under ``%LOCALAPPDATA%\\Project Vox\\data\\snippets.json``.
    All operations are thread-safe. Insertion requires a
    ``WindowsIntegration``-compatible object with an ``insert_text(text)`` method.
    """

    def __init__(self, snippets_file: Optional[Path] = None) -> None:
        if snippets_file is None:
            app_dirs = get_app_dirs()
            app_dirs.data.mkdir(parents=True, exist_ok=True)
            snippets_file = app_dirs.data / "snippets.json"
        self._file = snippets_file
        self._lock = threading.Lock()
        self._snippets: dict[str, str] = {}
        self._load()

    # -- persistence --------------------------------------------------------

    def _load(self) -> None:
        """Load snippets from the JSON file (silent on missing/invalid)."""
        try:
            if not self._file.exists():
                self._snippets = {}
                return
            with self._file.open("r", encoding="utf-8") as fh:
                data = json.load(fh)
            if not isinstance(data, dict):
                logger.warning("Snippets file is not a dict; starting empty")
                self._snippets = {}
                return
            # Validate all values are strings
            self._snippets = {
                str(k): str(v) for k, v in data.items() if isinstance(v, str)
            }
            logger.info("Loaded %d snippets from %s", len(self._snippets), self._file)
        except (json.JSONDecodeError, OSError) as exc:
            logger.warning("Failed to load snippets (%s); starting empty", exc)
            self._snippets = {}

    def save(self) -> None:
        """Persist snippets to the JSON file."""
        with self._lock:
            data = dict(self._snippets)
        try:
            self._file.parent.mkdir(parents=True, exist_ok=True)
            with self._file.open("w", encoding="utf-8") as fh:
                json.dump(data, fh, indent=2, ensure_ascii=False)
            logger.debug("Saved %d snippets to %s", len(data), self._file)
        except OSError as exc:
            logger.error("Failed to save snippets: %s", exc)
            raise SnippetError(f"Failed to save snippets: {exc}") from exc

    # -- CRUD ---------------------------------------------------------------

    def add_snippet(self, name: str, text: str) -> None:
        """Add or update a snippet. Name must be non-empty."""
        name = name.strip()
        if not name:
            raise SnippetError("Snippet name cannot be empty")
        if not text:
            raise SnippetError("Snippet text cannot be empty")
        with self._lock:
            self._snippets[name] = text
        logger.debug("Added snippet %r (%d chars)", name, len(text))

    def get_snippet(self, name: str) -> Optional[str]:
        """Return snippet text by name, or None if not found."""
        with self._lock:
            return self._snippets.get(name.strip())

    def list_snippets(self) -> dict[str, str]:
        """Return a copy of all snippets (name → text)."""
        with self._lock:
            return dict(self._snippets)

    def remove_snippet(self, name: str) -> bool:
        """Remove a snippet by name. Returns True if removed, False if not found."""
        with self._lock:
            removed = self._snippets.pop(name.strip(), None) is not None
        if removed:
            logger.debug("Removed snippet %r", name)
        return removed

    def clear(self) -> None:
        """Remove all snippets."""
        with self._lock:
            count = len(self._snippets)
            self._snippets.clear()
        logger.info("Cleared %d snippets", count)

    # -- insertion ----------------------------------------------------------

    def insert_snippet(
        self,
        name: str,
        inserter: Optional[Callable[[str], None]] = None,
    ) -> None:
        """Insert a snippet's text into the focused window.

        Parameters
        ----------
        name : str
            Snippet name.
        inserter : callable | None
            Callable accepting a string (e.g. ``WindowsIntegration.insert_text``).
            If None, the snippet text is returned but not inserted.
        """
        text = self.get_snippet(name)
        if text is None:
            logger.warning("Snippet %r not found", name)
            return
        if inserter is not None:
            try:
                inserter(text)
                logger.info("Inserted snippet %r (%d chars)", name, len(text))
            except Exception as exc:
                logger.error("Failed to insert snippet %r: %s", name, exc)
                raise SnippetError(f"Failed to insert snippet {name!r}: {exc}") from exc

    # -- convenience --------------------------------------------------------

    def __len__(self) -> int:
        with self._lock:
            return len(self._snippets)

    def __contains__(self, name: str) -> bool:
        with self._lock:
            return name.strip() in self._snippets


# Singleton instance — snippets load from the default app data path.
snippet_manager = SnippetManager()
