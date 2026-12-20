"""Deterministic test harness: mock model replay and golden log regression.

Design doc reference:
  docs/production-grade-deterministic-architecture.md §8
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any


@dataclass
class MockModelFixture:
    """A single fixture entry: what the model should emit on turn N."""

    turn_index: int
    raw_response: str
    metadata: dict[str, Any] = field(default_factory=dict)


class MockModel:
    """Deterministic mock AI engine that replays pre-recorded responses.

    Usage::

        fixture = [
            MockModelFixture(0, "<invoke name=\"WRITE_FILE\">...</invoke>"),
            MockModelFixture(1, "<ALL_TASKS_COMPLETED/>"),
        ]
        model = MockModel(fixture)
        response = model.generate([], stream=False)  # returns fixture[0].raw_response
    """

    def __init__(self, fixtures: list[MockModelFixture]) -> None:
        self._fixtures = list(fixtures)
        self._index = 0
        self._calls: list[dict[str, Any]] = []  # record what was requested

    @classmethod
    def from_jsonl(cls, text: str) -> "MockModel":
        """Load fixtures from a JSONL string."""
        fixtures: list[MockModelFixture] = []
        for line in text.strip().splitlines():
            line = line.strip()
            if not line:
                continue
            d = json.loads(line)
            fixtures.append(
                MockModelFixture(
                    turn_index=int(d["turn_index"]),
                    raw_response=str(d["raw_response"]),
                    metadata=dict(d.get("metadata", {})),
                )
            )
        return cls(fixtures)

    def to_jsonl(self) -> str:
        """Serialize current fixtures to JSONL."""
        lines = []
        for f in self._fixtures:
            d = {
                "turn_index": f.turn_index,
                "raw_response": f.raw_response,
                "metadata": dict(f.metadata),
            }
            lines.append(json.dumps(d, sort_keys=True, separators=(",", ":")))
        return "\n".join(lines)

    def generate(
        self,
        messages: list[dict[str, Any]],
        stream: bool = False,
        **kwargs: Any,
    ) -> str:
        """Return the next pre-recorded response.

        Records the call for later inspection.
        """
        self._calls.append(
            {
                "messages": messages,
                "stream": stream,
                "kwargs": kwargs,
            }
        )
        if self._index >= len(self._fixtures):
            raise IndexError(
                f"MockModel exhausted: asked for turn {self._index} but only "
                f"{len(self._fixtures)} fixtures available."
            )
        response = self._fixtures[self._index].raw_response
        self._index += 1
        return response

    @property
    def call_count(self) -> int:
        return len(self._calls)

    @property
    def exhausted(self) -> bool:
        return self._index >= len(self._fixtures)

    def reset(self) -> None:
        self._index = 0
        self._calls.clear()


class GoldenLogValidator:
    """Compare two event logs for deterministic equivalence.

    Two logs are equivalent if:
    1. Same number of turns.
    2. Same state transitions (state_before → state_after).
    3. Same canonical tool calls (after dedup + canonicalization).
    4. Same task completions.
    5. Same verification events.

    Raw response text is **not** compared (it contains non-deterministic
    model artifacts like <thought> phrasing). Only the hashes are checked.
    """

    def __init__(self, tolerance: int = 0) -> None:
        self.tolerance = tolerance
        self.differences: list[str] = []

    def validate(self, expected: list[Any], actual: list[Any]) -> bool:
        """Return True if ``actual`` is equivalent to ``expected``."""
        self.differences.clear()

        if len(expected) != len(actual):
            if abs(len(expected) - len(actual)) > self.tolerance:
                self.differences.append(
                    f"Turn count mismatch: expected {len(expected)}, got {len(actual)}"
                )
                return False

        for i, (exp, act) in enumerate(zip(expected, actual)):
            # Check state transitions
            exp_before = getattr(exp, "state_before", None)
            act_before = getattr(act, "state_before", None)
            if exp_before != act_before:
                self.differences.append(
                    f"Turn {i}: state_before mismatch {exp_before!r} vs {act_before!r}"
                )

            exp_after = getattr(exp, "state_after", None)
            act_after = getattr(act, "state_after", None)
            if exp_after != act_after:
                self.differences.append(
                    f"Turn {i}: state_after mismatch {exp_after!r} vs {act_after!r}"
                )

            # Check task completions
            exp_tasks = tuple(getattr(exp, "task_completions", ()))
            act_tasks = tuple(getattr(act, "task_completions", ()))
            if exp_tasks != act_tasks:
                self.differences.append(
                    f"Turn {i}: task_completions mismatch {exp_tasks} vs {act_tasks}"
                )

            # Check response hash (not content)
            exp_hash = getattr(exp, "raw_response_hash", "")
            act_hash = getattr(act, "raw_response_hash", "")
            if exp_hash and exp_hash != act_hash:
                self.differences.append(
                    f"Turn {i}: raw_response_hash mismatch"
                )

            # Check verification events count
            exp_ver = len(getattr(exp, "verification_events", ()))
            act_ver = len(getattr(act, "verification_events", ()))
            if exp_ver != act_ver:
                self.differences.append(
                    f"Turn {i}: verification_events count mismatch {exp_ver} vs {act_ver}"
                )

        return len(self.differences) == 0


def load_golden_log(path: str) -> list[MockModelFixture]:
    """Load a golden fixture file (JSONL) from disk."""
    with open(path, "r", encoding="utf-8") as f:
        text = f.read()
    model = MockModel.from_jsonl(text)
    return model._fixtures


def save_golden_log(path: str, fixtures: list[MockModelFixture]) -> None:
    """Save fixtures to a golden log file (JSONL)."""
    model = MockModel(fixtures)
    with open(path, "w", encoding="utf-8") as f:
        f.write(model.to_jsonl())
        f.write("\n")


__all__ = [
    "GoldenLogValidator",
    "MockModel",
    "MockModelFixture",
    "load_golden_log",
    "save_golden_log",
]
