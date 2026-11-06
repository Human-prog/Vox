#!/usr/bin/env python3
"""Test with vad_filter settings."""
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

# Test with vad_filter=True (engine default)
t0 = time.time()
segments, info = model.transcribe(
    resampled, 
    beam_size=5, 
    without_timestamps=True,
    vad_filter=True
)
dur = time.time() - t0
text = ' '.join(s.text for s in segments)
print('vad_filter=True:', repr(text), 'dur:', dur)

# Test with vad_filter=False
t0 = time.time()
segments2, info2 = model.transcribe(
    resampled, 
    beam_size=5, 
    without_timestamps=True,
    vad_filter=False
)
dur2 = time.time() - t2 if False else 0
text2 = ' '.join(s.text for s in segments2)
print('vad_filter=False:', repr(text2))

# Test with engine-style: vad_filter=True but without_timestamps=True and language='en'
t0 = time.time()
segments3, info3 = model.transcribe(
    resampled, 
    beam_size=5, 
    without_timestamps=True,
    vad_filter=True,
    language='en'  # force English
)
dur3 = time.time() - t0
text3 = ' '.join(s.text for s in segments3)
print('vad_filter=True lang=en:', repr(text3), 'dur:', dur3)