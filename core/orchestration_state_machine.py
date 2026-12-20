"""
Orchestration State Machine — deterministic state transitions for agent turns.

States:
  idle -> planning -> executing -> verifying -> completing -> idle

Transition rules guarantee that the agent cannot skip required phases
(e.g. mark all tasks completed without verification).

Usage:
    from core.orchestration_state_machine import OrchestrationStateMachine, State
    sm = OrchestrationStateMachine()
    sm.transition(State.PLANNING)
    sm.transition(State.EXECUTING)
    sm.transition(State.VERIFYING)
    sm.transition(State.COMPLETING)
    sm.transition(State.IDLE)
"""

from __future__ import annotations

import enum
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Dict, Set, Tuple


class State(enum.Enum):
    """Orchestration phases."""
    IDLE = "idle"
    PLANNING = "planning"
    EXECUTING = "executing"
    VERIFYING = "verifying"
    COMPLETING = "completing"
    ERROR = "error"


# ── Valid transitions ───────────────────────────────────────────────
# Key: current_state -> {allowed_next_states}
VALID_TRANSITIONS: Dict[State, Set[State]] = {
    State.IDLE: {State.PLANNING, State.ERROR},
    State.PLANNING: {State.EXECUTING, State.IDLE, State.ERROR},
    State.EXECUTING: {State.VERIFYING, State.EXECUTING, State.IDLE, State.ERROR},
    State.VERIFYING: {State.COMPLETING, State.EXECUTING, State.IDLE, State.ERROR},
    State.COMPLETING: {State.IDLE, State.ERROR},
    State.ERROR: {State.IDLE, State.PLANNING},
}

# ── Required observations per transition ─────────────────────────────
# (from_state, to_state) -> required_observation_types
REQUIRED_OBSERVATIONS: Dict[Tuple[State, State], Set[str]] = {
    (State.EXECUTING, State.VERIFYING): {"tool_execution"},
    (State.VERIFYING, State.COMPLETING): {"verification_result"},
}


@dataclass
class OrchestrationState:
    """Pure, serialisable snapshot of orchestration state.

    Can be reconstructed deterministically from a sequence of ``TurnEvent``
    records (see ``replay`` below).
    """

    state: State = State.IDLE
    observations: set[str] = field(default_factory=set)
    turn_count: int = 0
    completed_tasks: int = 0
    verified_files: int = 0
    schema_violations: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "state": self.state.value,
            "observations": sorted(self.observations),
            "turn_count": self.turn_count,
            "completed_tasks": self.completed_tasks,
            "verified_files": self.verified_files,
            "schema_violations": self.schema_violations,
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "OrchestrationState":
        return cls(
            state=State(d.get("state", "idle")),
            observations=set(d.get("observations", [])),
            turn_count=int(d.get("turn_count", 0)),
            completed_tasks=int(d.get("completed_tasks", 0)),
            verified_files=int(d.get("verified_files", 0)),
            schema_violations=int(d.get("schema_violations", 0)),
        )


class StateTransitionError(Exception):
    """Raised when an illegal state transition is requested."""


def replay(
    events: list[Any],
    initial: OrchestrationState | None = None,
) -> OrchestrationState:
    """Reconstruct an ``OrchestrationState`` from a sequence of ``TurnEvent``.

    The function is pure: same events + same initial state → same result.
    """
    state = initial or OrchestrationState()
    for evt in events:
        # Update from event fields
        state.turn_count = max(state.turn_count, getattr(evt, "turn_index", 0) + 1)
        state.completed_tasks += len(getattr(evt, "task_completions", ()))
        state.verified_files += len(getattr(evt, "verification_events", ()))
        # Schema violations tracked in metadata
        meta = getattr(evt, "metadata", {}) or {}
        if meta.get("schema_violation"):
            state.schema_violations += 1
        # State transitions based on event state_after
        after = getattr(evt, "state_after", None)
        if after:
            try:
                state.state = State(after)
            except ValueError:
                pass  # unknown state value — keep current
        # Observations are not reconstructed; they are transient per-turn.
    return state


class OrchestrationStateMachine:
    """Thread-safe orchestration state machine with event gating."""

    def __init__(self) -> None:
        self._state = State.IDLE
        self._history: list[dict[str, Any]] = []
        self._observations: set[str] = set()
        self._lock = threading.RLock()

    # ── Read API ────────────────────────────────────────────────────

    @property
    def state(self) -> State:
        with self._lock:
            return self._state

    def get_history(self) -> list[dict[str, Any]]:
        with self._lock:
            return list(self._history)

    def get_observations(self) -> set[str]:
        with self._lock:
            return set(self._observations)

    def can_transition(self, target: State) -> bool:
        with self._lock:
            return target in VALID_TRANSITIONS.get(self._state, set())

    # ── Write API ───────────────────────────────────────────────────

    def record_observation(self, observation_type: str) -> None:
        """Record that a required observation occurred (e.g. 'tool_execution')."""
        with self._lock:
            self._observations.add(observation_type)

    def reset_observations(self) -> None:
        with self._lock:
            self._observations.clear()

    def transition(
        self,
        target: State,
        force: bool = False,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        """Attempt a state transition.

        Args:
            target: Desired next state.
            force: If True, skip validation (escape hatch).
            metadata: Extra context to store in history.
        """
        with self._lock:
            current = self._state
            if current == target:
                return

            if not force and target not in VALID_TRANSITIONS.get(current, set()):
                raise StateTransitionError(
                    f"Illegal transition: {current.value} -> {target.value}"
                )

            # Check required observations
            if not force:
                req = REQUIRED_OBSERVATIONS.get((current, target), set())
                missing = req - self._observations
                if missing:
                    raise StateTransitionError(
                        f"Transition {current.value} -> {target.value} requires "
                        f"observations {missing}, saw {self._observations}"
                    )

            # Clear observations on phase transitions
            if current != target:
                self._observations.clear()

            entry = {
                "from": current.value,
                "to": target.value,
                "timestamp": time.time(),
                "metadata": metadata or {},
            }
            self._history.append(entry)
            if len(self._history) > 200:
                self._history = self._history[-200:]
            self._state = target

    # ── Event gating helpers ────────────────────────────────────────

    def is_acceptable_event(self, event_type: str) -> bool:
        """Return True if *event_type* is permissible in the current state."""
        with self._lock:
            s = self._state
            if event_type == "todo_list" and s not in {State.IDLE, State.PLANNING}:
                return False
            if event_type == "task_completed" and s not in {
                State.EXECUTING,
                State.VERIFYING,
            }:
                return False
            if event_type == "all_tasks_completed" and s != State.COMPLETING:
                return False
            return True

    def ensure_event_allowed(self, event_type: str) -> None:
        """Raise if *event_type* is not allowed in current state."""
        if not self.is_acceptable_event(event_type):
            raise StateTransitionError(
                f"Event '{event_type}' not allowed in state {self.state.value}"
            )

    def snapshot(self) -> OrchestrationState:
        """Return a deterministic, serialisable copy of current state."""
        with self._lock:
            return OrchestrationState(
                state=self._state,
                observations=set(self._observations),
                turn_count=len(self._history),
            )

    def apply_event(self, event: Any) -> None:
        """Apply a single ``TurnEvent`` to the state machine.

        Idempotent if the same event is applied twice.
        """
        with self._lock:
            after = getattr(event, "state_after", None)
            if after:
                try:
                    target = State(after)
                except ValueError:
                    return
                if self.can_transition(target):
                    self.transition(target, force=False)

    def reset(self) -> None:
        with self._lock:
            self._state = State.IDLE
            self._observations.clear()
            self._history.clear()


__all__ = [
    "OrchestrationState",
    "OrchestrationStateMachine",
    "State",
    "StateTransitionError",
    "replay",
]
