"""Phase 0 smoke probe: record 5s and transcribe with faster-whisper tiny (int8, CPU).

Measures model load time, transcription time, RTF on this machine.
Requires internet on first run to download the tiny model (~80 MB).
"""
import sys
import time

import numpy as np
import sounddevice as sd
from faster_whisper import WhisperModel

FS = 16000
DURATION = 5


def main() -> None:
    print(f"Recording {DURATION} seconds from default microphone ...", flush=True)
    audio = sd.rec(int(DURATION * FS), samplerate=FS, channels=1, dtype="float32")
    sd.wait()
    print("Recording complete.", flush=True)

    t0 = time.perf_counter()
    model = WhisperModel("tiny", device="cpu", compute_type="int8")
    load_s = time.perf_counter() - t0
    print(f"Model load time: {load_s:.2f}s", flush=True)

    t0 = time.perf_counter()
    segments, info = model.transcribe(audio.flatten(), language="en", vad_filter=True)
    text = " ".join(seg.text for seg in segments)
    infer_s = time.perf_counter() - t0

    print(f"Detected language: {info.language} (probability {info.language_probability:.2f})", flush=True)
    print(f"Inference time: {infer_s:.2f}s  RTF: {infer_s / DURATION:.3f}", flush=True)
    print(f"Transcript: {text!r}", flush=True)


if __name__ == "__main__":
    main()
