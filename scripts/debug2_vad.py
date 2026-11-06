#!/usr/bin/env python3
"""Debug: test with 16kHz resampled audio."""
import sys
sys.path.insert(0, 'src')
from vox.transcription.faster_whisper import FasterWhisperEngine
from vox.audio.processing import AudioProcessor
import wave, numpy as np

engine = FasterWhisperEngine()
engine.load_model('tiny.int8')

# Read reference TTS at its native rate
with wave.open('benchmarks/datasets/reference_tts.wav', 'rb') as w:
    rate = w.getframerate()
    raw = w.readframes(w.getnframes())
    n_ch = w.getnchannels()
audio = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
if n_ch > 1:
    audio = audio.reshape(-1, n_ch).mean(axis=1)

print('=== Original ===')
print('rate:', rate, 'length:', len(audio))
print('first 5:', audio[:5])

# Resample to 16 kHz
resampled = AudioProcessor.resample(audio, rate, 16000)
print('=== Resampled ===')
print('length:', len(resampled))
print('first 5:', resampled[:5])
print('dtype:', resampled.dtype)

# Transcribe resampled
result = engine.transcribe(resampled, 16000)
print('=== Result ===')
print('text:', repr(result.text))
print('language:', result.language)
print('duration_s:', result.processing_duration_s)
print('segments count:', len(result.segments))
print('confidence:', result.confidence)

# Also test without resample (pass original rate but it'll resample internally)
result2 = engine.transcribe(audio, rate)
print('=== Result with original rate ===')
print('text:', repr(result2.text))
print('duration_s:', result2.processing_duration_s)