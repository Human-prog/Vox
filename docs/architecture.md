# Architecture

Project Vox is built as a modular pipeline. Each system is independent behind a well-defined interface, so the speech-recognition backend, correction engine, and UI can each be replaced without rewriting the others.

## Observed deployment target (this machine)

- CPU: AMD Ryzen 7 8840HS (8c/16t, Zen 5, AVX2)
- RAM: 16 GB DDR5-6400
- GPU: AMD Radeon 780M integrated, shared system memory — no NVIDIA CUDA
- Python 3.12 with faster-whisper, torch, onnxruntime, numpy, pydantic, sounddevice

## Pipeline stages

1. **Audio Capture** — enumerates Windows input devices (WASAPI via sounddevice), opens the selected microphone, records PCM into an in-memory ring buffer. Original buffer retained during processing; audio is not written to disk by default.
2. **Audio Processing** — mono downmix, resample to 16 kHz, level normalization, clipping and silence detection.
3. **Voice Activity Detection (VAD)** — Silero VAD (ONNX) detects speech start/end and segments audio with context padding so words are not cut at boundaries.
4. **Speech Recognition** — backend-abstracted interface. Initial backend: faster-whisper on CPU with quantized models (tiny/base/small). whisper.cpp (GGML) evaluated as alternative. Output: raw transcript, language, segment timestamps, confidence, backend ID, model ID, processing duration.
5. **Transcript Normalization** — disfluency analysis, filler-word handling, repetition correction.
6. **Correction Engine** — self-correction detection ("actually", "I mean", "scratch that"), grammar/punctuation, contextual validation. Every transformation is identifiable; correction confidence scored.
7. **Context and Personalization** — personal dictionary, writing-style preferences, optional application-aware formatting.
8. **Final Text Validation** — safety check: names/numbers/technical terms preserved, low-confidence changes flagged or reverted.
9. **Windows Text Insertion** — text delivered to the foreground field via the selected insertion method, with focus preservation and clipboard restoration.

## Separation of concerns

- The **correction engine never calls the recognition backend** and never depends on its output format beyond a plain transcript contract.
- The **UI contains no transcription or correction logic**; it displays status and forwards user actions to service modules.
- Windows-specific code (hotkeys, overlay, insertion, app detection) lives in `src/vox/windows/` behind portable interfaces.

## Data flow (single dictation session)

```
mic audio (RAM) -> VAD segments -> raw transcript (whisper) ->
normalization -> self-correction resolution -> grammar/punctuation ->
context validation -> final text -> insertion target
```

Raw transcript and corrected transcript are stored separately; raw output is never overwritten.

## Configuration and storage

- Settings: JSON/SQLite under the user app data directory, local only.
- Personal dictionary: SQLite, user-managed, exportable/importable, never uploaded.
- Optional history: transcripts only, opt-in, deletable at any time.
- Models: stored in `models/` (gitignored), downloaded and verified on demand, never bundled in the repository.

## Process model

Single-process desktop app. Audio capture runs on a dedicated callback thread; inference runs on a worker thread so the UI never blocks. Model loading/unloading is explicit to keep idle memory low on a 16 GB machine.

## Interface boundaries (Phase 1 contracts)

- `AudioSource`: enumerate, select, start, stop, read PCM frames
- `VadEngine`: classify frames, emit speech segments
- `TranscriptionBackend`: transcribe(audio) -> TranscriptionResult (abstract; multiple implementations)
- `CorrectionEngine`: correct(transcript, context) -> CorrectionResult
- `TextInserter`: insert(text, target) -> success/failure with reason
- `PersonalizationStore`: add/edit/remove/export/import/reset dictionary entries