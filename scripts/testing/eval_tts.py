"""Phase 0 evaluation: transcribe reference_tts.wav with faster-whisper tiny/int8,
compute WER vs the known reference text, measure RTF."""
import time
import unicodedata
import wave

import numpy as np
from faster_whisper import WhisperModel

WAV = "C:/Users/Arega/Desktop/Projects/01 - High Priority Projects/Project Vox/benchmarks/datasets/reference_tts.wav"
REFERENCE = "Experience is not what happens to a man. It is what a man does with what happens to him."


def normalize(text: str) -> str:
    text = text.lower()
    text = "".join(ch for ch in unicodedata.normalize("NFD", text) if unicodedata.category(ch) != "Mn")
    return "".join(ch if ch.isalnum() or ch.isspace() else " " for ch in text)


def wer(reference: str, hypothesis: str) -> float:
    r = normalize(reference).split()
    h = normalize(hypothesis).split()
    # Levenshtein distance
    d = [[0] * (len(h) + 1) for _ in range(len(r) + 1)]
    for i in range(len(r) + 1):
        d[i][0] = i
    for j in range(len(h) + 1):
        d[0][j] = j
    for i in range(1, len(r) + 1):
        for j in range(1, len(h) + 1):
            cost = 0 if r[i - 1] == h[j - 1] else 1
            d[i][j] = min(d[i - 1][j] + 1, d[i][j - 1] + 1, d[i - 1][j - 1] + cost)
    return d[len(r)][len(h)] / max(len(r), 1)


def main() -> None:
    t0 = time.perf_counter()
    model = WhisperModel("tiny", device="cpu", compute_type="int8")
    load_s = time.perf_counter() - t0

    with wave.open(WAV, "rb") as w:
        n_channels = w.getnchannels()
        rate = w.getframerate()
        raw = w.readframes(w.getnframes())

    audio = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    if n_channels > 1:
        audio = audio.reshape(-1, n_channels).mean(axis=1)
    duration = len(audio) / rate

    t0 = time.perf_counter()
    segments, info = model.transcribe(audio, language="en", vad_filter=True)
    text = " ".join(seg.text for seg in segments)
    infer_s = time.perf_counter() - t0

    print(f"Reference: {REFERENCE!r}")
    print(f"Hypothesis: {text!r}")
    print(f"WER: {wer(REFERENCE, text):.3f}")
    print(f"Audio duration: {duration:.2f}s  Inference: {infer_s:.2f}s  RTF: {infer_s / duration:.3f}")
    print(f"Model load: {load_s:.2f}s  Language: {info.language} ({info.language_probability:.2f})")


if __name__ == "__main__":
    main()
