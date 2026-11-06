"""Abstract interface for Voice Activity Detection.

The VAD layer sits between audio capture and transcription. It classifies
short audio frames as speech or non-speech so the pipeline can:
- start recording automatically when speech begins
- stop recording after a period of silence
- feed only speech segments to the transcription engine

Silero VAD (ONNX) is the reference implementation; this protocol keeps
the rest of the app decoupled from any specific VAD backend.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol, runtime_checkable


@dataclass
class FrameResult:
    """Classification of a single audio frame."""
    is_speech: bool
    confidence: float  # 0.0 - 1.0, speech probability
    start_sample: int  # frame start sample (in original sample rate)
    duration_samples: int


@dataclass
class Segment:
    """A contiguous speech segment detected by VAD."""
    start_sample: int
    end_sample: int
    start_seconds: float
    end_seconds: float
    avg_confidence: float


@runtime_checkable
class VoiceActivityDetector(Protocol):
    """Any VAD backend must follow this protocol."""

    @property
    def sample_rate(self) -> int:
        """Sample rate the VAD expects (typically 16000)."""

    @property
    def frame_samples(self) -> int:
        """Number of samples per frame the VAD expects."""

    def is_loaded(self) -> bool:
        """Whether the VAD model is loaded and ready."""

    def load_model(self, model_path: str | None = None) -> None:
        """Load the VAD model."""

    def classify_frame(self, samples, sample_rate: int) -> FrameResult:
        """Classify one frame of mono float32 audio.

        ``samples`` is expected to be exactly ``frame_samples`` long at the
        VAD's native sample rate. Resample/mono first if needed.
        """

    def classify_stream(self, samples, sample_rate: int) -> list[FrameResult]:
        """Classify every non-overlapping frame in a buffer of samples."""

    def find_speech_segments(
        self, samples, sample_rate: int, min_speech_s: float = 0.25,
        min_silence_s: float = 0.5,
    ) -> list[Segment]:
        """Return [(start_sample, end_sample), ...] speech segments."""
        ...
