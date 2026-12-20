"""Immutable event-sourced store for deterministic state reconstruction.

Design doc reference:
  docs/production-grade-deterministic-architecture.md §3

Every agent turn produces one ``TurnEvent``.  Events are append-only and
can be replayed to reconstruct the exact orchestration state.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class TurnEvent:
    """Immutable record of a single agent turn.

    Fields are deliberately plain (``str``, ``int``, ``list[dict]``) so the
    event serialises to JSON without custom encoders.
    """

    turn_index: int
    timestamp: float
    raw_response_hash: str          # SHA256 of raw AI output
    parsed_tools: tuple[dict[str, Any], ...]  # canonical tool calls
    state_before: str               # State.value before turn
    state_after: str                # State.value after turn
    execution_results: tuple[dict[str, Any], ...] = ()
    task_completions: tuple[int, ...] = ()
    verification_events: tuple[dict[str, Any], ...] = ()
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """Deterministic JSON-compatible dict representation."""
        return {
            "turn_index": self.turn_index,
            "timestamp": self.timestamp,
            "raw_response_hash": self.raw_response_hash,
            "parsed_tools": list(self.parsed_tools),
            "state_before": self.state_before,
            "state_after": self.state_after,
            "execution_results": list(self.execution_results),
            "task_completions": list(self.task_completions),
            "verification_events": list(self.verification_events),
            "metadata": dict(self.metadata),
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "TurnEvent":
        return cls(
            turn_index=int(d["turn_index"]),
            timestamp=float(d["timestamp"]),
            raw_response_hash=str(d["raw_response_hash"]),
            parsed_tools=tuple(dict(p) for p in d.get("parsed_tools", [])),
            state_before=str(d["state_before"]),
            state_after=str(d["state_after"]),
            execution_results=tuple(d.get("execution_results", [])),
            task_completions=tuple(d.get("task_completions", [])),
            verification_events=tuple(d.get("verification_events", [])),
            metadata=dict(d.get("metadata", {})),
        )


class EventStore:
    """Append-only in-memory store with optional JSONL persistence.

    Thread-safe by design: all mutations happen under the GIL via list
    append (atomic in CPython) and we return copies for reads.
    """

    def __init__(self, max_events: int = 10_000) -> None:
        self._events: list[TurnEvent] = []
        self._max_events = max_events

    # ── Write API ───────────────────────────────────────────────────

    def append(self, event: TurnEvent) -> None:
        """Append an event.  Drops oldest if over ``max_events``."""
        self._events.append(event)
        if len(self._events) > self._max_events:
            self._events = self._events[-self._max_events :]

    def clear(self) -> None:
        self._events.clear()

    # ── Read API ────────────────────────────────────────────────────

    def get_events(self) -> list[TurnEvent]:
        """Return a shallow copy of all events."""
        return list(self._events)

    def __len__(self) -> int:
        return len(self._events)

    @property
    def last(self) -> TurnEvent | None:
        return self._events[-1] if self._events else None

    # ── Deterministic snapshot ──────────────────────────────────────

    def snapshot_hash(self) -> str:
        """SHA256 over the serialised event stream.

        Two stores with identical event sequences produce the same hash.
        """
        payload = json.dumps(
            [e.to_dict() for e in self._events],
            sort_keys=True,
            separators=(",", ":"),
        )
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()

    # ── Persistence ─────────────────────────────────────────────────

    def to_jsonl(self) -> str:
        """Return a JSONL string (one JSON object per line)."""
        lines = [json.dumps(e.to_dict(), sort_keys=True, separators=(",", ":")) for e in self._events]
        return "\n".join(lines)

    @classmethod
    def from_jsonl(cls, text: str, max_events: int = 10_000) -> "EventStore":
        store = cls(max_events=max_events)
        for line in text.strip().splitlines():
            line = line.strip()
            if not line:
                continue
            d = json.loads(line)
            store.append(TurnEvent.from_dict(d))
        return store


def compute_response_hash(raw_response: str) -> str:
    """Deterministic SHA256 of raw AI output."""
    return hashlib.sha256(raw_response.encode("utf-8")).hexdigest()


__all__ = [
    "EventStore",
    "TurnEvent",
    "compute_response_hash",
]
