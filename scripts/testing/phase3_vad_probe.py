"""Phase 3 — Voice Activity Detection.

Verifies Silero VAD ONNX inference on CPU and speech/silence segmentation
on the Phase 0 reference TTS audio.

Usage:
    PYTHONPATH=src python scripts/testing/phase3_vad_probe.py
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

import numpy as np

# Allow running from project root.
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from vox.core.logging import setup_logging, get_logger
from vox.vad.manager import VADManager
from vox.vad.silero import SileroVAD

logger = get_logger("phase3_vad")

REFERENCE_WAV = Path(
    "C:/Users/Arega/Desktop/Projects/01 - High Priority Projects/Project Vox/"
    "benchmarks/datasets/reference_tts.wav"
)
MODEL_PATH = Path(
    "C:/Users/Arega/Desktop/Projects/01 - High Priority Projects/Project Vox/"
    "models/silero_vad.onnx"
)


def read_wav_mono(path: Path) -> tuple[np.ndarray, int]:
    import wave

    with wave.open(str(path), "rb") as w:
        n_ch = w.getnchannels()
        rate = w.getframerate()
        raw = w.readframes(w.getnframes())
    audio = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    if n_ch > 1:
        audio = audio.reshape(-1, n_ch).mean(axis=1)
    return audio, rate


def main() -> int:
    setup_logging()

    if not REFERENCE_WAV.exists():
        logger.error("Reference WAV not found: %s", REFERENCE_WAV)
        return 1

    # 1. Load audio.
    audio, rate = read_wav_mono(REFERENCE_WAV)
    logger.info("Loaded %s: %.2f s at %d Hz, %d samples",
                REFERENCE_WAV.name, len(audio) / rate, rate, len(audio))

    # 2. Create and load Silero VAD.
    vad = SileroVAD(model_path=MODEL_PATH)
    t0 = time.perf_counter()
    try:
        vad.load_model()
    except Exception as exc:
        logger.error("Could not load Silero VAD model: %s", exc)
        logger.error(
            "Download silero_vad.onnx manually to %s, then re-run.",
            MODEL_PATH,
        )
        return 1
    load_s = time.perf_counter() - t0
    logger.info("Silero VAD loaded in %.2f s", load_s)

    # 3. Classify full stream.
    manager = VADManager(vad, sample_rate=rate)
    t0 = time.perf_counter()
    frames = manager.vad.classify_stream(audio, rate)
    classify_s = time.perf_counter() - t0
    logger.info("Classified %d frames in %.2f s", len(frames), classify_s)

    speech_frames = [f for f in frames if f.is_speech]
    logger.info("Speech frames: %d / %d (%.1f%%)",
                len(speech_frames), len(frames),
                100.0 * len(speech_frames) / len(frames) if frames else 0)

    # 4. Extract segments.
    segments = manager.get_segments(audio, rate)
    logger.info("Speech segments: %d", len(segments))
    for i, seg in enumerate(segments, 1):
        logger.info(
            "  Segment %d: %.2f - %.2f s (%.2f s, conf=%.2f)",
            i, seg.start_seconds, seg.end_seconds,
            seg.end_seconds - seg.start_seconds, seg.avg_confidence,
        )

    # 5. Streaming simulation.
    manager.start_session()
    frame_size = 320  # 20 ms at 16 kHz
    streamed_speech = 0
    for offset in range(0, len(audio) - frame_size + 1, frame_size):
        frame = audio[offset:offset + frame_size]
        result = manager.process_frame(frame, rate)
        if result.is_speech:
            streamed_speech += 1
    manager.stop_session()
    logger.info("Streaming: %d speech frames in simulated live processing",
                streamed_speech)

    logger.info("Phase 3 VAD probe complete")
    return 0


if __name__ == "__main__":
    sys.exit(main())
