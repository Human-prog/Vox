"""Abstract interface for speech recognition backends.

The transcription engine sits behind this interface so the rest of the
application never depends on a specific ASR backend (whisper.cpp,
faster-whisper, etc.). Swapping backends requires only a new implementation;
the correction system and UI are unchanged.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol, runtime_checkable


@dataclass
class TranscriptionResult:
    """Raw output from a recognition backend, preserved separately from
    corrected text."""
    text: str
    language: str
    segments: list[dict] = field(default_factory=list)
    confidence: float | None = None
    backend: str = ""
    model: str = ""
    processing_duration_s: float = 0.0


@runtime_checkable
class TranscriptionEngine(Protocol):
    """Any ASR backend must implement this protocol."""

    @property
    def name(self) -> str:
        """Human-readable backend name."""

    @property
    def model_id(self) -> str:
        """Identifier of the loaded model."""

    def is_loaded(self) -> bool:
        """Whether a model is currently loaded in memory."""

    def load_model(self, model: str, **kwargs) -> None:
        """Load a recognition model."""

    def unload_model(self) -> None:
        """Unload the model to free memory."""

    def transcribe(self, audio_samples, sample_rate: int) -> TranscriptionResult:
        """Transcribe mono float32 audio samples at ``sample_rate`` Hz.

        ``audio_samples`` is a 1-D sequence of float32 in [-1.0, 1.0].
        """
