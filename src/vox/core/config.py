"""Application configuration and directory layout.

Uses Pydantic settings with sensible defaults. Directory paths follow Windows
conventions (``%LOCALAPPDATA%\\Project Vox``) so the app is local-first and
portable. No cloud paths or telemetry endpoints are configured.
"""

from __future__ import annotations

from enum import Enum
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


class TranscriptionMode(str, Enum):
    """Transcription/dictation mode — controls how aggressively correction is applied.

    VERBATIM: raw ASR output, no corrections applied.
    CLEAN: standard deterministic corrections (disfluency, grammar).
    PROFESSIONAL: full deterministic pipeline (all layers + personal dictionary).
    """

    VERBATIM = "verbatim"
    CLEAN = "clean"
    PROFESSIONAL = "professional"


class TranscriptionConfig(BaseModel):
    backend: str = Field("faster-whisper", description="ASR backend identifier")
    model: str = Field("tiny", description="Model name/size")
    compute_type: str = Field("int8", description="Quantization/compute type")
    device: str = Field("cpu", description="Inference device (cpu/cuda/auto)")
    language: str | None = Field(None, description="Force language; None = auto-detect")
    vad_filter: bool = Field(True, description="Apply voice activity filter during transcription")
    mode: TranscriptionMode = Field(
        TranscriptionMode.CLEAN,
        description="Dictation mode: verbatim / clean / professional",
    )


class CorrectionConfig(BaseModel):
    enabled: bool = Field(True)
    remove_fillers: bool = Field(True)
    fix_repetitions: bool = Field(True)
    fix_grammar: bool = Field(True)
    detect_self_corrections: bool = Field(True)
    enable_correction_review: bool = Field(
        True,
        description="Keep a local, reviewable history of corrections with undo support",
    )
    confidence_threshold: float = Field(0.5, ge=0.0, le=1.0)
    use_local_ai: bool = Field(False)


class AdvancedCorrectionConfig(BaseModel):
    """Configuration for optional local LLM-based correction enhancement.

    All AI correction is local-first via Ollama on localhost. No cloud APIs.
    Disabled by default — deterministic Phase 5 pipeline is the baseline.
    """

    enabled: bool = Field(
        False, description="Enable optional local LLM correction enhancement"
    )
    model: str = Field(
        "phi4-mini:latest",
        description="Ollama model for correction (phi4-mini:latest recommended for CPU)",
    )
    base_url: str = Field(
        "http://localhost:11434",
        description="Ollama API base URL",
    )
    timeout_s: float = Field(
        30.0,
        description="LLM request timeout in seconds",
        ge=5.0,
        le=300.0,
    )
    temperature: float = Field(
        0.1,
        description="Sampling temperature (0.0 = deterministic)",
        ge=0.0,
        le=2.0,
    )
    max_tokens: int = Field(
        512,
        description="Maximum tokens in LLM response",
        ge=64,
        le=4096,
    )
    ai_min_confidence: float = Field(
        0.7,
        description="Minimum AI confidence to consider using AI output",
        ge=0.0,
        le=1.0,
    )
    ai_override_low_confidence: bool = Field(
        True,
        description="Allow AI to override when deterministic confidence is low",
    )


class PrivacyConfig(BaseModel):
    save_transcripts: bool = Field(False, description="Persist transcript history (opt-in)")
    save_audio: bool = Field(False, description="Persist raw audio recordings (opt-in)")
    app_detection: bool = Field(False, description="Detect foreground application (opt-in)")
    read_surrounding_text: bool = Field(False, description="Read focused text context (opt-in)")
    telemetry: bool = Field(False, description="No telemetry by default")
    microphone_recording_allowed: bool = Field(False, description="Allow microphone recording (False = disabled by default for privacy)")


class HotkeyConfig(BaseModel):
    push_to_talk: str = Field("ctrl+shift+v", description="Global push-to-talk hotkey")
    toggle_dictation: str | None = Field(None)


class FormattingConfig(BaseModel):
    """Configuration for context-aware formatting (Phase 8).

    Formatting profiles apply different text transformations depending on
    which application is focused. All detection is local and opt-in.
    """

    enabled: bool = Field(
        False, description="Enable context-aware formatting (opt-in)"
    )
    app_detection: bool = Field(
        False, description="Detect foreground application for profile selection"
    )
    default_profile: str = Field(
        "plain", description="Default formatting profile when no app is detected"
    )
    auto_apply_formatting: bool = Field(
        False, description="Automatically apply detected profile without user review"
    )
    wrap_width: int = Field(
        80, description="Line wrap width for profiles that wrap text",
        ge=20, le=200,
    )


class SettingsModel(BaseModel):
    audio: AudioConfig = Field(default_factory=lambda: AudioConfig())
    transcription: TranscriptionConfig = Field(default_factory=lambda: TranscriptionConfig())
    correction: CorrectionConfig = Field(default_factory=lambda: CorrectionConfig())
    advanced: AdvancedCorrectionConfig = Field(default_factory=lambda: AdvancedCorrectionConfig())
    privacy: PrivacyConfig = Field(default_factory=lambda: PrivacyConfig())
    hotkey: HotkeyConfig = Field(default_factory=lambda: HotkeyConfig())
    formatting: FormattingConfig = Field(default_factory=lambda: FormattingConfig())
    version: int = 1


def default_settings() -> SettingsModel:
    """Return a fresh settings model with all defaults."""
    return SettingsModel()
