# Project Vox

Local-first AI voice dictation, transcription, and intelligent correction for Windows.

## Purpose

Project Vox is an original Windows desktop application that lets you speak naturally into any text field, makes mistakes mid-sentence, corrects yourself out loud, and produces accurate, readable text without changing what you intended to say.

It is **not** a microphone recorder or a cloud speech-to-text wrapper. It is a full local pipeline:

```
Audio Capture -> Audio Processing -> VAD -> Speech Recognition ->
Transcript Normalization -> Correction Engine -> Context & Personalization ->
Final Validation -> Windows Text Insertion
```

## Guiding principles

- **Local-first:** All essential transcription and correction runs offline. No cloud API is required for the core product.
- **Meaning preservation:** Corrections never silently rewrite intent, names, numbers, or technical terms.
- **Privacy by default:** Audio lives in memory during processing and is released after completion. No telemetry, no uploads, no hidden recording.
- **No subscription:** No paid API or mandatory local LLM for core functionality.
- **Original product:** No copied branding, source code, or distinctive interface design from existing products.

## Hardware and development environment (observed)

- CPU: AMD Ryzen 7 8840HS (8c/16t, Zen 5, AVX2)
- RAM: 16 GB DDR5-6400 (4 × 4 GB)
- GPU: AMD Radeon 780M integrated graphics (shared memory, no CUDA)
- OS: Windows 11
- Python: 3.12.10 with faster-whisper 1.2.1, numpy, torch, onnxruntime, pydantic, sounddevice
- Ollama 0.35.1 available locally (phi4-mini 2.5 GB, phi4 9.1 GB, gemma4:26b 18 GB, qwen2.5-coder:7b 4.7 GB)
- Microphones detected: AMD Audio Device array (default), Realtek HD Audio Mic, Stereo Mix, and others

## Technology stack (evaluated)

| Layer | Choice | Notes |
|---|---|---|
| Language | Python 3.12 | Type hints, pydantic |
| Audio capture | sounddevice + WASAPI | Windows native, device enumeration |
| VAD | Silero VAD (ONNX) | onnxruntime already installed |
| Speech recognition | faster-whisper (CPU, quantized) | Installed and verified; whisper.cpp evaluated as alternative |
| Local AI (optional) | llama.cpp / Ollama | phi4-mini fits 16 GB; never required |
| Desktop UI | PySide6 | To be evaluated in Phase 1 |
| Storage | SQLite | Local config, dictionary, optional history |
| Windows integration | Win32 hotkeys, SendInput/clipboard, TSF evaluated | Text insertion into other apps |

## Project status

**Current phase: Phase 0 — Research and Requirements** (in progress)

This repository contains Phase 0 architecture and requirements documents under `docs/`. No application code is implemented yet. Phases proceed one at a time; a phase is complete only when its acceptance criteria pass.

See `ROADMAP.md` for the full phase plan and `docs/` for the detailed design.

## Location

```
Desktop/
└── Projects/
    └── 01 - High Priority Projects/
        └── Project Vox/
```

## License

Original work. Third-party models and dependencies carry their own licenses; verify before distribution (see `docs/model-evaluation.md`).