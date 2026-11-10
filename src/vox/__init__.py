"""Project Vox — local-first voice dictation, transcription, and intelligent correction.

Consumer-ready offline voice dictation for Windows. All essential transcription
and correction runs locally; no cloud API required for core features.

Phase 17 — all planned phases complete; microphone protection settings, admin
console with 8 tabs, voice data security, and first-run setup ready for release.
"""

__version__ = "1.0.0"
__phase__ = 17
__license__ = "Proprietary - original work"
__author__ = "Arega"
__description__ = "Local-first AI voice dictation, transcription, and intelligent correction for Windows"

__all__ = [
    "app",
    "DictationManager",
    "admin",
    "core",
    "audio",
    "transcription",
    "correction",
    "personalization",
    "privacy",
    "security",
    "settings",
    "snippets",
    "storage",
    "vad",
    "windows",
    "formatting",
    "dictation",
]

try:
    from vox.dictation.manager import dictation_manager
except Exception:  # pragma: no cover - optional heavy deps
    dictation_manager = None