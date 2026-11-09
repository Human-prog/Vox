"""Encrypted voice vault for Project Vox.

Persists sensitive voice data (transcripts, audio metadata, correction
history) encrypted at rest using Fernet. Nothing is stored in plaintext on
disk. The vault is used when the user opts into saving transcripts or audio.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from vox.core.config import get_app_dirs
from vox.core.logging import get_logger
from vox.security import voice_encryption

logger = get_logger("security.vault")


class VoiceVault:
    """Encrypted key-value store for voice data.

    Values are encrypted with Fernet before being written to a local JSONL
    file. The key file (``voice.key``) protects all values. If the key is
    lost, all vault data is unrecoverable by design.
    """

    def __init__(self, app_dirs=None):
        from vox.core.config import get_app_dirs
        import threading
        self._app_dirs = app_dirs or get_app_dirs()
        self._vault_path = self._app_dirs.data / "voice_vault.jsonl"
        self._lock = threading.Lock()
        self._initialized = False

    def _ensure(self) -> None:
        if self._initialized:
            return
        import threading
        self._lock = threading.Lock()
        self._app_dirs.data.mkdir(parents=True, exist_ok=True)
        self._initialized = True

    def _now_iso(self) -> str:
        return datetime.now(timezone.utc).isoformat()

    def write(self, key: str, value: Any) -> None:
        """Encrypt and store ``value`` under ``key``.

        Replaces any existing value for the same key. The record is appended
        to the JSONL file; reads always use the latest value for a given key.
        """
        self._ensure()
        import threading
        with self._lock:
            plaintext = json.dumps({"key": key, "value": value, "written_at": self._now_iso()})
            ciphertext = voice_encryption.encrypt(plaintext.encode("utf-8"))
            record = json.dumps(
                {"key": key, "ciphertext": ciphertext.decode("utf-8"), "written_at": self._now_iso()}
            )
            with open(self._vault_path, "a", encoding="utf-8") as f:
                f.write(record + "\n")
        logger.debug("Vault wrote encrypted record for key: %s", key)

    def read(self, key: str) -> Any | None:
        """Return the decrypted value for ``key``, or None if not found."""
        self._ensure()
        import threading
        with self._lock:
            if not self._vault_path.exists():
                return None
            latest: str | None = None
            with open(self._vault_path, "r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        rec = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    if rec.get("key") == key:
                        latest = rec.get("ciphertext")
            if latest is None:
                return None
            plaintext = voice_encryption.decrypt(latest.encode("utf-8"))
            data = json.loads(plaintext)
            return data.get("value")

    def delete(self, key: str) -> bool:
        """Remove all records for ``key`` by rewriting the vault without them.

        The plaintext is never touched — records are simply excluded from the
        rewritten file, and the old file is replaced.
        """
        self._ensure()
        import threading
        with self._lock:
            if not self._vault_path.exists():
                return False
            kept = []
            removed = False
            with open(self._vault_path, "r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        rec = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    if rec.get("key") == key:
                        removed = True
                        continue
                    kept.append(line)
            # Atomic rewrite
            tmp_path = self._vault_path.with_suffix(".jsonl.tmp")
            with open(tmp_path, "w", encoding="utf-8") as f:
                for line in kept:
                    f.write(line + "\n")
            os_replace = __import__("os").replace
            os_replace(tmp_path, self._vault_path)
        if removed:
            logger.debug("Vault deleted records for key: %s", key)
        return removed

    def list_keys(self) -> list[str]:
        """Return all keys currently stored in the vault."""
        self._ensure()
        import threading
        with self._lock:
            if not self._vault_path.exists():
                return []
            keys = set()
            with open(self._vault_path, "r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        rec = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    k = rec.get("key")
                    if k:
                        keys.add(k)
            return sorted(keys)

    def wipe(self) -> int:
        """Delete the entire vault file. Returns number of records removed."""
        self._ensure()
        import threading
        with self._lock:
            count = 0
            if self._vault_path.exists():
                # Count records before deleting
                with open(self._vault_path, "r", encoding="utf-8") as f:
                    count = sum(1 for line in f if line.strip())
                self._vault_path.unlink()
                logger.warning("Voice vault wiped: %d records removed", count)
            return count


# Singleton vault instance
voice_vault = VoiceVault()
