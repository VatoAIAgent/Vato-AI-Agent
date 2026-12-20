"""TrioDeadlockCoordinator — event-driven triple-block deadlock detection.

Detects the trio interaction pattern:
  cache-skip replay  →  terminal mechanical block  →  validator "missing file"

When the same three conditions repeat within a short window, the coordinator
injects an escape follow-up so the AI can break out of the retry loop.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from typing import Any, Optional


@dataclass
class _TurnRecord:
    """Lightweight per-turn snapshot used for deadlock pattern detection."""

    turn_index: int
    terminal_blocked: bool = False
    terminal_empty_output_repeat: bool = False
    validator_missing_files: list[str] = field(default_factory=list)
    skipped_cached_reads: list[str] = field(default_factory=list)
    had_read_file: bool = False
    had_terminal_execution: bool = False
    had_write_file: bool = False


class TrioDeadlockCoordinator:
    """Watches the last N turns for the characteristic trio deadlock pattern.

    A deadlock is declared when **all three** of these happen together in
    two or more distinct turns within the observation window:

    1. A terminal command is mechanically blocked (or was an empty-output
       repeat that still failed to unblock the AI).
    2. The validator reports one or more missing files.
    3. At least one READ_FILE was skipped because it was already cached.

    The coordinator does **not** block anything; it only emits a corrective
    system hint when the pattern is detected.
    """

    # How many turns we look back for pattern detection.
    _OBSERVATION_WINDOW = 5
    # Minimum number of turns within the window that must exhibit the pattern.
    _TRIGGER_THRESHOLD = 2

    def __init__(self) -> None:
        self._history: deque[_TurnRecord] = deque(maxlen=self._OBSERVATION_WINDOW)
        self._last_escape_turn: int = 0
        self._consecutive_deadlock_turns: int = 0

    # ── Public API ──────────────────────────────────────────────────

    def record_turn(
        self,
        turn_index: int,
        *,
        terminal_blocked: bool = False,
        terminal_empty_output_repeat: bool = False,
        validator_missing_files: Optional[list[str]] = None,
        skipped_cached_reads: Optional[list[str]] = None,
        had_read_file: bool = False,
        had_terminal_execution: bool = False,
        had_write_file: bool = False,
    ) -> None:
        """Record a turn snapshot. Call once per orchestration turn."""
        rec = _TurnRecord(
            turn_index=turn_index,
            terminal_blocked=terminal_blocked,
            terminal_empty_output_repeat=terminal_empty_output_repeat,
            validator_missing_files=list(validator_missing_files or []),
            skipped_cached_reads=list(skipped_cached_reads or []),
            had_read_file=had_read_file,
            had_terminal_execution=had_terminal_execution,
            had_write_file=had_write_file,
        )
        self._history.append(rec)

    def is_deadlocked(self, current_turn: int) -> bool:
        """Return True if the characteristic trio pattern is active."""
        # Rate-limit: only one escape per 3 turns to avoid spam
        if current_turn - self._last_escape_turn < 3:
            return False

        pattern_hits = 0
        for rec in self._history:
            if self._is_deadlock_turn(rec):
                pattern_hits += 1

        if pattern_hits >= self._TRIGGER_THRESHOLD:
            self._consecutive_deadlock_turns += 1
            return True

        self._consecutive_deadlock_turns = 0
        return False

    def get_escape_hint(self, current_turn: int) -> str:
        """Return a system-level corrective message to break the deadlock.

        The hint instructs the AI to stop retrying the blocked path and
        instead read a modified file so progress can continue.
        """
        self._last_escape_turn = current_turn
        self._consecutive_deadlock_turns = 0

        return (
            "🔄 TRIO DEADLOCK DETECTED: "
            "You are stuck in a loop between cache-skip, terminal block, and validator mismatch.\n"
            "STOP retrying the same verification command.\n"
            "Your next action MUST be: READ_FILE one file you modified, then emit <TASK_COMPLETED>."
        )

    def get_debug_summary(self) -> dict[str, Any]:
        """Return a serialisable summary for /debug dumps."""
        return {
            "observation_window": self._OBSERVATION_WINDOW,
            "trigger_threshold": self._TRIGGER_THRESHOLD,
            "last_escape_turn": self._last_escape_turn,
            "consecutive_deadlock_turns": self._consecutive_deadlock_turns,
            "recent_turn_count": len(self._history),
            "recent_deadlock_turns": [
                rec.turn_index
                for rec in self._history
                if self._is_deadlock_turn(rec)
            ],
        }

    # ── Internal helpers ────────────────────────────────────────────

    def _is_deadlock_turn(self, rec: _TurnRecord) -> bool:
        """A single turn contributes to the deadlock pattern when it shows
        at least one terminal blockage symptom AND a validator mismatch
        AND a cache skip.
        """
        terminal_symptom = rec.terminal_blocked or rec.terminal_empty_output_repeat
        validator_symptom = bool(rec.validator_missing_files)
        cache_symptom = bool(rec.skipped_cached_reads)
        return terminal_symptom and validator_symptom and cache_symptom
