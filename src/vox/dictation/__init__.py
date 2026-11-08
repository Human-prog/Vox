"""Phase 11 — Real-time dictation package.

Provides streaming audio capture, partial transcripts, and stable text
insertion for live dictation into Windows applications.

Core components:
- StreamingDictationEngine: audio chunks -> VAD -> ASR -> partial/final transcripts
- StableTextInserter: tracks inserted vs pending text, handles partial->final transitions
- DictationManager: high-level orchestrator coordinating all subsystems

All features are opt-in and disabled by default. Nothing records keys,
monitors the clipboard continuously, or sends data outside the process.
"""

from __future__ import annotations

from .manager import DictationManager, dictation_manager
from .insertion import StableTextInserter
from .streaming import (
    StreamingDictationEngine,
    PartialTranscript,
    FinalTranscript,
)
from .ui.dictation_window import DictationWindow

__all__ = [
    "DictationManager",
    "dictation_manager",
    "StableTextInserter",
    "StreamingDictationEngine",
    "PartialTranscript",
    "FinalTranscript",
    "DictationWindow",
]
