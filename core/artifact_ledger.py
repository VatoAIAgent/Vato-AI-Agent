"""Artifact Ledger — deterministic artifact state tracking for task completion.

Tracks every required artifact from MISSING -> WRITTEN -> VERIFIED, driven by
actual tool events (WRITE_FILE, SEARCH_REPLACE, READ_FILE, TERMINAL). Integrates
with ``VerificationDAG`` so verification proofs are authoritative, not guessed.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

from core.task_contract import ArtifactRequirement, TaskContract


class ArtifactState(Enum):
    """Lifecycle of an artifact in the ledger."""

    MISSING = "missing"
    PLANNED = "planned"      # Mentioned in TODO_LIST but not yet written
    WRITTEN = "written"      # WRITE_FILE/SEARCH_REPLACE succeeded
    VERIFIED = "verified"    # Read back or terminal proof observed
    FAILED = "failed"        # Write failed or verification failed


@dataclass
class ArtifactLedgerEvent:
    """Immutable record of a single artifact transition."""

    artifact_path: str
    state: ArtifactState
    turn: int
    proof: str = ""          # e.g. "READ_FILE", "TERMINAL: cat ..."


@dataclass
class ArtifactRecord:
    """Mutable state for one required artifact."""

    requirement: ArtifactRequirement
    state: ArtifactState = ArtifactState.MISSING
    first_seen_turn: int = 0
    last_state_change_turn: int = 0
    event_log: list[ArtifactLedgerEvent] = field(default_factory=list)

    def transition(
        self,
        new_state: ArtifactState,
        turn: int,
        proof: str = "",
    ) -> ArtifactLedgerEvent | None:
        """Attempt a state transition; return event if changed, else None."""
        if self.state == new_state:
            return None
        self.state = new_state
        self.last_state_change_turn = turn
        evt = ArtifactLedgerEvent(
            artifact_path=self.requirement.path,
            state=new_state,
            turn=turn,
            proof=proof,
        )
        self.event_log.append(evt)
        return evt


class ArtifactLedger:
    """Deterministic artifact ledger driven by tool events.

    The ledger is the canonical source of truth for "is the task contract
    satisfied?" It does not guess; it only advances state when the system
    observes a real event.
    """

    def __init__(self, contract: TaskContract | None = None, workspace_root: str | None = None) -> None:
        self.contract = contract or TaskContract(source_request="")
        self._records: dict[str, ArtifactRecord] = {}
        self._current_turn: int = 0
        self.workspace_root = workspace_root
        self._initialize_records()

    def _norm(self, path: str) -> str:
        p = str(path or "").strip()
        if not p:
            return ""
        root = self.workspace_root
        if root:
            try:
                p_abs = os.path.abspath(p)
                root_abs = os.path.abspath(root)
                if p_abs.lower().startswith(root_abs.lower() + os.sep) or p_abs.lower() == root_abs.lower():
                    p = os.path.relpath(p_abs, root_abs)
            except Exception:
                pass
        return os.path.normpath(p).lower().replace("\\", "/")

    def _initialize_records(self) -> None:
        self._records.clear()
        for req in self.contract.artifacts:
            if not req.path:
                continue
            key = self._norm(req.path)
            self._records[key] = ArtifactRecord(
                requirement=req,
                state=ArtifactState.MISSING,
                first_seen_turn=self._current_turn,
            )

    def set_contract(self, contract: TaskContract, workspace_root: str | None = None) -> None:
        """Replace the active contract and re-initialize records.

        Existing records are preserved where the new contract still requires
        the same artifact; missing records are added, and records for artifacts
        no longer required are dropped.
        """
        if workspace_root is not None:
            self.workspace_root = workspace_root
        old_records = dict(self._records)
        self.contract = contract
        self._initialize_records()
        for key, record in self._records.items():
            if key in old_records:
                record.state = old_records[key].state
                record.event_log = list(old_records[key].event_log)
                record.first_seen_turn = old_records[key].first_seen_turn
                record.last_state_change_turn = old_records[key].last_state_change_turn

    def increment_turn(self) -> None:
        """Advance the monotonic turn counter."""
        self._current_turn += 1

    def _lookup_record(self, path: str) -> ArtifactRecord | None:
        """Find the ledger record for *path*, allowing fuzzy subpath matching.

        Contract paths may be stated relative to a subfolder that the compiler
        did not capture (e.g. ``data/messages.json`` when the real file lives at
        ``projects/forum/data/messages.json``).  We match a normalized path if
        it is an exact record key, contains a record key as a final subpath, or
        is itself a final subpath of a record key.  The longest key wins.
        """
        key = self._norm(path)
        if not key:
            return None
        record = self._records.get(key)
        if record is not None:
            return record

        candidates: list[tuple[str, ArtifactRecord]] = []
        for rec_key, rec in self._records.items():
            if not rec_key:
                continue
            if key.endswith(rec_key):
                prefix = key[:-len(rec_key)]
                if prefix == "" or prefix.endswith("/"):
                    candidates.append((rec_key, rec))
                    continue
            if rec_key.endswith(key):
                prefix = rec_key[:-len(key)]
                if prefix == "" or prefix.endswith("/"):
                    candidates.append((rec_key, rec))
                    continue
        if not candidates:
            return None
        # Prefer the longest key for specificity.
        candidates.sort(key=lambda item: len(item[0]), reverse=True)
        return candidates[0][1]

    def record_write(self, path: str, turn: int | None = None) -> None:
        """Record a WRITE_FILE or successful SEARCH_REPLACE on *path*."""
        record = self._lookup_record(path)
        if record is None:
            # Optional: track writes that are not in the contract as untracked
            # events, but do not create required records for them.
            return
        record.transition(
            ArtifactState.WRITTEN,
            turn if turn is not None else self._current_turn,
            proof="WRITE_FILE",
        )

    def record_search_replace(self, path: str, turn: int | None = None) -> None:
        """Record a SEARCH_REPLACE that actually changed *path*."""
        record = self._lookup_record(path)
        if record is None:
            return
        record.transition(
            ArtifactState.WRITTEN,
            turn if turn is not None else self._current_turn,
            proof="SEARCH_REPLACE",
        )

    def record_sandbox_writes(self, paths: list[str], turn: int | None = None) -> list[str]:
        """Record file paths written by a PYTHON_SANDBOX script.

        Only paths that match a required contract record are promoted to WRITTEN.
        Returns the list of paths that were actually recorded.
        """
        recorded: list[str] = []
        turn_value = turn if turn is not None else self._current_turn
        for raw_path in paths:
            record = self._lookup_record(raw_path)
            if record is None:
                continue
            if record.state in (ArtifactState.MISSING, ArtifactState.PLANNED):
                record.transition(ArtifactState.WRITTEN, turn_value, proof="PYTHON_SANDBOX")
                recorded.append(record.requirement.path)
            elif record.state == ArtifactState.WRITTEN:
                recorded.append(record.requirement.path)
        return recorded

    def record_read(self, path: str, turn: int | None = None) -> None:
        """Record a READ_FILE as verification proof for written artifacts."""
        record = self._lookup_record(path)
        if record is None:
            return
        if record.state in (ArtifactState.WRITTEN, ArtifactState.VERIFIED):
            record.transition(
                ArtifactState.VERIFIED,
                turn if turn is not None else self._current_turn,
                proof="READ_FILE",
            )

    def record_terminal(
        self,
        path: str,
        command: str,
        stdout: str,
        turn: int | None = None,
    ) -> None:
        """Record a TERMINAL command that proves *path* exists or is valid."""
        record = self._lookup_record(path)
        if record is None:
            return
        # Conservative: only promote to VERIFIED if the file was already
        # written or if the command strongly references the path.
        record_key = self._norm(record.requirement.path)
        basename = os.path.basename(record_key)
        text = str(stdout or "").lower()
        cmd = str(command or "").lower()
        strongly_proves = (
            basename in text
            or basename in cmd
            or record_key in text
            or record_key in cmd
        )
        if record.state == ArtifactState.WRITTEN or strongly_proves:
            record.transition(
                ArtifactState.VERIFIED,
                turn if turn is not None else self._current_turn,
                proof=f"TERMINAL: {command}",
            )

    # PowerShell/cmd patterns that create or overwrite files from a terminal command.
    _TERMINAL_WRITE_PATTERNS = [
        re.compile(
            r'(?:Set-Content|sc)\s+(?:(?:-Path|-LiteralPath)\s+)?["\']?([^"\s>]+?\.[^"\s>]+?)["\']?(?=\s|$|-)',
            re.IGNORECASE,
        ),
        re.compile(
            r'(?:Out-File|of)\s+(?:(?:-FilePath|-LiteralPath)\s+)?["\']?([^"\s>]+?\.[^"\s>]+?)["\']?(?=\s|$|-)',
            re.IGNORECASE,
        ),
        re.compile(
            r'(?:New-Item|ni)\s+(?:(?:-Path|-LiteralPath)\s+)?["\']?([^"\s>]+?\.[^"\s>]+?)["\']?\s+(?:-ItemType\s+)?(?:File|f)(?=\s|$|-)',
            re.IGNORECASE,
        ),
        re.compile(
            r'[>]{1,2}\s*(["\']?)([^"\s>]+?\.[^"\s>]+)\1',
            re.IGNORECASE,
        ),
    ]

    def record_terminal_command(
        self,
        command: str,
        stdout: str = "",
        turn: int | None = None,
    ) -> list[str]:
        """Parse a terminal command for file-write patterns and record them.

        Returns the list of paths that were promoted to WRITTEN.
        """
        written: list[str] = []
        cmd = str(command or "")
        for pattern in self._TERMINAL_WRITE_PATTERNS:
            for match in pattern.finditer(cmd):
                path = match.group(1) if len(match.groups()) == 1 else match.group(2)
                path = str(path or "").strip().strip('"').strip("'")
                if not path:
                    continue
                record = self._lookup_record(path)
                if record is not None and record.state == ArtifactState.MISSING:
                    record.transition(
                        ArtifactState.WRITTEN,
                        turn if turn is not None else self._current_turn,
                        proof="WRITE_FILE",
                    )
                    written.append(record.requirement.path)
        # Also verify already-written artifacts referenced in command/output.
        self.scan_terminal(command, stdout, turn=turn)
        return written

    def scan_terminal(self, command: str, stdout: str, turn: int | None = None) -> list[str]:
        """Scan terminal output for all written artifacts and verify them.

        Returns the list of paths that were promoted to VERIFIED.
        """
        verified: list[str] = []
        text = str(stdout or "").lower()
        cmd = str(command or "").lower()
        for key, record in self._records.items():
            if record.state != ArtifactState.WRITTEN:
                continue
            basename = os.path.basename(key)
            strongly_proves = (
                basename in text
                or basename in cmd
                or key in text
                or key in cmd
            )
            if strongly_proves:
                record.transition(
                    ArtifactState.VERIFIED,
                    turn if turn is not None else self._current_turn,
                    proof=f"TERMINAL: {command}",
                )
                verified.append(record.requirement.path)
        return verified

    def record_planned(self, path: str, turn: int | None = None) -> None:
        """Record that the model mentioned *path* in a TODO_LIST/plan."""
        record = self._lookup_record(path)
        if record is None:
            return
        if record.state == ArtifactState.MISSING:
            record.transition(
                ArtifactState.PLANNED,
                turn if turn is not None else self._current_turn,
                proof="TODO_LIST",
            )

    def record_failed(self, path: str, reason: str, turn: int | None = None) -> None:
        """Record that work on *path* failed."""
        record = self._lookup_record(path)
        if record is None:
            return
        record.transition(
            ArtifactState.FAILED,
            turn if turn is not None else self._current_turn,
            proof=f"FAILED: {reason}",
        )

    def missing_required(self) -> list[ArtifactRequirement]:
        """Return required artifacts that are still missing or planned."""
        return [
            record.requirement
            for record in self._records.values()
            if record.requirement.required
            and record.state in (ArtifactState.MISSING, ArtifactState.PLANNED)
        ]

    def unverified_required(self) -> list[ArtifactRequirement]:
        """Return required artifacts that are written but not verified."""
        return [
            record.requirement
            for record in self._records.values()
            if record.requirement.required
            and record.state == ArtifactState.WRITTEN
        ]

    def failed_required(self) -> list[ArtifactRequirement]:
        """Return required artifacts that are in FAILED state."""
        return [
            record.requirement
            for record in self._records.values()
            if record.requirement.required
            and record.state == ArtifactState.FAILED
        ]

    def is_contract_satisfied(self) -> tuple[bool, list[str]]:
        """Return (satisfied, reasons).

        reasons is empty when satisfied; otherwise it lists the blockers.

        As a defensive fallback, artifacts that are still MISSING or PLANNED but
        actually exist on disk (relative to workspace_root) are promoted to WRITTEN
        or VERIFIED depending on whether the contract accepts read verification.
        """
        if not self.contract.artifacts:
            return True, []

        # Promote missing/planned artifacts that already exist on disk.
        self._promote_existing_files_on_disk()

        missing = [r.path for r in self.missing_required() if r.path]
        unverified = [r.path for r in self.unverified_required() if r.path]
        failed = [r.path for r in self.failed_required() if r.path]

        reasons: list[str] = []
        if missing:
            reasons.append(f"Missing required artifacts: {', '.join(missing)}")
        if unverified:
            reasons.append(f"Written but not verified: {', '.join(unverified)}")
        if failed:
            reasons.append(f"Failed artifacts: {', '.join(failed)}")

        return not reasons, reasons

    def _promote_existing_files_on_disk(self) -> None:
        """Promote MISSING/PLANNED artifacts to WRITTEN/VERIFIED if they exist.

        This is a defensive fallback for tools that write files without notifying
        the ledger (e.g. PYTHON_SANDBOX before this fix, or future tools).
        """
        if not self.workspace_root:
            return
        for _key, record in self._records.items():
            if record.state not in (ArtifactState.MISSING, ArtifactState.PLANNED):
                continue
            path = record.requirement.path
            if not path:
                continue
            candidate = os.path.join(self.workspace_root, path)
            try:
                if record.requirement.artifact_type == "directory":
                    exists = os.path.isdir(candidate)
                else:
                    exists = os.path.exists(candidate)
                if not exists:
                    continue
            except Exception:
                continue
            accepts_read = "read" in record.requirement.accepted_verifications
            new_state = ArtifactState.VERIFIED if accepts_read else ArtifactState.WRITTEN
            record.transition(
                new_state,
                self._current_turn,
                proof="FALLBACK: filesystem exists",
            )

    def to_dict(self) -> dict[str, Any]:
        """Serialize the ledger for persistence / debug dumps."""
        return {
            "current_turn": self._current_turn,
            "contract": self.contract.to_dict(),
            "records": {
                key: {
                    "path": record.requirement.path,
                    "artifact_type": record.requirement.artifact_type,
                    "state": record.state.value,
                    "first_seen_turn": record.first_seen_turn,
                    "last_state_change_turn": record.last_state_change_turn,
                    "event_log": [
                        {
                            "artifact_path": e.artifact_path,
                            "state": e.state.value,
                            "turn": e.turn,
                            "proof": e.proof,
                        }
                        for e in record.event_log
                    ],
                }
                for key, record in sorted(self._records.items())
            },
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ArtifactLedger":
        """Deserialize a ledger from a dict."""
        contract = TaskContract.from_dict(data.get("contract") or {})
        ledger = cls(contract)
        ledger._current_turn = int(data.get("current_turn", 0) or 0)
        for key, record_data in (data.get("records") or {}).items():
            record = ledger._records.get(key)
            if record is None:
                continue
            try:
                record.state = ArtifactState(str(record_data.get("state", "missing")))
            except ValueError:
                record.state = ArtifactState.MISSING
            record.first_seen_turn = int(record_data.get("first_seen_turn", 0) or 0)
            record.last_state_change_turn = int(record_data.get("last_state_change_turn", 0) or 0)
            record.event_log = [
                ArtifactLedgerEvent(
                    artifact_path=str(e.get("artifact_path", "")),
                    state=ArtifactState(str(e.get("state", "missing"))),
                    turn=int(e.get("turn", 0) or 0),
                    proof=str(e.get("proof", "")),
                )
                for e in (record_data.get("event_log") or [])
            ]
        return ledger


__all__ = [
    "ArtifactLedger",
    "ArtifactLedgerEvent",
    "ArtifactRecord",
    "ArtifactState",
]
