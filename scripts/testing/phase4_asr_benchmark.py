#!/usr/bin/env python3
"""Phase 4 — Speech Recognition Engine benchmark.

Compares faster-whisper (CPU int8) vs whisper.cpp (GGML) on identical audio
clips, measuring WER, RTF, and model load times.

Usage:
    PYTHONPATH=src python scripts/testing/phase4_asr_benchmark.py

Requirements:
- whisper.cpp installed and accessible via `whisper-cli` (or $PATH)
- faster-whisper via pip (already installed)
- Reference TTS audio at benchmarks/datasets/reference_tts.wav
"""

from __future__ import annotations

import time
import subprocess
import sys
from pathlib import Path

import numpy as np

# Allow running from project root.
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from vox.core.logging import setup_logging, get_logger
from vox.transcription.faster_whisper import FasterWhisperEngine

logger = get_logger("phase4_asr_benchmark")

REFERENCE_WAV = Path("benchmarks/datasets/reference_tts.wav")
GROUND_TRUTH = "Experience is not what happens to a man. It is what a man does with what happens to him."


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


def compute_wer(reference: str, hypothesis: str) -> float:
    """Word Error Rate: substitutions + deletions + insertions / reference words."""
    ref_words = reference.lower().split()
    hyp_words = hypothesis.lower().split()
    if not ref_words:
        return 0.0 if not hyp_words else 1.0
    # Simple Damerau-Levenshtein distance (no transpositions for brevity)
    m, n = len(ref_words), len(hyp_words)
    dp = [[0] * (n + 1) for _ in range(m + 1)]
    for i in range(m + 1):
        dp[i][0] = i
    for j in range(n + 1):
        dp[0][j] = j
    for i in range(1, m + 1):
        for j in range(1, n + 1):
            if ref_words[i - 1] == hyp_words[j - 1]:
                dp[i][j] = dp[i - 1][j - 1]
            else:
                dp[i][j] = 1 + min(dp[i - 1][j], dp[i][j - 1], dp[i - 1][j - 1])
    substitutions = dp[m][n]
    total_ref = len(ref_words)
    return substitutions / total_ref if total_ref > 0 else 0.0


def main() -> int:
    setup_logging()

    if not REFERENCE_WAV.exists():
        logger.error("Reference WAV not found: %s", REFERENCE_WAV)
        return 1

    # Read reference audio.
    audio, rate = read_wav_mono(REFERENCE_WAV)
    duration_s = len(audio) / rate
    logger.info("Reference audio: %.2f s at %d Hz, %d samples", duration_s, rate, len(audio))

    # --- Faster-whisper (CPU int8) ---
    logger.info("=== Faster-whisper (CPU int8) ===")
    engine = FasterWhisperEngine()
    t0 = time.time()
    engine.load_model("tiny.int8")
    warm_load_s = time.time() - t0

    # Cold reload (simulate): unload and reload.
    engine.unload_model()
    t0 = time.time()
    engine.load_model("tiny.int8")
    cold_load_s = time.time() - t0

    t0 = time.time()
    result = engine.transcribe(audio, rate)
    transcript_fw = result.text
    transcribe_fw_s = time.time() - t0
    rt_fw = transcribe_fw_s / duration_s  # RTF = real-time factor
    wer_fw = compute_wer(GROUND_TRUTH, transcript_fw)
    logger.info(
        "faster-whisper — WER: %.4f, RTF: %.3f, transcribe: %.2fs, load (warm/cold): %.2fs/%.2fs",
        wer_fw,
        rt_fw,
        transcribe_fw_s,
        warm_load_s,
        cold_load_s,
    )

    # --- whisper.cpp (GGML) ---
    logger.info("=== whisper.cpp (GGML) ===")
    try:
        # Try to find whisper-cli
        result_cl = subprocess.run(
            ["whisper-cli", "--help"], capture_output=True, text=True, timeout=10
        )
        have_whisper_cpp = True
    except (FileNotFoundError, subprocess.TimeoutExpired):
        have_whisper_cpp = False

    if have_whisper_cpp:
        # Write the audio as a temporary WAV for whisper.cpp
        import wave
        tmp_wav = Path("/tmp/phase4_test_input.wav")
        with wave.open(str(tmp_wav), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)  # 16-bit
            w.setframerate(16000)  # whis-per.cpp expects 16 kHz
            # Resample if needed via our AudioProcessor
            from vox.audio.processing import AudioProcessor
            audio_16 = AudioProcessor.resample(audio, rate, 16000)
            # Normalize to int16
            audio_norm = (np.clip(audio_16, -1.0, 1.0) * 32767.0).astype(np.int16)
            w.writeframes(audio_norm.tobytes())

        t0 = time.time()
        result = subprocess.run(
            ["whisper-cli", "--model", "tiny", "--language", "en",
             "--output_format", "text", str(tmp_wav)],
            capture_output=True,
            text=True,
            timeout=60,
        )
        transcribe_cpp_s = time.time() - t0
        transcript_cpp = result.stdout.strip()
        rt_cpp = transcribe_cpp_s / duration_s
        wer_cpp = compute_wer(GROUND_TRUTH, transcript_cpp)
        logger.info(
            "whisper.cpp — WER: %.4f, RTF: %.3f, transcribe: %.2fs",
            wer_cpp,
            rt_cpp,
            transcribe_cpp_s,
        )
        # Clean up
        try:
            tmp_wad.unlink()
        except Exception:
            pass
    else:
        logger.warning("whisper-cli not found; skipping whisper.cpp comparison")
        logger.info(
            "To install whisper.cpp: see https://github.com/ggerganov/whisper.cpp"
        )

    logger.info("Phase 4 ASR benchmark complete")
    return 0


if __name__ == "__main__":
    sys.exit(main())
PYEOF