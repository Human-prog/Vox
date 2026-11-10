"""Audio capture: recording from a selected microphone (Phase 2).

Uses sounddevice (PortAudio/WASAPI on Windows) to open an input stream and
accumulate float32 mono samples in memory. Supports start/stop/cancel,
device failure handling, and a live level meter via a ring buffer.

Nothing is written to disk unless audio retention is explicitly enabled.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass, field

import numpy as np
import sounddevice as sd

from vox.audio.buffer import RingBuffer
from vox.audio.devices import AudioDevice, device_by_index, get_default_input_device
from vox.audio.processing import AudioProcessor
from vox.core.errors import AudioCaptureError, AudioDeviceError
from vox.core.events import Event, EventBus
from vox.core.logging import get_logger
from vox.security import secure_zero_array

logger = get_logger("audio.capture")


@dataclass
class RecordingState:
    recording: bool = False
    device: AudioDevice | None = None
    duration_s: float = 0.0
    level: float = 0.0
    error: str | None = None


class AudioCapture:
    """Records audio from a selected microphone into an in-memory buffer."""

    def __init__(self, event_bus: EventBus | None = None) -> None:
        self._event_bus = event_bus or EventBus()
        self._lock = threading.Lock()
        self._stream: sd.InputStream | None = None
        self._samples: list[np.ndarray] = []
        self._sample_rate = 16000
        self._channels = 1
        self._device_index: int | None = None
        self._level_buffer = RingBuffer(capacity=16000)  # ~1 s at 16 kHz
        self._state = RecordingState()
        self._start_time: float | None = None

    # -- device selection -------------------------------------------------

    def list_devices(self) -> list[AudioDevice]:
        from vox.audio.devices import list_input_devices
        return list_input_devices()

    def default_device(self) -> AudioDevice | None:
        return get_default_input_device()

    def select_device(self, device: AudioDevice) -> None:
        with self._lock:
            if self._state.recording:
                raise AudioCaptureError(
                    "Cannot change device while recording. Stop first."
                )
        self._device_index = device.index
        self._sample_rate = int(device.default_sample_rate)
        self._channels = 1  # mono; multichannel is downmixed in processing
        logger.info("Selected audio device [%d] %s", device.index, device.name)

    def current_device(self) -> AudioDevice | None:
        from vox.audio.devices import device_by_index
        if self._device_index is None:
            return get_default_input_device()
        return device_by_index(self._device_index)

    # -- recording lifecycle ----------------------------------------------

    def start_recording(self, sample_rate: int = 16000) -> None:
        """Begin recording from the selected device into memory.

        Raises ``AudioCaptureError`` if not recording, or if microphone
        recording is disabled in privacy settings.
        """
        from vox.settings.manager import load_settings

        settings = load_settings()
        if not settings.privacy.microphone_recording_allowed:
            raise AudioCaptureError(
                "Microphone recording is disabled by privacy settings. "
                "Enable 'microphone_recording_allowed' in settings first."
            )
        with self._lock:
            if self._state.recording:
                raise AudioCaptureError("Already recording")
            self._samples = []
            self._level_buffer.clear()
            self._sample_rate = sample_rate
            self._channels = 1
            self._state = RecordingState(
                recording=True,
                device=self.current_device(),
                duration_s=0.0,
                level=0.0,
            )
            self._start_time = __import__("time").monotonic()

        try:
            self._stream = sd.InputStream(
                device=self._device_index,
                samplerate=sample_rate,
                channels=1,
                dtype="float32",
                blocksize=512,
                callback=self._callback,
            )
            self._stream.start()
        except Exception as exc:
            with self._lock:
                self._state.recording = False
                self._state.error = str(exc)
            raise AudioCaptureError(f"Failed to start recording: {exc}") from exc

        logger.info("Recording started (device=%s, sr=%d)",
                    self._device_index, sample_rate)
        self._publish_state()

    def stop_recording(self) -> "AudioBuffer":
        """Stop recording and return the captured audio as an AudioBuffer.

        Raises ``AudioCaptureError`` if not recording.
        """
        import time

        with self._lock:
            if not self._state.recording:
                raise AudioCaptureError("Not recording")
            self._state.recording = False

        if self._stream is not None:
            try:
                self._stream.stop()
                self._stream.close()
            except Exception as exc:
                logger.warning("Error closing audio stream: %s", exc)
            self._stream = None

        duration = 0.0
        if self._start_time is not None:
            duration = time.monotonic() - self._start_time

        audio = self._assemble_buffer(duration)
        logger.info("Recording stopped: %.2f s captured", audio.duration_s)
        self._state.duration_s = audio.duration_s
        self._publish_state()
        return audio

    def cancel_recording(self) -> None:
        """Cancel recording and discard the captured audio (privacy)."""
        with self._lock:
            was_recording = self._state.recording
            self._state.recording = False
            # Securely zero all captured audio samples before discarding
            for s in self._samples:
                secure_zero_array(s)
            self._samples = []
        if self._stream is not None:
            try:
                self._stream.stop()
                self._stream.close()
            except Exception as exc:
                logger.warning("Error closing stream on cancel: %s", exc)
            self._stream = None
        self._level_buffer.clear()
        self._state = RecordingState(device=self.current_device())
        if was_recording:
            logger.info("Recording cancelled; audio discarded")
        self._publish_state()

    # -- internals ---------------------------------------------------------

    def _callback(self, indata, frames, time_info, status) -> None:
        """sounddevice stream callback (runs on the audio thread)."""
        if status:
            logger.warning("Audio stream status: %s", status)
        samples = np.asarray(indata, dtype=np.float32).ravel().copy()
        self._samples.append(samples)
        self._level_buffer.write(samples)
        # Update live level (best-effort, lock-free read of ring buffer).
        try:
            level = AudioProcessor.rms_level(self._level_buffer.read(
                min(self._level_buffer.count, 1600)))
        except Exception:
            level = 0.0
        with self._lock:
            self._state.level = level
        # Publish a lightweight level event so the UI meter can update.
        self._event_bus.publish(Event("audio.level", {"level": level}))

    def _assemble_buffer(self, duration: float) -> "AudioBuffer":
        from vox.audio.processing import AudioBuffer
        if not self._samples:
            return AudioBuffer(samples=np.zeros(0, dtype=np.float32),
                               sample_rate=self._sample_rate)
        raw = np.concatenate(self._samples).astype(np.float32)
        # Securely zero the source sample chunks after concatenation
        for s in self._samples:
            secure_zero_array(s)
        self._samples = []
        # Downmix already mono (channels=1). Resample to target 16 kHz if needed.
        if self._sample_rate != 16000:
            raw = AudioProcessor.resample(raw, self._sample_rate, 16000)
            out_sr = 16000
        else:
            out_sr = self._sample_rate
        return AudioBuffer(samples=raw, sample_rate=out_sr)

    def _publish_state(self) -> None:
        self._event_bus.publish(Event("audio.state", {
            "recording": self._state.recording,
            "duration_s": self._state.duration_s,
            "level": self._state.level,
            "device": self._state.device.name if self._state.device else None,
            "error": self._state.error,
        }))

    # -- query -------------------------------------------------------------

    def state(self) -> RecordingState:
        with self._lock:
            if self._state.recording and self._start_time is not None:
                import time
                self._state.duration_s = time.monotonic() - self._start_time
            return self._state

    def level(self) -> float:
        with self._lock:
            return self._state.level
