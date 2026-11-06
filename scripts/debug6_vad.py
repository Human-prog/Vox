#!/usr/bin/env python3
"""Test language parameter effect."""
import sys
sys.path.insert(0, 'src')
import time
import numpy as np
import faster_whisper
from vox.audio.processing import AudioProcessor
import wave

with wave.open('benchmarks/datasets/reference_tts.wav', 'rb') as w:
    rate = w.getframerate()
    raw = w.readframes(w.getnframes())
    n_ch = w.getnchannels()
audio = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
if n_ch > 1:
    audio = audio.reshape(-1, n_ch).mean(axis=1)

resampled = AudioProcessor.resample(audio, rate, 16000)
model = faster_whisper.WhisperModel('tiny', device='cpu', compute_type='int8')

# Test 1: language=None (auto-detect)
t0 = time.time()
segments, info = model.transcribe(
    resampled, beam_size=5, without_timestamps=True, vad_filter=True, language=None
)
text1 = ' '.join(s.text for s in segments)
print('lang=None:', repr(text1), 'dur:', time.time()-t0)

# Test 2: language='en'
t0 = time.time()
segments, info = model.transcribe(
    resampled, beam_size=5, without_timestamps=True, vad_filter=True, language='en'
)
text2 = ' '.join(s.text for s in segments)
print('lang=en:', repr(text2), 'dur:', time.time()-t0)

# Test 3: No language param at all (faster-whisper default)
t0 = time.time()
segments, info = model.transcribe(
    resampled, beam_size=5, without_timestamps=True, vad_filter=True
)
text3 = ' '.join(s.text for s in segments)
print('no lang param:', repr(text3), 'dur:', time.time()-t0)