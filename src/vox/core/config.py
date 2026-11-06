"""Application configuration and directory layout.

Uses Pydantic settings with sensible defaults. Directory paths follow Windows
conventions (``%LOCALAPPDATA%\\Project Vox``) so the app is local-first and
portable. No cloud paths or telemetry endpoints are configured.
"""

from __future__ import annotations

from pathlib import Path

from pydantic import BaseModel, Field


class AppDirs:
    """Resolved application directories. Computed once at startup."""

    def __init__(self) -> None:
        base = Path.home() / "AppData" / "Local" / "Project Vox"
        self.config = base / "config"
        self.data = base / "data"
        self.logs = base / "logs"
        self.cache = base / "cache"
        self.models = base / "models"
        self.history = base / "history"


_app_dirs: AppDirs | None = None


def get_app_dirs() -> AppDirs:
    """Return the singleton application directory layout."""
    global _app_dirs
    if _app_dirs is None:
        _app_dirs = AppDirs()
    return _app_dirs


class AudioConfig(BaseModel):
    sample_rate: int = Field(16000, ge=8000, le=48000)
    channels: int = Field(1, ge=1, le=2)
    block_size: int = Field(512, ge=128, le=8192)
    device_index: int | None = Field(
        None, description="Sounddevice input device index; None = system default"
    )
    vad_aggressiveness: int = Field(2, ge=0, le=3)


class TranscriptionConfig(BaseModel):
    backend: str = Field("faster-whisper", description="ASR backend identifier")
    model: str = Field("tiny", description="Model name/size")
    compute_type: str = Field("int8", description="Quantization/compute type")
    device: str = Field("cpu", description="Inference device (cpu/cuda/auto)")
    language: str | None = Field(None, description="Force language; None = auto-detect")
    vad_filter: bool = Field(True, description="Apply voice activity filter during transcription")


class CorrectionConfig(BaseModel):
    enabled: bool = Field(True)
    remove_fillers: bool = Field(True)
    fix_repetitions: bool = Field(True)
    fix_grammar: bool = Field(True)
    detect_self_corrections: bool = Field(True)
    confidence_threshold: float = Field(0.5, ge=0.0, le=1.0)
    use_local_ai: bool = Field(False)


class PrivacyConfig(BaseModel):
    save_transcripts: bool = Field(False, description="Persist transcript history (opt-in)")
    save_audio: bool = Field(False, description="Persist raw audio recordings (opt-in)")
    app_detection: bool = Field(False, description="Detect foreground application (opt-in)")
    read_surrounding_text: bool = Field(False, description="Read focused text context (opt-in)")
    telemetry: bool = Field(False, description="No telemetry by default")


class HotkeyConfig(BaseModel):
    push_to_talk: str = Field("ctrl+shift+v", description="Global push-to-talk hotkey")
    toggle_dictation: str | None = Field(None)


class SettingsModel(BaseModel):
    audio: AudioConfig = Field(default_factory=lambda: AudioConfig())
    transcription: TranscriptionConfig = Field(default_factory=lambda: TranscriptionConfig())
    correction: CorrectionConfig = Field(default_factory=lambda: CorrectionConfig())
    privacy: PrivacyConfig = Field(default_factory=lambda: PrivacyConfig())
    hotkey: HotkeyConfig = Field(default_factory=lambda: HotkeyConfig())
    version: int = 1


def default_settings() -> SettingsModel:
    """Return a fresh settings model with all defaults."""
    return SettingsModel()
