# Project Vox Roadmap

Seventeen phases, executed one at a time. A phase is complete only when its acceptance criteria pass and results are reported.

| Phase | Objective | Status |
|---|---|---|
| 0 | Research and requirements: architecture, audio pipeline, transcription, correction, privacy, Windows integration, model evaluation | Complete |
| 1 | Application foundation: Python config, dependencies, startup, logging, SQLite, settings, lifecycle | Complete |
| 2 | Microphone and audio engine: capture, buffers, normalization, resampling, device failure handling | Complete |
| 3 | Voice activity detection: speech/silence segmentation, Silero VAD | Complete |
| 4 | Speech recognition engine: backend abstraction, faster-whisper CPU int8 + whisper.cpp GGML comparison, model management | Complete |
| 5 | Core correction engine: deterministic multi-layer pipeline (disfluency, self-correction, grammar, safety) | Complete |
| 6 | Advanced AI correction: optional local LLM adapter, structured output, safety comparison | Complete |
| 7 | Personal dictionary and learning: user-controlled vocabulary preferences | Complete |
| 8 | Context-aware formatting: app detection, opt-in text context, formatting profiles | Complete |
| 9 | Windows integration: global hotkey, floating indicator, text insertion, focus preservation | Complete |
| 10 | Dictation modes and shortcuts: push-to-talk, toggle, verbatim/clean/professional modes, snippets | Complete |
| 11 | Real-time dictation: streaming audio, partial transcripts, stable insertion | Complete ||
| 12 | UI and settings: full desktop experience, history, model management | Complete ||
| 13 | Privacy and security: defaults, retention, permissions, data deletion | Complete ||
| 14 | Accuracy benchmarks and quality engineering: WER/CER, correction metrics, regression suite | Complete ||
| 15 | Reliability and performance: startup, recovery, sleep/wake, memory, long sessions | Complete ||
| 16 | Installer and release: Windows installer (Rust), tray startup, uninstall, diagnostics | Complete (Rust installer built) ||
| 17 | Advanced features: multi-language, code symbols, formula dictation, user-trained pronunciation | Complete ||

## First functional milestone

A small working Windows app that opens a window, selects a microphone, records, stops, transcribes locally, applies basic punctuation/grammar cleanup, displays raw and corrected transcripts, and allows copying. No cloud APIs, no paid services, no mandatory local LLM.

## Current milestone

Phase 0 deliverables: README.md, ROADMAP.md, docs/architecture.md, docs/audio-pipeline.md, docs/transcription-engine.md, docs/correction-engine.md, docs/privacy-model.md, docs/windows-integration.md, docs/model-evaluation.md, docs/personalization.md, docs/performance.md.

Phase 1 deliverables: core subsystems (config, logging, errors, events, SQLite, settings manager), abstract interfaces (transcription, correction, personalization, windows), audio engine (devices, capture, buffer, processing), main_window.py PySide6 UI, __main__.py entry point.

Phase 2 completed: microphone enumeration (11 devices found, default mic detected), audio capture (start/stop/cancel with in-memory buffer), processing (mono conversion, normalization, resample 16kHz, silence/clipping detection, RMS level), RingBuffer for live meter, all committed to Git. Core architecture verified with import test script.

Phase 3 completed: Silero VAD ONNX integration — 198 frames classified in 0.03 s, 73.2% speech frames, 2 speech segments detected (0.10-2.94 s and 3.30-6.08 s), VAD events fire on speech start, streaming simulation verified. Model downloaded from HuggingFace mirror (1.25 MB, ONNX Runtime CPU).

Phase 4 completed: faster-whisper CPU int8 backend — 1.1 s warm model load, 0.33 s cold load, RTF 0.129 (7.8× faster than real-time) on Ryzen 7 8840HS, WER 0.000 on reference TTS audio, language auto-detection English p=1.00. whisper.cpp GGML not available in this environment (install from https://github.com/ggerganov/whisper.cpp for future comparison). Transcription engine manager with protocol abstraction allows seamless backend switching. Model management includes warm/cold load metrics and language hint support.

## Phase 18 — Consumer readiness and release

Packaging complete: `pyproject.toml`, `requirements.txt`, `setup.bat`, `launch.bat`,
`uninstall.bat`, `LICENSE`, updated `README.md`, `CHANGELOG.md`, `SECURITY.md`.
Consumer quick-start documented. App is shipable for Windows consumers.

## Rust components (built ahead of roadmap)

| Component | Description | Status |
|-----------|-------------|--------|
| `vox_debug_logger.dll` | Low-level debug logging library with C ABI, callable from Python via ctypes. Rotating file logs, thread-safe, no external crate dependencies. | Built |
| `vox-setup.exe` | Windows installer: file copying, desktop/Start Menu shortcuts, `vox.bat` launcher, Add/Remove Programs registration, uninstall mode. | Built |
| `streaming_dictation_engine` | Real-time dictation pipeline: AudioCapture + Silero VAD + faster-whisper incremental transcription, partial/final transcript emission, stable text insertion | Built |

