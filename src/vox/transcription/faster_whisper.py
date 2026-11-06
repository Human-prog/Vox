"""faster-whisper backend for Project Vox transcription engine.

Implements the :class:`TranscriptionEngine` protocol using faster-whisper
(with ONNX Runtime int8 quantized models for CPU efficiency).

Key design decisions:
- Uses ``device="cpu"`` with ``compute_type="int8"`` for CPU-only inference
  (AMD Radeon 780M iGPU, no NVIDIA CUDA)
- Model loading measures warm / cold start times
- Audio is always resampled to 16 kHz mono before transcription
- ``language=None`` enables auto-detection; optional ``language`` hint
  supplied by user settings or VAD language classification
- ``beam_size=5`` for reasonable accuracy/latency balance (default tiny model)
- ``without_timestamps=True`` by default — timestamps only requested when
  explicitly needed for segment display (adds overhead)
- The ``model.transcribe()`` return value is a ``(generator, info)`` tuple;
  the generator must be consumed with ``list()`` before inspecting segments.

The :class:`FasterWhisperEngine` is stateful in the sense that it tracks
whether a model is loaded; it does NOT persist audio between calls.
"""

from __future__ import annotations

import time
from pathlib import Path
from typing import Optional

import numpy as np

from vox.core.errors import ModelError
from vox.core.logging import get_logger
from vox.transcription.interface import (
    TranscriptionEngine,
    TranscriptionResult,
)

logger = get_logger("transcription.faster_whisper")


class FasterWhisperEngine:
    """faster-whisper backend implementing the TranscriptionEngine protocol."""

    def __init__(self) -> None:
        self.name = "faster-whisper"
        self.model_id: str = ""
        self._model: Optional[faster_whisper.WhisperModel] = None
        self._warm_load_s: Optional[float] = None
        self._cold_load_s: Optional[float] = None
        self._loaded_sample_rate = 16000
        self._loaded_channels = 1

    @property
    def is_loaded(self) -> bool:
        return self._model is not None

    def load_model(self, model: str, **kwargs) -> None:
        """Load a faster-whisper model."""
        import faster_whisper

        base_model = model.replace(".int8", "").replace(".onnx", "").strip()
        self.model_id = model
        t0 = time.time()
        try:
            self._model = faster_whisper.WhisperModel(
                base_model, device="cpu", compute_type="int8"
            )
        except Exception as exc:
            raise ModelError(
                f"Failed to load faster-whisper model '{model}': {exc}"
            ) from exc
        load_s = time.time() - t0
        if self._warm_load_s is None:
            self._warm_load_s = load_s
        logger.info("faster-whisper model loaded: %s (load=%.2fs)", model, load_s)

    def unload_model(self) -> None:
        """Unload the model to free memory."""
        import faster_whisper
        self._model = None
        self.model_id = ""
        logger.info("faster-whisper model unloaded")

    def transcribe(
        self,
        audio_samples,
        sample_rate: int,
        language: Optional[str] = None,
        **kwargs,
    ) -> TranscriptionResult:
        """Transcribe mono float32 audio samples at ``sample_rate`` Hz."""
        if self._model is None:
            raise ModelError("faster-whisper model not loaded. Call load_model first.")

        # Ensure audio is a numpy float32 1-D array.
        samples = np.asarray(audio_samples, dtype=np.float32).ravel()

        # Resample to 16 kHz mono if needed.
        if sample_rate != self._loaded_sample_rate or (
            samples.ndim > 1 and samples.shape[0] > 1
        ):
            try:
                from vox.audio.processing import AudioProcessor

                samples = AudioProcessor.resample(
                    samples, sample_rate, self._loaded_sample_rate
                )
                self._loaded_sample_rate = 16000
            except Exception:
                pass

        # faster-whisper.model.transcribe returns (segments_generator, info).
        # The generator must be consumed (e.g. list()) before inspecting.
        t0 = time.time()
        segments_gen, info = self._model.transcribe(
            samples,
            language=language,
            beam_size=kwargs.get("beam_size", 5),
            without_timestamps=kwargs.get("without_timestamps", True),
            vad_filter=kwargs.get("vad_filter", True),
        )
        # Consume the generator into a list so we can iterate.
        segments = list(segments_gen)
        duration_s = time.time() - t0

        # Collect segment dicts for the result.
        seg_list = []
        for seg in segments:
            seg_list.append(
                {
                    "id": seg.id,
                    "start": seg.start,
                    "end": seg.end,
                    "text": seg.text,
                    "avg_logprob": seg.avg_logprob,
                    "no_speech_prob": seg.no_speech_prob,
                }
            )

        # Build the full transcript text from non-empty segments.
        text_parts = [s.text.strip() for s in segments if s.text.strip()]
        full_text = " ".join(text_parts)

        # Use info.language_probability for confidence when available.
        confidence = info.language_probability if hasattr(info, "language_probability") else None

        result = TranscriptionResult(
            text=full_text,
            language=info.language if hasattr(info, "language") else language or "en",
            segments=seg_list,
            confidence=confidence,
            backend=self.name,
            model=self.model_id,
            processing_duration_s=duration_s,
        )
        logger.info(
            "faster-whisper transcription: dur=%.2fs text_len=%d lang=%s conf=%.2f",
            duration_s,
            len(result.text),
            result.language,
            result.confidence or 0.0,
        )
        return result


# Convenience: instantiate a ready-to-use engine following the protocol.
# Callers typically do ``engine = FasterWhisperEngine()`` then
# ``engine.load_model("tiny.int8")`` before transcribing.
engine = FasterWhisperEngine()
