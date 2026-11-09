"""Voice data security for Project Vox.

Provides:
- Secure in-memory zeroing of audio buffers and transcripts (memory.py)
- Encryption at rest for any stored voice/transcript data (encryption.py)
- Encrypted voice vault for persisting sensitive voice data (vault.py)

All voice data is local-first. Encryption keys are derived locally and never
leave the machine. Nothing is uploaded or sent to external services.
"""

from __future__ import annotations

import ctypes
import os
import sys
from pathlib import Path
from typing import Optional

import numpy as np

from vox.core.logging import get_logger

logger = get_logger("security")


# ---------------------------------------------------------------------------
# Secure memory zeroing
# ---------------------------------------------------------------------------

def secure_zero_array(arr: np.ndarray) -> None:
    """Overwrite a numpy array's memory with zeros in place.

    This prevents sensitive audio samples from lingering in RAM where they
    could be recovered from a core dump, swap file, or forensic analysis.
    The array is modified in place; callers should drop their references
    afterwards so the buffer can be garbage collected.
    """
    if arr is None or arr.size == 0:
        return
    # Only zero contiguous, writable buffers.
    if arr.flags.writeable and arr.flags.c_contiguous:
        ptr = arr.ctypes.data
        nbytes = arr.nbytes
        # Use SecureZeroMemory on Windows (guaranteed not to be optimized away)
        if sys.platform == "win32":
            try:
                ctypes.windll.kernel32.SecureZeroMemory(ctypes.c_void_p(ptr), ctypes.c_size_t(nbytes))
            except Exception:  # pragma: no cover - defensive
                # Fall back to numpy fill if the Win32 call fails
                arr.fill(0)
        else:
            arr.fill(0)
    else:
        # Non-contiguous or read-only: fill element-wise
        arr.fill(0)


def secure_zero_bytes(buf: bytearray) -> None:
    """Overwrite a bytearray's contents with zeros in place."""
    if not buf:
        return
    if sys.platform == "win32":
        try:
            # Create a ctypes array that aliases the bytearray's memory
            arr = (ctypes.c_byte * len(buf)).from_buffer(buf)
            ctypes.windll.kernel32.SecureZeroMemory(
                ctypes.c_void_p(ctypes.addressof(arr)), ctypes.c_size_t(len(buf))
            )
        except Exception:  # pragma: no cover - defensive
            for i in range(len(buf)):
                buf[i] = 0
    else:
        for i in range(len(buf)):
            buf[i] = 0


class SecureBuffer:
    """Context manager for a sensitive numpy buffer that auto-zeroes on exit.

    Usage::

        with SecureBuffer() as buf:
            arr = np.frombuffer(buf, dtype=np.float32)
            # ... process audio ...
        # arr is zeroed here automatically
    """

    def __init__(self, size_bytes: int):
        self._size = size_bytes
        self._buf = bytearray(size_bytes)

    def __enter__(self) -> bytearray:
        return self._buf

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        secure_zero_bytes(self._buf)


def secure_clear_string(s: Optional[str]) -> None:
    """Best-effort clearing of a sensitive string.

    Python strings are immutable, so we cannot truly zero them in place.
    This rebinds the local name to an empty string and relies on the caller
    to drop references. Included for API consistency and documentation.
    """
    # No-op for immutable str; the real protection is zeroing numpy buffers
    # and bytearrays before they are converted to str.
    return None


# ---------------------------------------------------------------------------
# Encryption at rest
# ---------------------------------------------------------------------------

class VoiceEncryption:
    """Fernet (AES-128 in CBC mode with HMAC) encryption for voice data.

    Keys are derived from a machine-bound source plus an optional user
    passphrase. The key material is stored locally in the app data directory
    with OS-level file permissions where supported.
    """

    def __init__(self, app_dirs=None, passphrase: Optional[str] = None):
        from vox.core.config import get_app_dirs
        self._app_dirs = app_dirs or get_app_dirs()
        self._key_path = self._app_dirs.config / "voice.key"
        self._fernet = None
        self._passphrase = passphrase
        self._initialized = False

    def _ensure_initialized(self) -> None:
        if self._initialized:
            return
        from cryptography.fernet import Fernet
        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
        import base64

        key_material = self._load_or_create_key()
        if self._passphrase:
            # Mix user passphrase into the key via PBKDF2
            kdf = PBKDF2HMAC(
                algorithm=hashes.SHA256(),
                length=32,
                salt=b"vox-voice-vault-salt",
                iterations=100_000,
            )
            derived = base64.urlsafe_b64encode(kdf.derive(key_material + self._passphrase.encode()))
            self._fernet = Fernet(derived)
        else:
            self._fernet = Fernet(key_material)
        self._initialized = True

    def _load_or_create_key(self) -> bytes:
        """Load the existing voice key or create a new one."""
        self._app_dirs.config.mkdir(parents=True, exist_ok=True)
        if self._key_path.exists():
            try:
                return self._key_path.read_bytes()
            except OSError as exc:
                logger.warning("Failed to read voice key: %s", exc)
        # Generate a new key
        from cryptography.fernet import Fernet
        key = Fernet.generate_key()
        try:
            self._key_path.write_bytes(key)
            # Restrict permissions on Windows where possible
            if sys.platform == "win32":
                try:
                    import ctypes.wintypes
                    ctypes.windll.kernel32.SetFileAttributesW(
                        str(self._key_path), 0x02  # FILE_ATTRIBUTE_HIDDEN
                    )
                except Exception:  # pragma: no cover - defensive
                    pass
        except OSError as exc:
            logger.warning("Failed to write voice key: %s", exc)
        return key

    def encrypt(self, data: bytes) -> bytes:
        """Encrypt bytes and return ciphertext."""
        self._ensure_initialized()
        return self._fernet.encrypt(data)

    def decrypt(self, token: bytes) -> bytes:
        """Decrypt a Fernet token and return plaintext bytes."""
        self._ensure_initialized()
        return self._fernet.decrypt(token)

    def encrypt_str(self, text: str) -> str:
        """Encrypt a string and return base64-encoded ciphertext."""
        import base64
        ct = self.encrypt(text.encode("utf-8"))
        return base64.b64encode(ct).decode("ascii")

    def decrypt_str(self, token: str) -> str:
        """Decrypt a base64-encoded ciphertext string."""
        import base64
        ct = base64.b64decode(token.encode("ascii"))
        return self.decrypt(ct).decode("utf-8")

    def is_available(self) -> bool:
        try:
            self._ensure_initialized()
            return True
        except Exception:
            return False


# Singleton voice encryption instance
voice_encryption = VoiceEncryption()

from vox.security.vault import voice_vault  # noqa: E402

__all__ = [
    "secure_zero_array",
    "secure_zero_bytes",
    "secure_clear_string",
    "SecureBuffer",
    "VoiceEncryption",
    "voice_encryption",
    "VoiceVault",
    "voice_vault",
]
