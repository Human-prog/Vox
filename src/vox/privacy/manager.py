"""Privacy manager for Project Vox (Phase 13).

Provides data deletion, data inventory, retention enforcement, and privacy
defaults verification. All data is local-first and user-controlled: nothing
is uploaded, nothing is used for external training, and the user can delete
all personal data at any time.
"""

from __future__ import annotations

import os
import shutil
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from vox.core.config import get_app_dirs
from vox.core.errors import StorageError
from vox.core.logging import get_logger
from vox.personalization.manager import personalization_manager
from vox.settings.manager import load_settings
from vox.storage.database import close_connection, get_connection

logger = get_logger("privacy")


@dataclass
class DataInventoryEntry:
    """A single entry in the data inventory report."""

    location: str
    description: str
    exists: bool
    size_bytes: Optional[int] = None
    record_count: Optional[int] = None


@dataclass
class DataInventory:
    """Complete inventory of all data stored by Project Vox."""

    entries: list[DataInventoryEntry]

    @property
    def total_size_bytes(self) -> int:
        return sum(e.size_bytes or 0 for e in self.entries)

    @property
    def total_records(self) -> int:
        return sum(e.record_count or 0 for e in self.entries)


class PrivacyManager:
    """Manages privacy operations: deletion, inventory, retention, defaults."""

    def __init__(self) -> None:
        self.app_dirs = get_app_dirs()

    # -- Data inventory ------------------------------------------------------

    def get_data_inventory(self) -> DataInventory:
        """Report all data stored by Project Vox, where, and how much."""
        entries: list[DataInventoryEntry] = []

        # SQLite database
        db_path = self.app_dirs.data / "vox.db"
        if db_path.exists():
            size = db_path.stat().st_size
            record_count = 0
            try:
                conn = get_connection()
                try:
                    for table in (
                        "settings",
                        "personal_dictionary",
                        "correction_preferences",
                        "correction_history",
                    ):
                        cur = conn.execute(
                            f"SELECT COUNT(*) AS c FROM {table}"
                        )
                        record_count += cur.fetchone()["c"]
                finally:
                    close_connection(conn)
            except StorageError:
                record_count = None
            entries.append(
                DataInventoryEntry(
                    location=str(db_path),
                    description="SQLite database (settings, personal dictionary, correction preferences, correction history)",
                    exists=True,
                    size_bytes=size,
                    record_count=record_count,
                )
            )
        else:
            entries.append(
                DataInventoryEntry(
                    location=str(db_path),
                    description="SQLite database (settings, personal dictionary, correction preferences, correction history)",
                    exists=False,
                )
            )

        # Log files
        log_dir = self.app_dirs.logs
        log_file = log_dir / "vox.log"
        if log_file.exists():
            size = log_file.stat().st_size
            entries.append(
                DataInventoryEntry(
                    location=str(log_file),
                    description="Application log file (no audio or transcript content)",
                    exists=True,
                    size_bytes=size,
                )
            )
        else:
            entries.append(
                DataInventoryEntry(
                    location=str(log_file),
                    description="Application log file (no audio or transcript content)",
                    exists=False,
                )
            )

        # Rotated log backups
        rotated = sorted(log_dir.glob("vox.log.*")) if log_dir.exists() else []
        rotated_size = sum(f.stat().st_size for f in rotated)
        if rotated:
            entries.append(
                DataInventoryEntry(
                    location=str(log_dir),
                    description=f"Rotated log backups ({len(rotated)} files)",
                    exists=True,
                    size_bytes=rotated_size,
                )
            )

        # Debug log (Rust DLL output)
        debug_log = self.app_dirs.logs / "debug.log"
        if debug_log.exists():
            entries.append(
                DataInventoryEntry(
                    location=str(debug_log),
                    description="Rust debug logger output",
                    exists=True,
                    size_bytes=debug_log.stat().st_size,
                )
            )

        return DataInventory(entries=entries)

    # -- Data deletion -------------------------------------------------------

    def delete_all_data(self) -> dict[str, bool]:
        """Delete all personal data stored by Project Vox.

        Returns a dict mapping data type to deletion success (True/False).
        This is a user-controlled, irreversible operation. No data is uploaded
        or used for training — it is simply removed from the local machine.
        """
        results: dict[str, bool] = {}

        # 1. Personal dictionary + correction preferences (via PersonalizationManagerImpl)
        try:
            personalization_manager.clear_all()
            results["personalization"] = True
            logger.info("Deleted all personalization data (privacy: user-requested)")
        except Exception as exc:  # pragma: no cover - defensive
            logger.warning("Failed to delete personalization data: %s", exc)
            results["personalization"] = False

        # 2. Settings
        try:
            conn = get_connection()
            try:
                conn.execute("DELETE FROM settings")
                conn.execute("DELETE FROM correction_history")
                conn.commit()
            finally:
                close_connection(conn)
            results["settings"] = True
            results["correction_history"] = True
            logger.info(
                "Deleted all settings and correction history (privacy: user-requested)"
            )
        except StorageError as exc:
            logger.warning("Failed to delete settings: %s", exc)
            results["settings"] = False
            results["correction_history"] = False

        # 3. Log files
        log_dir = self.app_dirs.logs
        if log_dir.exists():
            deleted = True
            for f in log_dir.iterdir():
                try:
                    if f.is_file():
                        f.unlink()
                    elif f.is_dir():
                        shutil.rmtree(f)
                except OSError as exc:  # pragma: no cover - defensive
                    logger.warning("Failed to delete log file %s: %s", f, exc)
                    deleted = False
            results["logs"] = deleted
            if deleted:
                logger.info("Deleted all log files (privacy: user-requested)")
        else:
            results["logs"] = True  # nothing to delete

        # 4. Debug log (Rust DLL)
        # The Rust debugger writes to "vox-debug.log" and/or "debug.log" in the app data logs dir.
        for log_name in ("vox-debug.log", "debug.log"):
            log_path = self.app_dirs.logs / log_name
            if log_path.exists():
                try:
                    log_path.unlink()
                    logger.info("Deleted %s (privacy: user-requested)", log_name)
                except OSError as exc:  # pragma: no cover - defensive
                    logger.warning("Failed to delete %s: %s", log_name, exc)

        # 5. Encrypted voice vault + key (user-requested irreversible deletion)
        try:
            from vox.security import voice_vault
            vault_path = self.app_dirs.data / "voice_vault.jsonl"
            key_path = self.app_dirs.config / "voice.key"
            vault_deleted = False
            if vault_path.exists():
                vault_path.unlink()
                vault_deleted = True
                logger.info("Voice vault file deleted (privacy: user-requested)")
            else:
                logger.debug("Voice vault file not found — nothing to delete")
            key_deleted = False
            if key_path.exists():
                key_path.unlink()
                key_deleted = True
                logger.info("Voice vault key deleted (privacy: user-requested)")
            else:
                logger.debug("Voice vault key not found — nothing to delete")
            # Track success separately: vault deletion is a best-effort file delete.
            # If the vault file existed and was removed, mark it True.
            if vault_deleted:
                results["voice_vault"] = True
            else:
                results["voice_vault"] = not vault_path.exists()  # True if already absent
            if key_deleted:
                results["voice_vault_key"] = True
            else:
                results["voice_vault_key"] = not key_path.exists()  # True if already absent
        except Exception as exc:
            logger.warning("Failed to delete voice vault/key: %s", exc)
            results["voice_vault"] = False
            results["voice_vault_key"] = False

        return results

    # -- Retention enforcement ----------------------------------------------

    def enforce_retention(
        self,
        max_log_age_days: int = 30,
        max_correction_history_days: int = 90,
    ) -> dict[str, int]:
        """Enforce retention policies on stored data.

        Removes old log files and old correction history beyond the specified
        age thresholds. Personal dictionary terms are never auto-removed
        (user-controlled only).

        Returns a dict with counts of items removed.
        """
        removed: dict[str, int] = {"log_files": 0, "correction_records": 0}

        # Rotate/delete old log files
        log_dir = self.app_dirs.logs
        if log_dir.exists():
            cutoff = datetime.now(timezone.utc)
            for f in log_dir.iterdir():
                if not f.is_file():
                    continue
                try:
                    mtime = datetime.fromtimestamp(
                        f.stat().st_mtime, tz=timezone.utc
                    )
                    age_days = (cutoff - mtime).days
                    if age_days > max_log_age_days:
                        f.unlink()
                        removed["log_files"] += 1
                        logger.debug(
                            "Deleted old log file: %s (age %d days)", f, age_days
                        )
                except OSError as exc:  # pragma: no cover - defensive
                    logger.warning("Failed to check log file %s: %s", f, exc)

        # Prune old correction preferences
        try:
            conn = get_connection()
            try:
                cur = conn.execute(
                    """
                    DELETE FROM correction_preferences
                    WHERE created_at < datetime('now', ?)
                    """,
                    (f"-{max_correction_history_days} days",),
                )
                conn.commit()
                removed["correction_records"] = cur.rowcount or 0
                if removed["correction_records"] > 0:
                    logger.info(
                        "Pruned %d old correction preference records (retention: %d days)",
                        removed["correction_records"],
                        max_correction_history_days,
                    )

                # Prune old correction history records as well
                cur = conn.execute(
                    """
                    DELETE FROM correction_history
                    WHERE timestamp < datetime('now', ?)
                    """,
                    (f"-{max_correction_history_days} days",),
                )
                conn.commit()
                pruned_history = cur.rowcount or 0
                removed["correction_records"] += pruned_history
                if pruned_history > 0:
                    logger.info(
                        "Pruned %d old correction history records (retention: %d days)",
                        pruned_history,
                        max_correction_history_days,
                    )
            finally:
                close_connection(conn)
        except StorageError as exc:
            logger.warning("Failed to prune correction history: %s", exc)

        return removed

    # -- Privacy defaults verification --------------------------------------

    def verify_defaults(self) -> dict[str, bool]:
        """Verify that privacy-sensitive defaults are set correctly.

        Returns a dict mapping setting name to whether the default is privacy-safe.
        """
        settings = load_settings()
        return {
            "save_transcripts_off_by_default": settings.privacy.save_transcripts is False,
            "save_audio_off_by_default": settings.privacy.save_audio is False,
            "app_detection_off_by_default": settings.privacy.app_detection is False,
            "read_surrounding_text_off_by_default": settings.privacy.read_surrounding_text is False,
            "telemetry_off_by_default": settings.privacy.telemetry is False,
            "local_ai_off_by_default": settings.correction.use_local_ai is False,
            "context_formatting_off_by_default": settings.formatting.enabled is False,
            "microphone_recording_disabled_by_default": settings.privacy.microphone_recording_allowed is False,
            "correction_review_enabled_by_default": settings.correction.enable_correction_review is True,
        }


# Singleton instance for convenience.
privacy_manager = PrivacyManager()
