"""Per-turn state for ALL_TASKS_COMPLETED finalization.

Splits what used to be two loosely-coupled duck-typed flags on ``MainWindow``
(``_completion_signal_blocked_remaining_tasks`` and
``_accepted_all_tasks_completed_signal``) into an explicit value object with
named transitions. The enum return type makes the three outcomes of
``_finalize_all_tasks_completed_signal`` self-documenting while still
behaving as a truthy "accepted" value for legacy callers.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Protocol


class FinalizeResult(Enum):
    """Outcome of one call to ``_finalize_all_tasks_completed_signal``."""

    FINALIZED = "finalized"            # This call performed the finalization.
    ALREADY_FINALIZED = "already"      # Turn already finalized; idempotent ack.
    BLOCKED = "blocked"                # Rejected; blockers/remaining tasks.

    def __bool__(self) -> bool:
        # Preserve legacy ``assertTrue(accepted)`` / ``if accepted`` call sites.
        return self is not FinalizeResult.BLOCKED

    @property
    def is_accepted(self) -> bool:
        return self is not FinalizeResult.BLOCKED

    @property
    def is_blocked(self) -> bool:
        return self is FinalizeResult.BLOCKED


@dataclass
class CompletionTurnState:
    """Per-user-turn completion bookkeeping.

    - ``blocked_remaining_tasks`` is a one-shot event consumed by the
      remaining-task followup scheduler on the same response.
    - ``finalized`` is sticky for the whole user turn; it guards against
      duplicate success/stop emissions when both the TaskTracker callback
      and the explicit ``<ALL_TASKS_COMPLETED>`` tag fire.
    - ``completion_announced`` prevents the UI "ALL TASKS COMPLETED" banner
      from being shown when the completion gate is blocked or when the banner
      has already been emitted once for the current turn.
    """

    blocked_remaining_tasks: bool = False
    finalized: bool = False
    completion_announced: bool = False
    blocked_remaining_task_text: str = ""
    blocked_remaining_task_index: int = 0
    blocked_remaining_task_is_verification: bool = False
    blocked_reason: str = ""

    def reset_for_new_user_turn(self) -> None:
        self.finalized = False
        self.completion_announced = False
        self.clear_blocked_state()

    def clear_blocked_state(self) -> None:
        self.blocked_remaining_tasks = False
        self.blocked_remaining_task_text = ""
        self.blocked_remaining_task_index = 0
        self.blocked_remaining_task_is_verification = False
        self.blocked_reason = ""

    def mark_blocked(
        self,
        *,
        remaining_task_text: str = "",
        remaining_task_index: int = 0,
        is_verification_task: bool = False,
        reason: str = "",
    ) -> None:
        self.blocked_remaining_tasks = True
        self.blocked_remaining_task_text = str(remaining_task_text or "")
        try:
            index_value = int(remaining_task_index or 0)
        except (TypeError, ValueError):
            index_value = 0
        self.blocked_remaining_task_index = index_value if index_value > 0 else 0
        self.blocked_remaining_task_is_verification = bool(is_verification_task)
        self.blocked_reason = str(reason or "")

    def mark_finalized(self) -> None:
        self.finalized = True
        self.clear_blocked_state()

    def get_blocked_payload(self) -> dict[str, object]:
        return {
            "remaining_task_text": self.blocked_remaining_task_text,
            "remaining_task_index": self.blocked_remaining_task_index,
            "is_verification_task": self.blocked_remaining_task_is_verification,
            "reason": self.blocked_reason,
        }

    def consume_blocked_signal(self) -> bool:
        """Return True once per one-shot block; resets the flag."""
        if self.blocked_remaining_tasks:
            self.clear_blocked_state()
            return True
        return False


class CompletionStateHost(Protocol):
    """Minimal structural contract for any object that owns completion state.

    Used by followup-scheduler code in mixins to decouple from the concrete
    :class:`ui.main_window.MainWindow` while still expressing the runtime
    dependency explicitly (instead of ``getattr``/``Any`` duck-typing).
    """

    _completion_turn_state: CompletionTurnState
