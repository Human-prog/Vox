"""Phase 10 — Text snippets for fast insertion of preset phrases.

Snippets are user-defined short triggers that expand to longer text,
inserted into the focused Windows text field. Stored locally in a JSON
file under the app data directory — never uploaded, never shared.
"""

from vox.snippets.snippets import SnippetManager, snippet_manager

__all__ = ["SnippetManager", "snippet_manager"]
