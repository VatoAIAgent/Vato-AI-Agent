"""Validation repair engine: structured test-fail-fix-retest loop.

Replaces the dead `_schedule_validation_repair_followup` stub with a
system-driven repair cycle. The model cannot forget to retest or hallucinate
a passing result.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum, auto
import re
from typing import Any, List, Set


class RepairState(Enum):
    """Finite-state lifecycle for a validation-repair cycle."""

    IDLE = auto()
    VERIFICATION_RUNNING = auto()
    VERIFICATION_FAILED = auto()
    REPAIRING = auto()
    REPAIR_DONE = auto()
    RETEST_RUNNING = auto()
    RETEST_PASSED = auto()
    RETEST_FAILED = auto()
    MAX_RETRIES_EXCEEDED = auto()


@dataclass
class ValidationRepairEngine:
    max_repair_attempts: int = 2
    state: RepairState = RepairState.IDLE
    current_task_index: int = 0
    current_command: str = ""
    failure_log: List[dict[str, Any]] = field(default_factory=list)
    attempts: int = 0

    # ------------------------------------------------------------------
    # Event handlers
    # ------------------------------------------------------------------

    def on_verification_queued(self, command: str, task_index: int) -> None:
        """Called when a TERMINAL command that looks like verification is queued."""
        if self.state == RepairState.REPAIR_DONE:
            self.state = RepairState.RETEST_RUNNING
        else:
            self.state = RepairState.VERIFICATION_RUNNING
        self.current_command = str(command or "").strip()
        self.current_task_index = int(task_index)

    # Keywords that indicate semantic inconsistency even with exit_code 0
    _SEMANTIC_INCONSISTENCY_RE = re.compile(
        r"(contamination|duplicate\s+id|duplicate\s+user|semantic\s+consistency\s+passed\s*=\s*false|"
        r"inconsistency|orphan\s+(post|comment)|invalid\s+reference|stale\s+cache)",
        re.IGNORECASE,
    )

    def _has_semantic_inconsistency(self, summary: str) -> bool:
        """Return True if terminal output reports semantic issues despite clean exit."""
        return bool(self._SEMANTIC_INCONSISTENCY_RE.search(str(summary or "")))

    def on_terminal_result(self, command: str, summary: str, exit_code: int) -> None:
        """Process a terminal result and update state accordingly."""
        has_semantic_issue = self._has_semantic_inconsistency(summary)

        if exit_code == 0 and not has_semantic_issue:
            self.state = RepairState.RETEST_PASSED if self.state == RepairState.RETEST_RUNNING else RepairState.IDLE
            return

        # Failed — or passed exit code but semantic issues detected
        if self.state == RepairState.RETEST_RUNNING:
            self.state = RepairState.RETEST_FAILED
        else:
            self.state = RepairState.VERIFICATION_FAILED

        failure_text = str(summary or "")[:800]
        if has_semantic_issue and exit_code == 0:
            failure_text = (
                f"[SEMANTIC INCONSISTENCY DETECTED despite exit_code=0] {failure_text}"
            )

        self.failure_log.append({
            "attempt": len(self.failure_log) + 1,
            "failure_summary": failure_text,
        })

    # ------------------------------------------------------------------
    # Decision helpers
    # ------------------------------------------------------------------

    def should_schedule_repair(self) -> bool:
        """Return True if we need to ask the model to fix the failure."""
        return self.state in (RepairState.VERIFICATION_FAILED, RepairState.RETEST_FAILED)

    def should_auto_retest(self) -> bool:
        """Return True if the model should run the same verification command again."""
        return self.state == RepairState.REPAIR_DONE and self.attempts < self.max_repair_attempts

    def can_continue(self) -> bool:
        """Return False if max retries exceeded — loop must stop."""
        return self.state != RepairState.MAX_RETRIES_EXCEEDED

    # ------------------------------------------------------------------
    # Prompt builders
    # ------------------------------------------------------------------

    def get_repair_prompt(self, side_effects: dict[str, Any]) -> str:
        """Build a repair followup prompt for the model."""
        if not self.failure_log:
            return ""
        latest = self.failure_log[-1]
        affected: Set[str] = set()
        affected |= set(side_effects.get("files_modified", set()) or set())
        affected |= set(side_effects.get("files_written", set()) or set())
        affected_str = ", ".join(sorted(affected)[-5:]) if affected else "(none recorded)"
        return (
            f"⚠️ VERIFICATION FAILED (attempt {latest['attempt']}/{self.max_repair_attempts})\n"
            f"Command: {self.current_command}\n"
            f"Failure: {latest['failure_summary']}\n"
            f"Recently modified files: {affected_str}\n\n"
            f"Analyze the failure, fix the root cause in the affected files, "
            f"and emit the necessary SEARCH_REPLACE or WRITE_FILE calls. "
            f"Emit <TASK_COMPLETED> only after verification passes."
        )

    def get_retest_prompt(self) -> str:
        """Build a retest followup prompt for the model."""
        return (
            "🔄 RETEST REQUIRED: The previous verification command result is already in chat history. "
            "ABSOLUTELY DO NOT run the same TERMINAL command again — the system will mechanically reject it. "
            "If the previous result showed success, READ_FILE one modified file and emit <TASK_COMPLETED>. "
            "If it showed failure, fix with SEARCH_REPLACE or WRITE_FILE, then verify with a DIFFERENT command. "
            "REPEATING the previous TERMINAL command is forbidden and will be blocked."
        )

    # ------------------------------------------------------------------
    # Action recording
    # ------------------------------------------------------------------

    def record_repair_attempt(self, modified_files: List[str]) -> None:
        """Record that a repair attempt produced file modifications.

        If modified_files is empty, this is a no-op repair and the attempt
        counter is NOT incremented (prevents no-op retry loops), but state
        still advances to REPAIR_DONE so retest can proceed.
        """
        cleaned = [str(f).strip() for f in (modified_files or []) if str(f).strip()]
        if self.failure_log:
            self.failure_log[-1]["fix_files"] = cleaned
        self.state = RepairState.REPAIR_DONE
        if not cleaned:
            return
        self.attempts += 1
        if self.attempts >= self.max_repair_attempts:
            self.state = RepairState.MAX_RETRIES_EXCEEDED

    # ------------------------------------------------------------------
    # Serialization
    # ------------------------------------------------------------------

    def to_dict(self) -> dict[str, Any]:
        return {
            "max_repair_attempts": self.max_repair_attempts,
            "state": self.state.name,
            "current_task_index": self.current_task_index,
            "current_command": self.current_command,
            "failure_log": list(self.failure_log),
            "attempts": self.attempts,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ValidationRepairEngine:
        engine = cls()
        engine.max_repair_attempts = int(data.get("max_repair_attempts", 3) or 3)
        state_name = str(data.get("state", "IDLE")).upper()
        try:
            engine.state = RepairState[state_name]
        except KeyError:
            engine.state = RepairState.IDLE
        engine.current_task_index = int(data.get("current_task_index", 0) or 0)
        engine.current_command = str(data.get("current_command", "") or "")
        engine.failure_log = list(data.get("failure_log", []) or [])
        engine.attempts = int(data.get("attempts", 0) or 0)
        return engine
