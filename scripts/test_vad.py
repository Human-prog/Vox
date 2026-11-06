#!/usr/bin/env python3
"""Test script for faster-whisper backend."""
import sys
sys.path.insert(0, 'src')

from vox.transcription.faster_whisper import FasterWhisperEngine

engine = FasterWhisperEngine()
print('is_loaded:', engine.is_loaded)
print('name:', engine.name)

engine.load_model('tiny.int8')
print('after load - is_loaded:', engine.is_loaded)
print('model_id:', engine.model_id)

# Test transcription on reference TTS
import wave, numpy as np
with wave.open('benchmarks/datasets/reference_tts.wav', 'rb') as w:
    rate = w.getframerate()
    raw = w.readframes(w.getnframes())
    n_ch = w.getnchannels()
audio = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
if n_ch > 1:
    audio = audio.reshape(-1, n_ch).mean(axis=1)

result = engine.transcribe(audio, rate)
print('text:', repr(result.text))
print('language:', result.language)
print('backend:', result.backend)
print('model:', result.model)
print('duration_s:', result.processing_duration_s)
print('segments count:', len(result.segments))
print('confidence:', result.confidence)

# Test with language hint
result2 = engine.transcribe(audio, rate, language='en')
print('with lang hint - text:', repr(result2.text))
print('with lang hint - confidence:', result2.confidence)