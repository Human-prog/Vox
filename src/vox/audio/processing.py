"""In-memory audio buffer and format processing (Phase 2).

Provides:
- ``AudioBuffer``: a thread-safe ring of float32 mono samples.
- ``AudioProcessor``: normalization, resampling, mono conversion, clipping
  and silence detection.

The original audio buffer is kept available during processing; nothing is
written to disk unless the user explicitly enables audio retention.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass, field

import numpy as np

from vox.core.errors import AudioCaptureError
from vox.core.logging import get_logger

logger = get_logger("audio.processing")


@dataclass
class AudioBuffer:
    """Holds mono float32 samples in [-1.0, 1.0] with associated sample rate.

    Not thread-safe by itself; the caller (AudioCapture) guards access with a
    lock. Kept in memory only — never persisted unless audio retention is on.
    """
    samples: np.ndarray  # shape (n,), dtype float32
    sample_rate: int

    @property
    def duration_s(self) -> float:
        return len(self.samples) / self.sample_rate if self.sample_rate else 0.0

    @property
    def is_empty(self) -> bool:
        return self.samples is None or len(self.samples) == 0

    def copy(self) -> "AudioBuffer":
        return AudioBuffer(samples=self.samples.copy(), sample_rate=self.sample_rate)


class AudioProcessor:
    """Deterministic audio processing: normalize, resample, mono, detect."""

    @staticmethod
    def to_mono(samples: np.ndarray, channels: int) -> np.ndarray:
        """Convert interleaved multi-channel audio to mono by averaging."""
        if channels <= 1:
            return samples.astype(np.float32)
        if samples.size % channels != 0:
            raise AudioCaptureError(
                f"Sample count {samples.size} not divisible by {channels} channels"
            )
        mono = samples.reshape(-1, channels).mean(axis=1).astype(np.float32)
        return mono

    @staticmethod
    def normalize(samples: np.ndarray, target_peak: float = 0.9) -> np.ndarray:
        """Peak-normalize to ``target_peak`` without changing the sample rate.

        Silent audio is returned unchanged.
        """
        if samples.size == 0:
            return samples
        peak = float(np.max(np.abs(samples)))
        if peak <= 1e-6:
            return samples
        gain = target_peak / peak
        # Avoid clipping beyond [-1, 1]
        gain = min(gain, 1.0 / max(peak, 1e-6))
        return np.clip(samples * gain, -1.0, 1.0).astype(np.float32)

    @staticmethod
    def resample(samples: np.ndarray, orig_sr: int, target_sr: int) -> np.ndarray:
        """Linear-resample from ``orig_sr`` to ``target_sr``.

        For voice dictation, linear interpolation is sufficient and avoids
        pulling in a heavy resampler dependency. whisper/faster-whisper expect
        16 kHz mono.
        """
        if orig_sr == target_sr or samples.size == 0:
            return samples.astype(np.float32, copy=False)
        duration = samples.size / orig_sr
        new_len = int(round(duration * target_sr))
        old_x = np.linspace(0.0, duration, num=samples.size, endpoint=False)
        new_x = np.linspace(0.0, duration, num=new_len, endpoint=False)
        resampled = np.interp(new_x, old_x, samples).astype(np.float32)
        return resampled

    @staticmethod
    def detect_clipping(samples: np.ndarray, threshold: float = 0.98) -> bool:
        """Return True if any sample magnitude exceeds ``threshold`` (possible
        ADC clipping)."""
        if samples.size == 0:
            return False
        return bool(np.any(np.abs(samples) >= threshold))

    @staticmethod
    def detect_silence(
        samples: np.ndarray,
        sample_rate: int,
        top_db: float = 40.0,
        frame_ms: int = 20,
    ) -> list[tuple[float, float]]:
        """Return [(start_s, end_s), ...] non-silent intervals.

        Energy-based: frames below ``top_db`` relative to peak are treated as
        silence. Used by the VAD layer as a fallback/secondary check.
        """
        if samples.size == 0:
            return []
        peak = float(np.max(np.abs(samples))) + 1e-9
        threshold = peak * (10.0 ** (-top_db / 20.0))
        frame_len = max(1, int(sample_rate * frame_ms / 1000))
        intervals: list[tuple[float, float]] = []
        in_sound = False
        start = 0.0
        for i in range(0, len(samples), frame_len):
            frame = samples[i : i + frame_len]
            rms = float(np.sqrt(np.mean(frame ** 2))) if frame.size else 0.0
            t = i / sample_rate
            if rms > threshold and not in_sound:
                in_sound = True
                start = t
            elif rms <= threshold and in_sound:
                in_sound = False
                intervals.append((start, t))
        if in_sound:
            intervals.append((start, len(samples) / sample_rate))
        return intervals

    @staticmethod
    def rms_level(samples: np.ndarray) -> float:
        """Return RMS amplitude (0.0 to 1.0) for level-meter display."""
        if samples.size == 0:
            return 0.0
        return float(np.sqrt(np.mean(samples ** 2)))
