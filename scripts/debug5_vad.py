#!/usr/bin/env python3
"""Test exact engine code path."""
import sys
sys.path.insert(0, 'src')
import time
import numpy as np
from vox.transcription.faster_whisper import FasterWhisperEngine
from vox.audio.processing import AudioProcessor
import wave

engine = FasterWhisperEngine()
engine.load_model('tiny.int8')

# Read reference TTS
with wave.open('benchmarks/datasets/reference_tts.wav', 'rb') as w:
    rate = w.getframerate()
    raw = w.readframes(w.getnframes())
    n_ch = w.getnchannels()
audio = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
if n_ch > 1:
    audio = audio.reshape(-1, n_ch).mean(axis=1)

print('=== Step by step engine simulation ===')
print('Input audio rate:', rate, 'length:', len(audio))
print('Input audio first 5:', audio[:5])

# This is what the engine does:
samples = np.asarray(audio, dtype=np.float32).ravel()
print('After ravel - ndim:', samples.ndim, 'shape:', samples.shape if hasattr(samples, 'shape') else 'N/A')

# Resample condition check
sr = rate
lr = 16000  # _loaded_sample_rate
resample_needed = sr != lr or (samples.ndim > 1 and samples.shape[0] > 1)
print('Resample needed?:', resample_needed)

if resample_needed:
    samples = AudioProcessor.resample(samples, sr, lr)
    print('After resample - first 5:', samples[:5])
    print('After resample - length:', len(samples))

print('About to call transcribe...')
t0 = time.time()
result = engine.transcribe(audio, rate)
t1 = time.time()
print('transcribe duration:', t1-t0)
print('Result text:', repr(result.text))
print('Result lang:', result.language)
print('Result conf:', result.confidence)
print('Result segments:', len(result.segments))