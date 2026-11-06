#!/usr/bin/env python3
"""Test faster-whisper directly on resampled audio."""
import sys
sys.path.insert(0, 'src')
import time
import numpy as np
import faster_whisper
from vox.audio.processing import AudioProcessor

# Read reference TTS
with open('benchmarks/datasets/reference_tts.wav', 'rb') as f:
    import wave
    pass
with wave.open('benchmarks/datasets/reference_tts.wav', 'rb') as w:
    rate = w.getframerate()
    raw = w.readframes(w.getnframes())
    n_ch = w.getnchannels()
audio = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
if n_ch > 1:
    audio = audio.reshape(-1, n_ch).mean(axis=1)

print('Original rate:', rate, 'length:', len(audio))
print('first 5 original:', audio[:5])

# Resample
resampled = AudioProcessor.resample(audio, rate, 16000)
print('Resampled length:', len(resampled))
print('first 5 resampled:', resampled[:5])

# Direct faster-whisper transcribe (no VAD filter, with timestamps for debugging)
model = faster_whisper.WhisperModel('tiny', device='cpu', compute_type='int8')

t0 = time.time()
segments, info = model.transcribe(
    resampled, 
    beam_size=5, 
    without_timestamps=True,
    vad_filter=False  # disable VAD to see all segments
)
dur = time.time() - t0
print(f'Direct transcribe time: {dur:.2f}s')
text = ' '.join(s.text for s in segments)
print('text:', repr(text))
print('info language:', info.language, 'p:', info.language_probability)

# Also try with original rate (faster-whisper will resample internally)
t0 = time.time()
segments2, info2 = model.transcribe(
    audio, 
    beam_size=5, 
    without_timestamps=True,
    vad_filter=False
)
dur2 = time.time() - t0
print(f'Direct transcribe (orig rate) time: {dur2:.2f}s')
text2 = ' '.join(s.text for s in segments2)
print('text2:', repr(text2))
print('info2 language:', info2.language, 'p:', info2.language_probability)