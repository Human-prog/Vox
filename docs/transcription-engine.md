# Transcription Engine

## Backend evaluation (this machine)

Two backends were researched against the constraint "no CUDA — CPU inference only on an 8840HS with 16 GB RAM":

### faster-whisper (selected initial backend)

- Python package on CTranslate2; already installed and importable (v1.2.1)
- CPU-optimized, supports INT8 quantization, multi-threaded
- Research data indicates faster-whisper is strong where CUDA is available; on CPU it is competitive, and its Python-native packaging integrates cleanly with this stack
- Models: tiny (~80 MB), base (~150 MB), small (~500 MB); quantized int8 variants reduce RAM further

### whisper.cpp (evaluated alternative)

- Pure C/C++ GGML engine with hand-written AVX SIMD — documented as the faster CPU path where no GPU exists
- Would need to be built from source (MinGW toolchains are available on this machine) and wrapped via subprocess or ctypes
- GGML quantizations (q4_0/q5_0/q8_0) trade small accuracy for large speed/memory gains
- Kept as a second backend behind the same abstract interface; selectable at runtime

**Recommendation for Phase 4:** start with faster-whisper (already working, no build step), benchmark tiny/base/small on this CPU, then evaluate whisper.cpp against identical audio samples before finalizing.

## Abstraction

```python
class TranscriptionBackend(ABC):
    @abstractmethod
    def load(self, model_id: str) -> None: ...
    @abstractmethod
    def transcribe(self, audio: np.ndarray) -> TranscriptionResult: ...
    @abstractmethod
    def unload(self) -> None: ...
```

`TranscriptionResult` includes: transcript, language, segment timestamps, confidence where available, backend ID, model ID, processing duration. Raw recognition output is preserved separately from corrected text.

## Model management

- Selection: tiny / base / small (plus user-added)
- Metadata: name, size, quantization, backend, language support
- Download management: progress, resume, hash verification
- Local storage: `models/` directory, gitignored
- Integrity: SHA-256 verification against known model hashes
- Compatibility: model/backend version check before loading
- Loading/unloading: explicit, to control memory; only one model resident at a time
- Large models are not bundled; redistribution terms verified per model (Whisper models are MIT-licensed)

## VAD + segmentation

Silero VAD (ONNX) runs on onnxruntime (already installed). Detects speech start/end; segments include ~250 ms context padding on each side so words are not cut at boundaries. Configurable silence threshold and pause handling.

## Output contract (every transcription)

- transcript (raw)
- language detected
- segment timestamps (where available)
- confidence (where available)
- backend identifier
- model identifier
- processing duration (seconds)
- real-time factor = processing duration / audio duration

## Test audio (Phase 4)

Recordings covering: normal conversation, fast speech, slow speech, different accents, background noise, long pauses, technical vocabulary, numbers, proper names. All self-recorded or appropriately licensed.