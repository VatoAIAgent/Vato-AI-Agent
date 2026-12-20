"""Turn-level file backup and rollback for atomic file operations.

Provides lightweight snapshot/restore so that if any file operation in a
batch fails, all changes made earlier in the same turn can be rolled back.
Post-write verification is also supported: expected content hashes and a
content-security scan can be applied before the batch is committed.
"""
from __future__ import annotations

import hashlib
import logging
import os
import shutil
from typing import Any, Optional

from core.content_security import is_dangerous_file_content


def _normalize_text(text: str) -> str:
    """Normalize line endings so hash comparison is resilient to CRLF/LF differences."""
    return str(text or "").replace("\r\n", "\n").replace("\r", "\n")


def _hash_text(text: str) -> str:
    """Return a stable SHA-256 hash of text after normalizing line endings."""
    return hashlib.sha256(_normalize_text(text).encode("utf-8")).hexdigest()


def _read_file_text(file_path: str, file_manager: Optional[Any] = None) -> str | None:
    """Read a file as text, preferring the file manager if available."""
    if file_manager is not None:
        try:
            content = file_manager.read_file(file_path)
            if content is not None:
                return content
        except Exception:
            pass
    try:
        with open(file_path, "r", encoding="utf-8", errors="replace") as f:
            return f.read()
    except Exception:
        return None


class TurnFileBackup:
    """Backup files before a turn of operations; restore on failure or commit on success."""

    _SUFFIX = ".turn_bak"

    def __init__(self) -> None:
        self._backed_up: dict[str, str] = {}  # relative path → full backup path
        self._pre_hashes: dict[str, str | None] = {}  # relative path → pre-batch hash
        self._expected_hashes: dict[str, str] = {}  # relative path → expected post-batch hash
        self._post_hashes: dict[str, str | None] = {}  # relative path → actual post-batch hash

    def backup_file(self, file_path: str, file_manager: Optional[Any] = None) -> bool:
        """Create a .turn_bak copy of *file_path* if it exists and hasn't been backed up yet.

        Args:
            file_path: Relative or absolute path to the file.
            file_manager: Optional FileManager instance to resolve relative paths.

        Returns:
            True if a backup was created (or file didn't exist, so nothing to back up).
        """
        normalized = str(file_path or "").strip()
        if not normalized:
            return False

        if normalized in self._backed_up:
            return True

        full_path = normalized
        if file_manager is not None and not os.path.isabs(normalized):
            try:
                resolved = file_manager.resolve_workspace_path(normalized)
                if resolved:
                    full_path = resolved
            except Exception:
                pass

        if not os.path.isfile(full_path):
            # Nothing to back up (new file). Record it so we know to delete on rollback.
            self._backed_up[normalized] = ""
            self._pre_hashes[normalized] = None
            return True

        backup_path = full_path + self._SUFFIX
        try:
            shutil.copy2(full_path, backup_path)
            self._backed_up[normalized] = backup_path
            try:
                pre_content = _read_file_text(full_path, file_manager)
                self._pre_hashes[normalized] = _hash_text(pre_content) if pre_content is not None else None
            except Exception:
                self._pre_hashes[normalized] = None
            return True
        except Exception as e:
            logging.warning(f"[TurnFileBackup] Failed to back up {full_path}: {e}")
            return False

    def restore_all(self, file_manager: Optional[Any] = None) -> list[str]:
        """Restore all backed-up files to their original state.

        New files (backed up with empty path) are deleted.

        Returns:
            List of successfully restored paths.
        """
        restored: list[str] = []
        for original, backup in self._backed_up.items():
            full_original = original
            if file_manager is not None and not os.path.isabs(original):
                try:
                    resolved = file_manager.resolve_workspace_path(original)
                    if resolved:
                        full_original = resolved
                except Exception:
                    pass

            if backup and os.path.isfile(backup):
                try:
                    shutil.copy2(backup, full_original)
                    restored.append(original)
                except Exception as e:
                    logging.error(f"[TurnFileBackup] Restore failed for {full_original}: {e}")
            elif not backup:
                # File was newly created this turn → delete it on rollback
                try:
                    if os.path.isfile(full_original):
                        os.remove(full_original)
                        restored.append(original)
                except Exception as e:
                    logging.error(f"[TurnFileBackup] Failed to remove new file {full_original}: {e}")
        return restored

    def commit(self) -> None:
        """Drop all backups — the turn succeeded."""
        for backup in self._backed_up.values():
            if backup and os.path.isfile(backup):
                try:
                    os.remove(backup)
                except Exception as e:
                    logging.debug(f"[TurnFileBackup] Cleanup failed for {backup}: {e}")
        self._backed_up.clear()

    def record_expected_content(self, file_path: str, expected_content: str) -> None:
        """Record the expected final hash for a file that will be modified this turn."""
        normalized = str(file_path or "").strip()
        if not normalized:
            return
        self._expected_hashes[normalized] = _hash_text(expected_content)

    def verify_and_commit(
        self,
        file_manager: Optional[Any] = None,
        on_security_block: Optional[Any] = None,
    ) -> list[str]:
        """Verify all recorded files match their expected content and pass a security scan.

        Returns an empty list if verification succeeds. On failure, restores all
        files from backups and returns a list of human-readable failure messages.

        Args:
            on_security_block: Optional callback(file_path, pattern) invoked for
                each dangerous-content detection so the caller can update telemetry.
        """
        failures: list[str] = []

        for file_path, expected_hash in self._expected_hashes.items():
            full_path = file_path
            if file_manager is not None and not os.path.isabs(file_path):
                try:
                    resolved = file_manager.resolve_workspace_path(file_path)
                    if resolved:
                        full_path = resolved
                except Exception:
                    pass

            actual_content = _read_file_text(full_path, file_manager)
            if actual_content is None:
                failures.append(f"{file_path}: file missing or unreadable after write")
                continue

            actual_hash = _hash_text(actual_content)
            self._post_hashes[file_path] = actual_hash

            if actual_hash != expected_hash:
                pre_hash = (self._pre_hashes.get(file_path) or "none")[:8]
                failures.append(
                    f"{file_path}: hash mismatch "
                    f"(expected {expected_hash[:8]}..., actual {actual_hash[:8]}..., pre {pre_hash})"
                )
                continue

            dangerous, pattern = is_dangerous_file_content(actual_content, file_path)
            if dangerous:
                failures.append(f"{file_path}: dangerous content detected ({pattern})")
                if on_security_block is not None:
                    try:
                        on_security_block(file_path, pattern)
                    except Exception:
                        pass

        if failures:
            logging.warning("[TurnFileBackup] Verification failed: %s", failures)
            self.restore_all(file_manager)
            self.commit()
        else:
            self.commit()

        return failures

    def __len__(self) -> int:
        return len(self._backed_up)
