"""Custom exceptions for Project Vox.

Every application-specific error should subclass ``VoxError`` so callers can
catch Project Vox failures distinctly from third-party or stdlib errors.
"""


class VoxError(Exception):
    """Base exception for all Project Vox errors."""


class ConfigurationError(VoxError):
    """Raised when configuration is missing, invalid, or unreadable."""


class SettingsError(VoxError):
    """Raised when reading or writing user settings fails."""


class AudioDeviceError(VoxError):
    """Raised when no suitable audio input device is available or a device
    cannot be opened."""


class AudioCaptureError(VoxError):
    """Raised when recording, streaming, or buffer operations fail."""


class TranscriptionError(VoxError):
    """Raised when the speech recognition backend fails."""


class ModelError(VoxError):
    """Raised when a recognition or language model is missing, corrupt, or
    incompatible."""


class CorrectionError(VoxError):
    """Raised when the correction pipeline fails."""


class WindowsIntegrationError(VoxError):
    """Raised when Windows text insertion, hotkey registration, or overlay
    operations fail."""


class StorageError(VoxError):
    """Raised when SQLite or personalization storage operations fail."""
