# Project Vox Changelog

## [1.0.0] — Release candidate

### Added
- Consumer packaging: `pyproject.toml`, `requirements.txt`, `setup.bat`, `launch.bat`, `uninstall.bat`
- Consumer quick-start documentation in `README.md`
- `LICENSE` (MIT)
- `CHANGELOG.md` (this file)
- `SECURITY.md` (vulnerability disclosure)
- `CONTRIBUTING.md` (community contribution guide)
- Personal dictionary UI section in main window (add/remove terms)
- All phase tests consolidated in `scripts/testing/`

### Changed
- Version bumped to `1.0.0` across `pyproject.toml`, `src/vox/__init__.py`
- README rewritten from Phase 0 placeholder to consumer-facing release notes
- ROADMAP.md: phases 0–17 marked Complete, Phase 18 consumer readiness added

### Security
- Microphone recording disabled by default (`microphone_recording_allowed=False`)
- Privacy gate in `AudioCapture.start_recording()` raises `AudioCaptureError` when recording is disabled
- `PrivacyManager.verify_defaults()` reports microphone recording status
- Admin Console Settings tab includes "Microphone recording" checkbox with bidirectional binding
- Audio buffers zeroed after ASR transcription; captured audio zeroed before discard
- Voice data encrypted at rest with Fernet keys managed locally
