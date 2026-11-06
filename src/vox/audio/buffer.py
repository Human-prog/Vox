"""Audio buffer management (ring buffer for live input level display).

A fixed-capacity ring of float32 mono samples used to feed the input level
meter while recording without copying the whole recording on every callback.
"""

from __future__ import annotations

import threading

import numpy as np

from vox.core.errors import AudioCaptureError
from vox.core.logging import get_logger

logger = get_logger("audio.buffer")


class RingBuffer:
    """Thread-safe circular buffer of float32 samples."""

    def __init__(self, capacity: int) -> None:
        if capacity <= 0:
            raise AudioCaptureError("Ring buffer capacity must be positive")
        self._capacity = capacity
        self._buf = np.zeros(capacity, dtype=np.float32)
        self._write = 0
        self._count = 0
        self._lock = threading.Lock()

    def write(self, samples: np.ndarray) -> None:
        """Append samples; overwrites oldest data when full."""
        samples = np.asarray(samples, dtype=np.float32).ravel()
        n = samples.size
        with self._lock:
            if n >= self._capacity:
                # Only keep the tail that fits.
                samples = samples[-self._capacity :]
                n = self._capacity
                self._write = 0
                self._count = n
            end = self._write + n
            if end <= self._capacity:
                self._buf[self._write:end] = samples
            else:
                # Wrap around.
                first = self._capacity - self._write
                self._buf[self._write:] = samples[:first]
                self._buf[: n - first] = samples[first:]
            self._write = (self._write + n) % self._capacity
            self._count = min(self._count + n, self._capacity)

    def read(self, n: int) -> np.ndarray:
        """Read up to ``n`` oldest samples without removing them (peek)."""
        n = min(n, self._count)
        if n == 0:
            return np.zeros(0, dtype=np.float32)
        with self._lock:
            start = (self._write - self._count) % self._capacity
            if start + n <= self._capacity:
                return self._buf[start : start + n].copy()
            first = self._capacity - start
            out = np.empty(n, dtype=np.float32)
            out[:first] = self._buf[start:]
            out[first:] = self._buf[: n - first]
            return out

    def clear(self) -> None:
        with self._lock:
            self._write = 0
            self._count = 0

    @property
    def count(self) -> int:
        with self._lock:
            return self._count
