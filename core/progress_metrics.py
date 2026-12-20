"""Metric-driven progress guarantee with escalation ladder.

Design doc reference:
  docs/production-grade-deterministic-architecture.md §7
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class TurnMetrics:
    """Metrics produced by a single agent turn."""

    new_verified_files: int = 0
    new_completed_tasks: int = 0
    new_executed_tools: int = 0
    repeated_actions: int = 0
    repeated_reads: int = 0

    def delta(self) -> int:
        """Weighted progress delta.

        Formula::

            verified × 3 + completed × 5 + tools × 1
            − repeated_actions × 2 − repeated_reads × 1
        """
        return (
            self.new_verified_files * 3
            + self.new_completed_tasks * 5
            + self.new_executed_tools * 1
            - self.repeated_actions * 2
            - self.repeated_reads * 1
        )


@dataclass
class ProgressTracker:
    """Tracks turn-by-turn progress and implements the escalation ladder.

    Usage::

        tracker = ProgressTracker()
        for turn_idx, metrics in enumerate(turn_metrics):
            action = tracker.evaluate(turn_idx, metrics, pending_tasks=3)
            if action == "abort":
                raise RuntimeError("Stall detected")
    """

    # History of deltas for ladder evaluation
    _deltas: list[int] = field(default_factory=list)
    _zero_streak: int = 0
    _negative_streak: int = 0

    # Configurable thresholds
    zero_streak_threshold: int = 2
    negative_streak_threshold: int = 3
    max_turns_overhead: int = 5

    def evaluate(
        self,
        turn_index: int,
        metrics: TurnMetrics,
        pending_tasks: int,
    ) -> str:
        """Evaluate a turn and return the recommended action.

        Returns one of:
        - ``"continue"`` — normal operation
        - ``"gentle_followup"`` — delta == 0 for 2 turns
        - ``"recovery"`` — delta < 0 for 2 turns
        - ``"abort"`` — delta < 0 for 3 turns OR exceeded max_turns
        """
        if pending_tasks <= 0:
            self.reset()
            return "continue"

        delta = metrics.delta()
        self._deltas.append(delta)

        # Update streaks
        if delta == 0:
            self._zero_streak += 1
            self._negative_streak = 0
        elif delta < 0:
            self._negative_streak += 1
            self._zero_streak = 0
        else:
            self._zero_streak = 0
            self._negative_streak = 0

        # Check max turns budget
        max_turns = self._max_turns_budget(pending_tasks)
        if turn_index >= max_turns:
            return "abort"

        # Escalation ladder
        if self._negative_streak >= self.negative_streak_threshold:
            return "abort"
        if self._negative_streak >= self.zero_streak_threshold:
            return "recovery"
        if self._zero_streak >= self.zero_streak_threshold:
            return "gentle_followup"

        return "continue"

    def _max_turns_budget(self, pending_tasks: int) -> int:
        """Deterministic budget formula.

        ``max_turns = todo_task_count × 2 + overhead``
        """
        return max(pending_tasks, 0) * 2 + self.max_turns_overhead

    def reset(self) -> None:
        self._deltas.clear()
        self._zero_streak = 0
        self._negative_streak = 0

    def snapshot(self) -> dict[str, Any]:
        return {
            "deltas": list(self._deltas),
            "zero_streak": self._zero_streak,
            "negative_streak": self._negative_streak,
        }


def compute_progress_delta(
    current_metrics: TurnMetrics,
    previous_metrics: TurnMetrics | None = None,
) -> int:
    """Convenience: compute delta for a single turn.

    If ``previous_metrics`` is given, returns the *difference* in deltas
    (useful for comparing consecutive turns).
    """
    current = current_metrics.delta()
    if previous_metrics is None:
        return current
    return current - previous_metrics.delta()


__all__ = [
    "ProgressTracker",
    "TurnMetrics",
    "compute_progress_delta",
]
