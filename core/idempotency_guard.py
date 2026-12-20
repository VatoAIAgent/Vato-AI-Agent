"""Idempotency guard: content-addressed dedup for writes and terminal normalisation.

Design doc reference:
  docs/production-grade-deterministic-architecture.md §6
"""

from __future__ import annotations

import hashlib
import os
import re
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class WriteFingerprint:
    """Immutable fingerprint of a write operation.

    Two WriteFingerprints with the same ``sha256`` represent the same
    logical write and can be deduplicated.
    """

    path: str
    content_hash: str  # SHA256 of normalised content
    canonical_hash: str  # SHA256 of the canonicalised <invoke> block


class IdempotencyGuard:
    """Content-addressed deduplication for file writes.

    Usage::

        guard = IdempotencyGuard()
        if guard.is_new_write("a.txt", "hello", canonical_invoke="..."):
            # actually write
            guard.record_write("a.txt", "hello", canonical_invoke="...")
        else:
            # no-op: exact same write already seen
            pass
    """

    def __init__(self) -> None:
        # path_norm → WriteFingerprint
        self._last_write: dict[str, WriteFingerprint] = {}

    @staticmethod
    def _norm_path(path: str) -> str:
        return os.path.normpath(str(path).strip()).lower().replace("\\", "/")

    @staticmethod
    def _content_hash(content: str) -> str:
        """Deterministic SHA256 of normalised content."""
        normalised = str(content).replace("\r\n", "\n").rstrip("\n")
        return hashlib.sha256(normalised.encode("utf-8")).hexdigest()

    @staticmethod
    def _canonical_hash(canonical_xml: str) -> str:
        """Deterministic SHA256 of the canonicalised invoke block."""
        return hashlib.sha256(str(canonical_xml).encode("utf-8")).hexdigest()

    def is_new_write(self, path: str, content: str, canonical_xml: str = "") -> bool:
        """Return True if this write has not been seen before (or content changed)."""
        key = self._norm_path(path)
        content_h = self._content_hash(content)
        canon_h = self._canonical_hash(canonical_xml) if canonical_xml else content_h
        fp = WriteFingerprint(path=key, content_hash=content_h, canonical_hash=canon_h)

        previous = self._last_write.get(key)
        if previous is None:
            return True
        # New if EITHER content changed OR canonical form changed
        return previous.content_hash != fp.content_hash or previous.canonical_hash != fp.canonical_hash

    def is_duplicate(self, path: str, content: str, canonical_xml: str = "") -> bool:
        """Return True if this exact write has already been seen."""
        return not self.is_new_write(path, content, canonical_xml)

    def record_write(self, path: str, content: str, canonical_xml: str = "") -> WriteFingerprint:
        """Record a write so future identical writes are deduplicated.

        Returns the fingerprint that was stored.
        """
        key = self._norm_path(path)
        content_h = self._content_hash(content)
        canon_h = self._canonical_hash(canonical_xml) if canonical_xml else content_h
        fp = WriteFingerprint(path=key, content_hash=content_h, canonical_hash=canon_h)
        self._last_write[key] = fp
        return fp

    def get_last_fingerprint(self, path: str) -> WriteFingerprint | None:
        return self._last_write.get(self._norm_path(path))

    def invalidate(self, path: str) -> None:
        """Forget the recorded fingerprint for *path*.

        Called when the file is known to have been modified outside the
        tracked write path (e.g. PYTHON_SANDBOX writes), so future duplicate
        checks do not compare against a stale fingerprint.
        """
        self._last_write.pop(self._norm_path(path), None)

    @staticmethod
    def content_matches_disk(path: str, content: str) -> bool:
        """Return True if *content* is identical to the file's current on-disk content.

        Used to confirm that a duplicate-looking write is a true no-op before
        skipping it. Missing/unreadable files return False so the write is
        allowed to proceed.
        """
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as fh:
                disk_content = fh.read()
        except OSError:
            return False
        return IdempotencyGuard._content_hash(disk_content) == IdempotencyGuard._content_hash(content)

    def reset(self) -> None:
        self._last_write.clear()

    def snapshot(self) -> dict[str, Any]:
        """Deterministic snapshot for event logs / tests."""
        return {
            path: {"content_hash": fp.content_hash, "canonical_hash": fp.canonical_hash}
            for path, fp in sorted(self._last_write.items())
        }


def normalise_terminal_command(command: str) -> str:
    r"""Return a deterministic normalised form of a terminal command.

    Normalisation steps (always applied, in order):
    1. Strip whitespace.
    2. Lower-case.
    3. Collapse multiple spaces to single space.
    4. Resolve relative path markers (``.\``, ``./`` → remove).
    5. Replace forward slashes with back-slashes on Windows, vice versa on Unix.
    """
    cmd = str(command or "").strip().lower()
    cmd = re.sub(r"\s+", " ", cmd)
    cmd = re.sub(r"^[.\\/]+", "", cmd)  # remove leading .\ or ./
    cmd = cmd.replace("./", "").replace(".\\", "")
    # Normalise path separators
    if os.name == "nt":
        cmd = cmd.replace("/", "\\")
    else:
        cmd = cmd.replace("\\", "/")
    return cmd.strip()


def command_signature(command: str, file_change_generation: int = 0) -> str:
    """Deterministic signature for terminal-loop detection.

    Combines the normalised command with the current file-change generation
    so that identical commands on different file generations are NOT
    considered duplicates.
    """
    norm = normalise_terminal_command(command)
    payload = f"{norm}|gen={file_change_generation}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


__all__ = [
    "IdempotencyGuard",
    "WriteFingerprint",
    "command_signature",
    "normalise_terminal_command",
]
