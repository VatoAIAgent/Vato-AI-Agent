"""Deterministic Verification DAG for file write → verify → write chains.

Replaces the ad-hoc ``_pending_verification_reads: set[str]`` with a proper
Directed Acyclic Graph of file nodes and verification edges.

Design doc reference:
  docs/production-grade-deterministic-architecture.md §2
"""

from __future__ import annotations

import hashlib
import logging
import os
import re
from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class FileNodeState(Enum):
    """Lifecycle of a file in the verification DAG."""

    UNTRACKED = "untracked"
    UNVERIFIED = "unverified"
    VERIFIED = "verified"


class ProofType(Enum):
    """How a file was proven to be in a verified state."""

    DIRECT_READ = "direct_read"          # READ_FILE on exact path
    TERMINAL_FINGERPRINT = "terminal"    # Terminal output contained path/hash/grep proof
    CROSS_REFERENCE = "cross_ref"        # Another verified file transitively references this one
    AUTO_EXPIRED = "auto_expired"        # Stale verification gate auto-cleared after N turns


@dataclass(frozen=True)
class VerificationEvent:
    """Immutable record of a single verification transition."""

    file_path: str
    proof_type: ProofType
    proof_detail: str = ""        # e.g. command string, or "READ_FILE"
    timestamp: float = 0.0


@dataclass
class FileNode:
    """A node in the verification DAG representing one file path."""

    path: str
    state: FileNodeState = FileNodeState.UNTRACKED
    proof: ProofType | None = None
    proof_detail: str = ""
    # If this file was written, it must be verified before any downstream writes.
    requires_verification: bool = False
    # Turn index when this node was last written (for stale-timeout logic).
    turn_index: int = 0
    # Ordered list of events that affected this node.
    event_log: list[VerificationEvent] = field(default_factory=list)

    def _norm(self) -> str:
        return os.path.normpath(self.path).lower().replace("\\", "/")


class VerificationDAG:
    """Deterministic DAG modelling file write → verify dependencies.

    Rules:
    1. ``record_write(path)`` creates / updates a node to ``UNVERIFIED``.
    2. ``record_read(path)`` transitions a node to ``VERIFIED`` (Direct).
    3. ``record_terminal(stdout, command)`` scans stdout for file proofs.
       If found, transitions matching nodes to ``VERIFIED`` (Terminal).
    4. ``can_write(path)`` returns True iff the node is ``VERIFIED`` or
       ``UNTRACKED``.  ``UNVERIFIED`` nodes block writes.
    5. ``pending()`` returns all ``UNVERIFIED`` paths.
    6. All operations are deterministic: same sequence of calls → same state.
    """

    def __init__(self) -> None:
        # Normalised path → FileNode
        self._nodes: dict[str, FileNode] = {}
        # Monotonic turn counter for stale-verification timeout.
        self._current_turn: int = 0
        # Content-hash dedup: path_norm → last content hash (blocks identical re-writes).
        self._last_content_hash: dict[str, str] = {}
        # Terminal verification patterns (compiled once).
        self._path_in_stdout_re = re.compile(
            r"[\s\"\'\`]"            # whitespace or quote before
            r"(.+?)"                  # path candidate
            r"[\s\"\'\`]",            # whitespace or quote after
            re.IGNORECASE,
        )

    # ──────────────────────────────────────────────────────────────────────────
    # Internal helpers
    # ──────────────────────────────────────────────────────────────────────────

    @staticmethod
    def _content_hash(content: str) -> str:
        """Deterministic SHA256 of normalised content."""
        normalised = str(content).replace("\r\n", "\n").rstrip("\n")
        return hashlib.sha256(normalised.encode("utf-8")).hexdigest()

    def _norm(self, path: str) -> str:
        return os.path.normpath(str(path).strip()).lower().replace("\\", "/")

    def _get_or_create(self, path: str) -> FileNode:
        key = self._norm(path)
        if key not in self._nodes:
            self._nodes[key] = FileNode(path=str(path).strip())
        return self._nodes[key]

    def _transition(
        self,
        path: str,
        new_state: FileNodeState,
        proof_type: ProofType | None,
        proof_detail: str = "",
    ) -> VerificationEvent | None:
        """Attempt a state transition; return event if changed, else None."""
        node = self._get_or_create(path)
        if node.state == new_state and node.proof == proof_type:
            return None  # idempotent — no change

        node.state = new_state
        node.proof = proof_type
        node.proof_detail = proof_detail
        evt = VerificationEvent(
            file_path=node.path,
            proof_type=proof_type or ProofType.DIRECT_READ,
            proof_detail=proof_detail,
        )
        node.event_log.append(evt)
        logging.debug(
            "[verification_dag] %s → %s (%s) for %s",
            node.state.value,
            new_state.value,
            (proof_type.value if proof_type else "none"),
            node.path,
        )
        return evt

    # ──────────────────────────────────────────────────────────────────────────
    # Public API
    # ──────────────────────────────────────────────────────────────────────────

    def increment_turn(self) -> None:
        """Advance the monotonic turn counter. Called once per AI response cycle."""
        self._current_turn += 1

    def auto_clear_stale(self, max_turn_age: int = 5) -> list[str]:
        """Auto-verify UNVERIFIED nodes older than *max_turn_age* turns.

        Returns the list of paths that were auto-cleared.
        """
        cleared: list[str] = []
        cutoff = self._current_turn - max_turn_age
        for _key, node in list(self._nodes.items()):
            if node.state == FileNodeState.UNVERIFIED and node.turn_index <= cutoff:
                self._transition(
                    node.path,
                    FileNodeState.VERIFIED,
                    ProofType.AUTO_EXPIRED,
                    proof_detail=f"auto-cleared after {max_turn_age} turns (written turn {node.turn_index})",
                )
                cleared.append(node.path)
                logging.info(
                    "[verification_dag] Auto-cleared stale verification for %s "
                    "after %d turns (written turn %d, current turn %d)",
                    node.path, max_turn_age, node.turn_index, self._current_turn,
                )
        return cleared

    def record_write(self, path: str, content_hash: str = "") -> None:
        """Mark a file as written (or modified) and requiring verification."""
        node = self._get_or_create(path)
        if node.state != FileNodeState.VERIFIED:
            node.state = FileNodeState.UNVERIFIED
        node.requires_verification = True
        node.turn_index = self._current_turn
        # If it was already verified from a previous generation, it becomes
        # unverified again because the *new* content must be verified.
        if node.state == FileNodeState.VERIFIED:
            node.state = FileNodeState.UNVERIFIED
            node.proof = None
            node.proof_detail = ""
        # Record content hash for duplicate detection
        if content_hash:
            self._last_content_hash[self._norm(path)] = content_hash

    def record_read(self, path: str) -> VerificationEvent | None:
        """Record a READ_FILE as direct verification proof.

        No-op for untracked files (files never written in this DAG).
        """
        key = self._norm(path)
        node = self._nodes.get(key)
        if node is None:
            return None
        return self._transition(
            path, FileNodeState.VERIFIED, ProofType.DIRECT_READ, proof_detail="READ_FILE"
        )

    def record_terminal(self, stdout: str, command: str) -> list[VerificationEvent]:
        """Scan terminal stdout for file-path fingerprints.

        If the command or stdout contains evidence that a previously-written
        file was inspected, mark it as verified via terminal proof.

        Returns the list of verification events produced.
        """
        evts: list[VerificationEvent] = []
        text = str(stdout or "").lower()
        cmd = str(command or "").lower()

        # Fast path: no unverified nodes → nothing to do.
        unverified = self.pending()
        if not unverified:
            return evts

        for path in unverified:
            if self._stdout_proves_file(text, cmd, path):
                evt = self._transition(
                    path,
                    FileNodeState.VERIFIED,
                    ProofType.TERMINAL_FINGERPRINT,
                    proof_detail=cmd[:200],
                )
                if evt:
                    evts.append(evt)

        return evts

    def can_write(self, path: str, content_hash: str = "") -> bool:
        """Return True if writing to *path* is allowed.

        Allowed when:
        - The file is UNTRACKED (never written in this session).
        - The file is VERIFIED.

        Blocked when:
        - The file is UNVERIFIED (written but not yet verified).
        - The content hash matches the last recorded write (duplicate content).
        """
        key = self._norm(path)
        node = self._nodes.get(key)
        if node is None:
            # Still block if duplicate content was written to this path before
            if content_hash and self._last_content_hash.get(key) == content_hash:
                return False
            return True  # untracked
        if node.state == FileNodeState.UNVERIFIED:
            return False
        # Block duplicate content even on verified/untracked files
        if content_hash and self._last_content_hash.get(key) == content_hash:
            return False
        return True

    def pending(self) -> list[str]:
        """Return all file paths currently in UNVERIFIED state."""
        return [
            node.path
            for node in self._nodes.values()
            if node.state == FileNodeState.UNVERIFIED
        ]

    def is_verified(self, path: str) -> bool:
        """Return True if the file is in VERIFIED state."""
        key = self._norm(path)
        node = self._nodes.get(key)
        return node is not None and node.state == FileNodeState.VERIFIED

    def get_node(self, path: str) -> FileNode | None:
        """Return the node for a path, or None if untracked."""
        return self._nodes.get(self._norm(path))

    def reset(self) -> None:
        """Clear the DAG. Used on session reset."""
        self._nodes.clear()
        self._last_content_hash.clear()

    def snapshot(self) -> dict[str, Any]:
        """Deterministic serialisable snapshot for event logs."""
        return {
            path: {
                "state": node.state.value,
                "proof": (node.proof.value if node.proof else None),
                "proof_detail": node.proof_detail,
                "requires_verification": node.requires_verification,
                "turn_index": node.turn_index,
            }
            for path, node in sorted(self._nodes.items())
        }

    def restore(self, data: dict[str, Any]) -> None:
        """Restore node state from a snapshot. Preserves existing nodes where
        the snapshot is missing them so callers can merge incrementally."""
        for path, node_data in data.items():
            node = self._get_or_create(path)
            try:
                node.state = FileNodeState(node_data.get("state", "untracked"))
            except Exception:
                pass
            proof_val = node_data.get("proof")
            if proof_val:
                try:
                    node.proof = ProofType(proof_val)
                except Exception:
                    node.proof = None
            else:
                node.proof = None
            node.proof_detail = node_data.get("proof_detail", "")
            node.requires_verification = node_data.get("requires_verification", False)
            node.turn_index = node_data.get("turn_index", 0)

    # ──────────────────────────────────────────────────────────────────────────
    # Terminal fingerprint heuristics (deterministic, bounded)
    # ──────────────────────────────────────────────────────────────────────────

    def _stdout_proves_file(self, stdout: str, command: str, path: str) -> bool:
        """Determine whether *stdout* or *command* proves *path* was inspected.

        This is intentionally conservative: we only return True when there is
        strong evidence, never on a weak guess."""
        norm_path = self._norm(path)
        path_lower = norm_path.lower()
        basename = os.path.basename(path_lower)

        # 0. Command directly references the file with a strong inspection verb.
        #    This catches "cat test.ps1" or "Get-Content test.ps1" even when
        #    the stdout doesn't echo the filename.
        strong_inspection_verbs = (
            "cat ", "get-content", "gc ", "type ", "more ", "less ",
            "head ", "tail ", "grep ", "findstr ", "select-string",
            "test-path", "get-filehash", "checksum", "md5sum", "sha256sum",
        )
        if basename in command and any(verb in command for verb in strong_inspection_verbs):
            return True

        # 1. Exact path appears in stdout.
        if path_lower in stdout and len(path) > 3:
            return True

        # 2. The basename appears in stdout AND the command references the file.
        if basename in stdout and basename in command:
            inspection_verbs = (
                "cat ", "get-content", "gc ", "type ", "more ", "less ",
                "head ", "tail ", "grep ", "findstr ", "select-string",
                "test-path", "get-filehash", "checksum", "md5sum", "sha256sum",
                "ls ", "dir ", "get-childitem", "gci ",
            )
            if any(verb in command for verb in inspection_verbs):
                return True

        # 3. Hash / checksum patterns in stdout that could match this file.
        hash_patterns = [
            rf"\b[a-f0-9]{{32,64}}\b.*{re.escape(basename)}",
            rf"{re.escape(basename)}.*\b[a-f0-9]{{32,64}}\b",
        ]
        for pattern in hash_patterns:
            if re.search(pattern, stdout, re.IGNORECASE):
                return True

        # 4. File listing output that includes the basename (e.g. Get-ChildItem, ls -la).
        if re.search(rf"[\s\-]+{re.escape(basename)}(?:\s|$)", stdout, re.IGNORECASE):
            listing_cmds = (
                "ls ", "dir ", "get-childitem", "gci ", "find ",
            )
            if any(lc in command for lc in listing_cmds):
                return True

        return False


# ──────────────────────────────────────────────────────────────────────────────
# Drop-in adapter for the legacy ``_pending_verification_reads: set[str]`` API.
# This lets ``ui/main_window.py`` migrate incrementally.
# ──────────────────────────────────────────────────────────────────────────────


class VerificationGateAdapter:
    """Wraps ``VerificationDAG`` to expose the legacy ``set()`` API.

    Used for incremental migration in ``ui/main_window.py``.
    """

    def __init__(self, artifact_ledger: Any | None = None) -> None:
        self.dag = VerificationDAG()
        self._registered_batches: list[list[str]] = []
        self._artifact_ledger = artifact_ledger

    @property
    def _pending_verification_reads(self) -> set[str]:
        return set(self.dag.pending())

    def register_batch(self, paths: list[str]) -> None:
        """Register a batch of files written together in a single turn.

        When ``mark_read`` is called on any member of a registered batch,
        all siblings in that batch are also promoted to verified state.
        """
        cleaned = [str(p).strip() for p in paths if str(p).strip()]
        if cleaned:
            self._registered_batches.append(cleaned)

    def mark_written(self, path: str, content: str = "") -> None:
        content_hash = self.dag._content_hash(content) if content else ""
        self.dag.record_write(path, content_hash=content_hash)
        if self._artifact_ledger is not None:
            try:
                self._artifact_ledger.record_write(path)
            except Exception:
                pass

    def mark_read(self, path: str) -> None:
        self.dag.record_read(path)
        if self._artifact_ledger is not None:
            try:
                self._artifact_ledger.record_read(path)
            except Exception:
                pass
        # Batch sibling clear: if the read file belongs to a registered batch,
        # verify all remaining siblings so the gate does not stay open.
        _norm = self.dag._norm
        norm_path = _norm(path)
        for batch in list(self._registered_batches):
            batch_norms = [_norm(p) for p in batch]
            if norm_path in batch_norms:
                for sibling in batch:
                    if _norm(sibling) != norm_path:
                        self.dag.record_read(sibling)
                        if self._artifact_ledger is not None:
                            try:
                                self._artifact_ledger.record_read(sibling)
                            except Exception:
                                pass
                self._registered_batches.remove(batch)
                break

    def mark_terminal(self, stdout: str, command: str) -> None:
        self.dag.record_terminal(stdout, command)

    def can_write(self, path: str, content: str = "") -> bool:
        content_hash = self.dag._content_hash(content) if content else ""
        return self.dag.can_write(path, content_hash=content_hash)

    def is_duplicate_content(self, path: str, content: str) -> bool:
        """Return True if writing *content* to *path* would be a true no-op.

        Disk-aware: even when the last tracked write hash matches, the file may
        have been modified outside the tracked write path (e.g. by a
        PYTHON_SANDBOX script). In that case the write is NOT a duplicate
        because applying it would change the on-disk state, so it must be
        allowed. Missing/unreadable files are also treated as non-duplicates.
        """
        content_hash = self.dag._content_hash(content)
        if self.dag._last_content_hash.get(self.dag._norm(path)) != content_hash:
            return False
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as fh:
                disk_content = fh.read()
        except OSError:
            return False
        return self.dag._content_hash(disk_content) == content_hash

    def invalidate_content_hash(self, path: str) -> None:
        """Forget the last written content hash for *path*.

        Called when the file is known to have been modified outside the
        tracked write path (e.g. PYTHON_SANDBOX writes), so future duplicate
        checks do not compare against a stale hash.
        """
        self.dag._last_content_hash.pop(self.dag._norm(path), None)

    def is_pending(self, path: str) -> bool:
        return not self.dag.can_write(path)

    def increment_turn(self) -> None:
        self.dag.increment_turn()

    def auto_clear_stale(self, max_turn_age: int = 5) -> list[str]:
        return self.dag.auto_clear_stale(max_turn_age)

    def save_to_disk(self, path: str) -> bool:
        """Persist gate state to *path* as JSON. Returns True on success."""
        try:
            import json
            os.makedirs(os.path.dirname(path), exist_ok=True)
            payload = {
                "version": 1,
                "current_turn": self.dag._current_turn,
                "nodes": self.dag.snapshot(),
                "batches": list(self._registered_batches),
            }
            with open(path, "w", encoding="utf-8") as f:
                json.dump(payload, f, indent=2, ensure_ascii=False)
            return True
        except Exception as e:
            logging.warning("[verification_gate] save_to_disk failed: %s", e)
            return False

    def load_from_disk(self, path: str) -> bool:
        """Restore gate state from *path*. Returns True if data was loaded."""
        if not os.path.exists(path):
            return False
        try:
            import json
            with open(path, "r", encoding="utf-8") as f:
                payload = json.load(f)
            if payload.get("version") != 1:
                return False
            self.dag._current_turn = payload.get("current_turn", 0)
            self.dag.restore(payload.get("nodes", {}))
            self._registered_batches = [
                list(batch) for batch in payload.get("batches", [])
            ]
            logging.info("[verification_gate] Loaded state from %s", path)
            return True
        except Exception as e:
            logging.warning("[verification_gate] load_from_disk failed: %s", e)
            return False

    def clear(self) -> None:
        self.dag.reset()
        self._registered_batches.clear()


__all__ = [
    "FileNode",
    "FileNodeState",
    "ProofType",
    "VerificationDAG",
    "VerificationEvent",
    "VerificationGateAdapter",
]
