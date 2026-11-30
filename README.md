# Project Vox

Local-first AI voice dictation, transcription, and intelligent correction for Windows.

## Version

**1.0.0** — Release candidate. All planned phases (0-17) complete.

## Purpose

Project Vox is an original Windows desktop application that lets you speak naturally into any text field and produces accurate, readable text without changing what you intended to say.

It is **not** a microphone recorder or a cloud speech-to-text wrapper. It is a full local pipeline:

```
Audio Capture -> Audio Processing -> VAD -> Speech Recognition ->
Transcript Normalization -> Correction Engine -> Context & Personalization ->
Final Validation -> Windows Text Insertion
```

## Guiding principles

- **Local-first:** All essential transcription and correction runs offline. No cloud API is required for the core product.
- **Meaning preservation:** Corrections never silently rewrite intent, names, numbers, or technical terms.
- **Privacy by default:** Audio lives in memory during processing and is released after completion. No telemetry, no uploads, no hidden recording. Microphone recording is disabled by default — explicit opt-in required.
- **No subscription:** No paid API or mandatory local LLM for core functionality. Optional local AI via Ollama runs entirely on your machine.
- **Original product:** No copied branding, source code, or distinctive interface design from existing products.

## Hardware and development environment (observed)

- CPU: AMD Ryzen 7 8840HS (8c/16t, Zen 5, AVX2)
- RAM: 16 GB DDR5-6400 (4 × 4 GB)
- GPU: AMD Radeon 780M integrated graphics (shared memory, no CUDA)
- OS: Windows 11
- Python: 3.12.10 with faster-whisper 1.2.1, numpy, torch, onnxruntime, pydantic, sounddevice
- Ollama 0.35.1 available locally (phi4-mini 2.5 GB, phi4, gemma4:26b, qwen2.5-coder:7b)
- Microphones detected: AMD Audio Device array (default), Realtek HD Audio Mic, Stereo Mix, and others

## Technology stack

| Layer | Choice | Notes |
|---|---|---|
| Language | Python 3.12 | Type hints, pydantic |
| Audio capture | sounddevice + WASAPI | Windows native, device enumeration |
| VAD | Silero VAD (ONNX) | onnxruntime already installed |
| Speech recognition | faster-whisper (CPU, quantized) | Installed and verified |
| Local AI (optional) | Ollama (localhost) | phi4-mini fits 16 GB; never required |
| Desktop UI | PySide6 6.12 | Main window + Admin Console |
| Storage | SQLite (unencrypted) + encrypted JSONL vault | SQLite stores settings, dictionary terms, and correction history in plaintext. Voice data the user opts to save is stored in an encrypted JSONL vault (`voice_vault.jsonl`) protected by a Fernet key (`voice.key`). The key file is marked hidden on Windows but is not OS-level protected against malware running as the same user. |
| Windows integration | Win32 hotkeys, SendInput/clipboard | Text insertion into other apps |
| Encryption | cryptography (Fernet) | Voice data encrypted at rest |
| Packaging | setuptools / pip | `pip install -e .` or setup.bat |

## Quick start (consumer)

1. **Install:** Double-click `setup.bat` — creates a virtual environment,
   installs dependencies, and places a "Project Vox" shortcut on your desktop.
2. **Launch:** Double-click the desktop shortcut or run `launch.bat`.
3. **First run:** The setup wizard guides you through microphone selection,
   privacy settings, and downloading the ASR model (~150 MB).
4. **Use:** Press your configured hotkey (default `Ctrl+Shift+V`) to start
   dictation into any text field. Speak naturally; corrections preserve meaning.

## Manual installation (developers)

```bash
# From the Project Vox directory:
pip install -r requirements.txt
PYTHONPATH=src python -m vox.dictation.ui.dictation_window

# Or install the package:
pip install -e .
vox
```

## Admin panel

Launch the admin console with:

```
python -m vox.admin.console
```

or `npm run admin` (if Node is installed). It lets you manage microphone settings, privacy, dictionary, and data.

A small Express dashboard (`npm start`) exists only as an internal design preview for the admin UI. It is **not** the real Vox desktop app and is not part of the submission path. The actual product is the PySide6 desktop app launched via `launch.bat` or `python -m vox.app`.

- Microphone recording is **disabled by default**. Enable via Admin Console >
  Settings > "Microphone recording".
- Audio buffers are zeroed in memory immediately after processing.
- Voice data stored at rest is encrypted with Fernet (AES-128-CBC) keys
  managed locally under `%LOCALAPPDATA%\Project Vox\config\voice.key`.
  This encryption protects the opt-in voice vault (`voice_vault.jsonl`).
  SQLite database (`project_vox.db`) stores settings, dictionary terms, and
  correction history in plaintext — it is not encrypted and is readable by
  any process running as the same user.
- No telemetry, no uploads, no cloud calls for core features.

## Enable Microphone Recording

Run `python scripts\enable_microphone.py` to programmatically enable microphone recording. This sets the privacy setting `microphone_recording_allowed` to `True` persistently, so you can start dictation immediately without opening the Admin Console first.

If you prefer the graphical approach, open the Admin Console:

```
python -m vox.admin.console
```

Navigate to **Settings** → check **"Microphone recording"** → Save.

- Microphone recording is **disabled by default**. Enable via Admin Console >
  Settings > "Microphone recording".

**All phases 0-17 complete.** Features include:

- Phase 5-10: Deterministic correction pipeline, personal dictionary,
  local AI (Ollama), context-aware formatting, Windows integration,
  push-to-talk, streaming dictation, snippets
- Phase 12-17: PySide6 main window + Admin Console (8 tabs), debug logger,
  voice data security, microphone protection settings, models + audio diagnostics

See `ROADMAP.md` for the full phase plan.

## Location

```
Desktop/
└── Projects/
    └── 01 - High Priority Projects/
        └── Project Vox/
```

## License

MIT License. Third-party models and dependencies carry their own licenses;
verify before distribution.
