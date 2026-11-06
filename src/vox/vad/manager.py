"""VAD Manager: higher-level speech/silence segmentation logic.

Wraps a :class:`VoiceActivityDetector` and provides:
- streaming classification with a sliding window
- speech activity detection (is-speech-now)
- auto-stop logic (stop after N seconds of silence)
- segment extraction for transcription

Decouples the audio capture and transcription layers from VAD details.
"""

from __future__ import annotations

import threading
import time
from collections import deque

import numpy as np

from vox.audio.processing import AudioProcessor
from vox.core.errors import AudioCaptureError
from vox.core.events import Event, EventBus
from vox.core.logging import get_logger
from vox.vad.interface import FrameResult, Segment, VoiceActivityDetector

logger = get_logger("vad.manager")


class VADManager:
    """Orchestrates VAD over a live or buffered audio stream."""

    def __init__(
        self,
        vad: VoiceActivityDetector,
        event_bus: EventBus | None = None,
        sample_rate: int = 16000,
        silence_threshold_s: float = 1.0,
        speech_threshold_s: float = 0.3,
        speech_confidence: float = 0.5,
    ) -> None:
        self.vad = vad
        self.event_bus = event_bus or EventBus()
        self.sample_rate = sample_rate
        self.silence_threshold_s = silence_threshold_s
        self.speech_threshold_s = speech_threshold_s
        self.speech_confidence = speech_confidence

        self._lock = threading.Lock()
        self._running = False
        self._frames: deque[FrameResult] = deque(maxlen=500)
        self._speech_start_time: float | None = None
        self._silence_start_time: float | None = None
        self._last_speech_time: float | None = None
        self._session_start_time: float | None = None
        self._on_speech_detected = None
        self._on_silence_detected = None
        self._on_segment_complete = None

    # -- configuration -----------------------------------------------------

    def set_callbacks(
        self,
        on_speech_detected=None,
        on_silence_detected=None,
        on_segment_complete=None,
    ) -> None:
        self._on_speech_detected = on_speech_detected
        self._on_silence_detected = on_silence_detected
        self._on_segment_complete = on_segment_complete

    # -- streaming ---------------------------------------------------------

    def start_session(self) -> None:
        with self._lock:
            self._frames.clear()
            self._speech_start_time = None
            self._silence_start_time = None
            self._last_speech_time = None
            self._session_start_time = time.monotonic()
            self._running = True
        logger.debug("VAD session started")

    def process_frame(self, samples, sample_rate: int | None = None) -> FrameResult:
        """Classify one frame and update speech/silence state.

        Returns the :class:`FrameResult`. Callbacks fire on speech start,
        silence start, and segment completion.
        """
        sr = sample_rate or self.sample_rate
        result = self.vad.classify_frame(samples, sr)
        now = time.monotonic()

        with self._lock:
            self._frames.append(result)

            if result.is_speech and result.confidence >= self.speech_confidence:
                self._last_speech_time = now
                if self._silence_start_time is not None:
                    self._silence_start_time = None
                if self._speech_start_time is None:
                    self._speech_start_time = now
                    self._fire("speech_started", result)
            else:
                if self._speech_start_time is not None:
                    # Entering silence after speech.
                    speech_dur = now - self._speech_start_time
                    if speech_dur >= self.speech_threshold_s:
                        self._silence_start_time = now
                        self._fire("silence_started", result)

            # Auto-stop check: silence longer than threshold after speech.
            if (
                self._silence_start_time is not None
                and now - self._silence_start_time >= self.silence_threshold_s
            ):
                self._fire("segment_complete", result)

        self.event_bus.publish(Event("vad.frame", {
            "is_speech": result.is_speech,
            "confidence": result.confidence,
            "timestamp": now,
        }))
        return result

    def is_speech_active(self) -> bool:
        with self._lock:
            return self._speech_start_time is not None and self._silence_start_time is None

    def is_silence_active(self) -> bool:
        with self._lock:
            return self._silence_start_time is not None

    def should_stop_recording(self) -> bool:
        """True if silence has persisted long enough to auto-stop."""
        with self._lock:
            return self._silence_start_time is not None and (
                time.monotonic() - self._silence_start_time >= self.silence_threshold_s
            )

    def get_segments(
        self, samples, sample_rate: int | None = None,
        min_speech_s: float = 0.25, min_silence_s: float = 0.5,
    ) -> list[Segment]:
        """Extract speech segments from a buffer of samples."""
        sr = sample_rate or self.sample_rate
        return self.vad.find_speech_segments(samples, sr, min_speech_s, min_silence_s)

    def get_recent_level(self) -> float:
        """RMS of the most recent frame's confidence (for level meter)."""
        with self._lock:
            if self._frames:
                return self._frames[-1].confidence
            return 0.0

    def stop_session(self) -> None:
        with self._lock:
            self._running = False
        logger.debug("VAD session stopped")

    # -- internals ---------------------------------------------------------

    def _fire(self, event_name: str, result: FrameResult) -> None:
        logger.info("VAD event: %s (conf=%.2f)", event_name, result.confidence)
        if event_name == "speech_started" and self._on_speech_detected:
            self._on_speech_detected(result)
        elif event_name == "silence_started" and self._on_silence_detected:
            self._on_silence_detected(result)
        elif event_name == "segment_complete" and self._on_segment_complete:
            self._on_segment_complete(result)
        self.event_bus.publish(Event(f"vad.{event_name}", {
            "is_speech": result.is_speech,
            "confidence": result.confidence,
        }))
