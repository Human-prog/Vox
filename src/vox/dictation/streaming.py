"""Streaming dictation engine (Phase 11).

Orchestrates AudioCapture + VAD + FasterWhisperEngine for real-time
transcription. Audio is captured in small chunks, classified by VAD, and
speech segments are sent to the ASR backend for incremental transcription.

Emits:
- PartialTranscript events while the user is speaking (streaming)
- FinalTranscript events when a speech segment completes

Nothing is written to disk unless audio retention is explicitly enabled.
Privacy: audio exists in memory only during processing.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from typing import Callable, Optional

import numpy as np

from vox.audio.capture import AudioCapture
from vox.audio.processing import AudioProcessor
from vox.core.errors import VoxError
from vox.core.events import Event, EventBus
from vox.core.logging import get_logger
from vox.core.config import get_app_dirs
from vox.security import secure_zero_array
from vox.transcription.faster_whisper import FasterWhisperEngine
from vox.transcription.interface import TranscriptionEngine, TranscriptionResult
from vox.vad.manager import VADManager
from vox.vad.silero import SileroVAD

logger = get_logger("dictation.streaming")

# Silero VAD model path (same location as Phase 3).
_SILERO_VAD_MODEL = get_app_dirs().models / "silero_vad.onnx"


@dataclass
class PartialTranscript:
    """A partial (interim) transcription result emitted during speech.

    ``text`` is the current best guess for the active speech segment.
    ``is_final`` is always False. Consumers should treat this as provisional
    and expect it to be replaced by a FinalTranscript when the segment ends.
    """

    text: str
    segment_start_s: float
    segment_end_s: float
    confidence: float | None = None
    is_final: bool = False


@dataclass
class FinalTranscript:
    """A finalized transcription result for a completed speech segment.

    ``text`` is the stabilized transcript for the segment. ``is_final`` is
    always True. Consumers can commit this text to the target application.
    """

    text: str
    segment_start_s: float
    segment_end_s: float
    confidence: float | None = None
    corrected_text: str | None = None  # populated by correction pipeline
    is_final: bool = True


class StreamingDictationError(VoxError):
    """Raised when streaming dictation fails."""


class StreamingDictationEngine:
    """Real-time streaming dictation pipeline.

    Combines:
    - AudioCapture: microphone input (float32 mono, 16 kHz)
    - VADManager: speech/silence segmentation on live audio frames
    - TranscriptionEngine: ASR on completed speech segments

    Callbacks:
    - on_partial(PartialTranscript): fired as audio is processed
    - on_final(FinalTranscript): fired when a speech segment completes

    Example::

        engine = StreamingDictationEngine()
        engine.load_model("tiny.int8")
        engine.start()
        # ... audio flows, callbacks fire ...
        engine.stop()
    """

    # -- configuration -----------------------------------------------------

    def __init__(
        self,
        event_bus: EventBus | None = None,
        sample_rate: int = 16000,
        chunk_ms: int = 160,  # 10 ms frames at 16 kHz -> 160 samples
        silence_threshold_s: float = 1.0,
        speech_threshold_s: float = 0.3,
        speech_confidence: float = 0.5,
        min_segment_s: float = 0.25,
        partial_interval_ms: int = 500,  # how often to emit partials during speech
        vad_model_path: Optional[str] = None,
        asr_backend: TranscriptionEngine | None = None,
    ) -> None:
        self.event_bus = event_bus or EventBus()
        self.sample_rate = sample_rate
        self.chunk_ms = chunk_ms
        self.chunk_samples = int(sample_rate * chunk_ms / 1000)
        self.silence_threshold_s = silence_threshold_s
        self.speech_threshold_s = speech_threshold_s
        self.speech_confidence = speech_confidence
        self.min_segment_s = min_segment_s
        self.partial_interval_ms = partial_interval_ms

        # --- VAD setup using Silero VAD model ---
        self._vad = SileroVAD(model_path=vad_model_path or str(_SILERO_VAD_MODEL))
        self._vad.load_model()
        self._vad_manager = VADManager(
            vad=self._vad,
            event_bus=self.event_bus,
            sample_rate=sample_rate,
            silence_threshold_s=silence_threshold_s,
            speech_threshold_s=speech_threshold_s,
            speech_confidence=speech_confidence,
        )

        # ASR backend
        self._asr: TranscriptionEngine = asr_backend or FasterWhisperEngine()

        # Callbacks
        self._on_partial: Optional[Callable[[PartialTranscript], None]] = None
        self._on_final: Optional[Callable[[FinalTranscript], None]] = None

        # State
        self._lock = threading.Lock()
        self._running = False
        self._thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()

        # Segment buffer: samples collected during current speech segment
        self._segment_samples: list[np.ndarray] = []
        self._segment_start_time: Optional[float] = None
        self._last_partial_time: Optional[float] = None
        self._current_partial_text = ""

    # -- ASR model ----------------------------------------------------------

    def load_model(self, model: str, **kwargs) -> None:
        """Load the ASR model (delegated to the transcription backend)."""
        self._asr.load_model(model, **kwargs)
        logger.info("Streaming dictation ASR model loaded: %s", model)

    def unload_model(self) -> None:
        """Unload the ASR model to free memory."""
        self._asr.unload_model()
        logger.info("Streaming dictation ASR model unloaded")

    @property
    def is_loaded(self) -> bool:
        return self._asr.is_loaded

    # -- callbacks ----------------------------------------------------------

    def set_callbacks(
        self,
        on_partial: Optional[Callable[[PartialTranscript], None]] = None,
        on_final: Optional[Callable[[FinalTranscript], None]] = None,
    ) -> None:
        self._on_partial = on_partial
        self._on_final = on_final

    # -- lifecycle ----------------------------------------------------------

    def start(self) -> None:
        """Start streaming dictation. Begins audio capture and processing."""
        if not self._asr.is_loaded:
            raise StreamingDictationError(
                "ASR model not loaded. Call load_model() first."
            )
        with self._lock:
            if self._running:
                return
            self._running = True
            self._stop_event.clear()
            self._segment_samples = []
            self._segment_start_time = None
            self._last_partial_time = None
            self._current_partial_text = ""

        # Start audio capture
        self._capture = AudioCapture(event_bus=self.event_bus)
        self._capture.start_recording(sample_rate=self.sample_rate)
        logger.info("Streaming dictation started (sr=%d, chunk_ms=%d)", self.sample_rate, self.chunk_ms)

        # Start processing thread
        self._thread = threading.Thread(target=self._process_loop, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        """Stop streaming dictation and flush any pending segment."""
        with self._lock:
            if not self._running:
                return
            self._running = False
        self._stop_event.set()

        # Stop audio capture
        if hasattr(self, "_capture"):
            try:
                self._capture.stop_recording()
            except Exception as exc:  # pragma: no cover - defensive
                logger.warning("Error stopping audio capture: %s", exc)
            self._capture = None

        # Flush pending segment
        self._flush_segment(final=True)

        # Wait for processing thread
        if self._thread is not None:
            self._thread.join(timeout=5.0)
            self._thread = None

        logger.info("Streaming dictation stopped")

    def is_running(self) -> bool:
        with self._lock:
            return self._running

    # -- processing loop ----------------------------------------------------

    def _process_loop(self) -> None:
        """Read audio chunks from capture and feed VAD + ASR.

        Runs on a dedicated daemon thread. The loop:
        1. Drains one chunk of samples from the capture buffer
        2. Classifies each chunk with VAD
        3. Accumulates speech frames into a segment
        4. Emits partials at regular intervals during speech
        5. Flushes the segment when silence ends
        """
        logger.debug("Streaming dictation processing loop started")
        silence_in_row = 0

        while not self._stop_event.is_set():
            # Drain one chunk from the capture buffer
            with self._capture._lock:
                if not self._capture._samples:
                    # No samples yet — wait briefly
                    self._stop_event.wait(0.01)
                    continue

                # Concatenate all samples and take one chunk
                all_samples = np.concatenate(self._capture._samples).astype(np.float32)
                if len(all_samples) < self.chunk_samples:
                    # Not enough data yet — wait briefly
                    self._stop_event.wait(0.01)
                    continue

                # Take one chunk and keep remainder
                sample_buffer = all_samples[: self.chunk_samples]
                self._capture._samples = (
                    [all_samples[self.chunk_samples :]] if len(all_samples) > self.chunk_samples else []
                )

            # Classify frame with VAD
            try:
                result = self._vad_manager.process_frame(sample_buffer, self.sample_rate)
            except Exception as exc:  # pragma: no cover - defensive
                logger.warning("VAD classification failed: %s", exc)
                silence_in_row = 0
                continue

            now = time.monotonic()

            if result.is_speech and result.confidence >= self.speech_confidence:
                # Speech detected — accumulate segment samples
                if self._segment_start_time is None:
                    self._segment_start_time = now
                # Also accumulate into our own buffer (resample to 16 kHz mono if needed)
                samples_16k = AudioProcessor.resample(
                    sample_buffer, self.sample_rate, 16000
                )
                self._segment_samples.append(samples_16k)

                # Emit partial transcript at intervals
                if (
                    self._last_partial_time is None
                    or (now - self._last_partial_time) * 1000 >= self.partial_interval_ms
                ):
                    self._emit_partial(now)
                    self._last_partial_time = now
                silence_in_row = 0
            else:
                # Silence or low confidence
                silence_in_row += 1
                if self._segment_samples:
                    # Speech just ended — check if segment is long enough
                    segment_dur = now - (self._segment_start_time or now)
                    if segment_dur >= self.min_segment_s:
                        self._flush_segment(final=False)
                    else:
                        # Too short — discard and reset
                        self._segment_samples = []
                        self._segment_start_time = None
                        self._current_partial_text = ""
                        silence_in_row = 0

    def _emit_partial(self, now: float) -> None:
        """Transcribe accumulated segment samples and emit a partial."""
        if not self._segment_samples:
            return
        samples = np.concatenate(self._segment_samples).astype(np.float32)
        result = None
        try:
            result = self._asr.transcribe(samples, self.sample_rate)
        except Exception as exc:  # pragma: no cover - defensive
            logger.warning("Partial transcription failed: %s", exc)
        finally:
            # Securely zero audio buffers after transcription (privacy + security)
            secure_zero_array(samples)
            for seg in self._segment_samples:
                secure_zero_array(seg)
            self._segment_samples = []

        if result is None:
            return

        partial = PartialTranscript(
            text=result.text,
            segment_start_s=self._segment_start_time or 0.0,
            segment_end_s=now,
            confidence=result.confidence,
        )
        self._current_partial_text = partial.text
        if self._on_partial:
            try:
                self._on_partial(partial)
            except Exception as exc:  # pragma: no cover - defensive
                logger.warning("Partial callback raised: %s", exc)
        self.event_bus.publish(Event("dictation.partial", {"text": partial.text}))

    def _flush_segment(self, final: bool = False) -> None:
        """Transcribe the accumulated segment and emit final/partial."""
        if not self._segment_samples:
            return
        samples = np.concatenate(self._segment_samples).astype(np.float32)
        segment_start = self._segment_start_time or 0.0
        segment_end = time.monotonic()

        result = None
        try:
            result = self._asr.transcribe(samples, self.sample_rate)
        except Exception as exc:  # pragma: no cover - defensive
            logger.warning("Final transcription failed: %s", exc)
        finally:
            # Securely zero audio buffers after transcription (privacy + security)
            secure_zero_array(samples)
            for seg in self._segment_samples:
                secure_zero_array(seg)
            self._segment_samples = []
            self._segment_start_time = None
            self._current_partial_text = ""

        if result is None:
            return

        transcript = FinalTranscript(
            text=result.text,
            segment_start_s=segment_start,
            segment_end_s=segment_end,
            confidence=result.confidence,
        )

        if self._on_final:
            try:
                self._on_final(transcript)
            except Exception as exc:  # pragma: no cover - defensive
                logger.warning("Final callback raised: %s", exc)
        self.event_bus.publish(
            Event("dictation.final", {"text": transcript.text, "final": final})
        )
        logger.info(
            "Segment transcribed: %.2f-%.2f s text='%s'",
            segment_start,
            segment_end,
            transcript.text,
        )
