#!/usr/bin/env python3
"""Debug faster-whisper backend."""
import sys
sys.path.insert(0, 'src')

from vox.transcription.faster_whisper import FasterWhisperEngine

engine = FasterWhisperEngine()
engine.load_model('tiny.int8')

import wave, numpy as np
with wave.open('benchmarks/datasets/reference_tts.wav', 'rb') as w:
    rate = w.getframerate()
    raw = w.readframes(w.getnframes())
    n_ch = w.getnchannels()
audio = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
if n_ch > 1:
    audio = audio.reshape(-1, n_ch).mean(axis=1)

print('audio length:', len(audio))
print('audio rate:', rate)
print('audio first 5:', audio[:5])
print('audio dtype:', audio.dtype)

# Try direct faster-whisper call
import faster_whisper
model = faster_whisper.WhisperModel('tiny', device='cpu', compute_type='int8')

# Test with timestamps first
segments, info = model.transcribe(audio, beam_size=5, without_timestamps=True)
print('segments:', list(segments))
print('info:', info)
text = ' '.join(s.text for s in segments)
print('text:', repr(text))

# Try with timestamps
segments2, info2 = model.transcribe(audio, beam_size=5, without_timestamps=False)
print('segments2:', list(segments2))
print('info2:', info2)
text2 = ' '.join(s.text for s in segments2)
print('text2:', repr(text2))