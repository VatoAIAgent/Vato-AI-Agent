"""Adaptive orchestration — self-regulating prompt strategy based on turn quality.

The system learns from its own failures and adjusts guidance style,
tool preference, and retry aggressiveness dynamically.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, List, Optional


@dataclass
class AdaptiveOrchestrator:
    """Running window of last N turns with prompt-adjustment policy."""

    window_size: int = 20
    no_progress_streak: int = 0
    search_replace_miss_rate: float = 0.0
    verification_fail_rate: float = 0.0
    average_turns_per_task: float = 0.0
    _history: List[dict[str, Any]] = field(default_factory=list)

    def update(self, metrics: dict[str, Any]) -> None:
        """Ingest a single turn's quality metrics."""
        self._history.append(dict(metrics))
        if len(self._history) > self.window_size:
            self._history = self._history[-self.window_size:]

        self.no_progress_streak = metrics.get("consecutive_no_progress", 0)

        sr_attempts = sum(h.get("search_replace_attempts", 0) for h in self._history)
        sr_misses = sum(h.get("search_replace_misses", 0) for h in self._history)
        if sr_attempts > 0:
            self.search_replace_miss_rate = sr_misses / sr_attempts
        else:
            self.search_replace_miss_rate = 0.0

        ver_attempts = sum(h.get("verification_attempts", 0) for h in self._history)
        ver_fails = sum(h.get("verification_failures", 0) for h in self._history)
        if ver_attempts > 0:
            self.verification_fail_rate = ver_fails / ver_attempts
        else:
            self.verification_fail_rate = 0.0

    def get_prompt_adjustments(self) -> dict[str, Any]:
        """Return adjustment flags based on recent performance."""
        adjustments: dict[str, Any] = {}
        if self.no_progress_streak >= 5:
            adjustments["guidance_style"] = "step_by_step"
            adjustments["enable_exact_anchor_hints"] = True
        if self.search_replace_miss_rate > 0.5:
            adjustments["preferred_edit_tool"] = "WRITE_FILE"
            adjustments["warn_about_long_anchors"] = True
        if self.verification_fail_rate > 0.3:
            adjustments["repair_focus"] = "root_cause_first"
            adjustments["require_read_before_repair"] = True
        return adjustments

    def get_adjustment_text(self) -> str:
        """Human-readable adjustment guidance for followup prompts."""
        adj = self.get_prompt_adjustments()
        if not adj:
            return ""
        parts: List[str] = []
        if adj.get("guidance_style") == "step_by_step":
            parts.append(
                "Break this task into 3 explicit steps before acting. "
                "State each step clearly, then execute them one at a time."
            )
        if adj.get("preferred_edit_tool") == "WRITE_FILE":
            parts.append(
                "Your recent SEARCH_REPLACE attempts have missed anchors. "
                "For this task, prefer WRITE_FILE for files under 200 lines "
                "or when the exact anchor is uncertain."
            )
        if adj.get("repair_focus") == "root_cause_first":
            parts.append(
                "Your previous fix did not resolve the error. "
                "Before editing again, READ_FILE the full error context and "
                "trace the call stack to find the true root cause."
            )
        return "\n".join(parts)

    def to_dict(self) -> dict[str, Any]:
        return {
            "window_size": self.window_size,
            "no_progress_streak": self.no_progress_streak,
            "search_replace_miss_rate": self.search_replace_miss_rate,
            "verification_fail_rate": self.verification_fail_rate,
            "average_turns_per_task": self.average_turns_per_task,
        }


class FailurePatternRecognizer:
    """Semantic failure pattern detection beyond simple loop counting."""

    PATTERNS = {
        "analysis_paralysis": {
            "signals": ["3+ consecutive READ_FILE", "0 edits", "0 writes"],
            "recovery": "force_edit_mode",
        },
        "incomplete_fix": {
            "signals": ["edit done", "same test still fails", "same error pattern"],
            "recovery": "deepen_root_cause_analysis",
        },
        "stuck_on_same_error": {
            "signals": ["same error_type x3+", "same file:line", "different fix attempts"],
            "recovery": "escalate_to_user",
        },
        "hallucinated_completion": {
            "signals": [
                "TASK_COMPLETED emitted",
                "required phase not reached",
                "no side effects",
            ],
            "recovery": "revoke_completion_and_requeue",
        },
    }

    def detect(
        self,
        turn_memory: Any,  # core.turn_memory.TurnMemory
        consecutive_stall_turns: int = 0,
    ) -> Optional[str]:
        """Return pattern name if a known failure pattern is detected."""
        try:
            # analysis_paralysis: lots of reads, no writes
            read_count = sum(len(v) for v in turn_memory.files_read.values())
            write_count = sum(len(v) for v in turn_memory.files_written.values())
            if read_count > 8 and write_count == 0:
                return "analysis_paralysis"

            # stuck_on_same_error
            recurring = turn_memory.query_recurring_errors(threshold=3)
            if recurring:
                return "stuck_on_same_error"

            # incomplete_fix
            recurring_light = turn_memory.query_recurring_errors(threshold=2)
            last_test = turn_memory.get_last_test()
            if recurring_light and last_test is not None and not last_test.passed:
                return "incomplete_fix"

            # hallucinated_completion: no progress for many turns but task marked done
            if consecutive_stall_turns >= 7 and write_count == 0:
                return "hallucinated_completion"
        except Exception:
            pass
        return None

    def get_recovery_prompt(self, pattern: str) -> str:
        """Return recovery guidance for a detected pattern."""
        mapping = {
            "analysis_paralysis": (
                "You have read enough files. Now apply the smallest edit that addresses "
                "the task. Do NOT read another file."
            ),
            "incomplete_fix": (
                "Your previous fix did not resolve the error. Before editing again, "
                "READ_FILE the full error context and trace the call stack to find "
                "the true root cause."
            ),
            "stuck_on_same_error": (
                "Stuck on the same error 3+ times. Step back and reconsider the "
                "approach. Ask the user for guidance if the root cause is unclear."
            ),
            "hallucinated_completion": (
                "Task was marked completed but no file changes were made. Re-evaluate "
                "the task requirements and apply the necessary edits."
            ),
        }
        return mapping.get(pattern, "")
