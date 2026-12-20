"""Batch-mode policy: deterministic preference between streaming and synchronous.

Design doc reference:
  docs/production-grade-deterministic-architecture.md §5

When batch mode is preferred, the caller should set ``stream=False`` so the
model emits its *entire* response as one payload.  This avoids token-boundary
artifacts that break real-time XML parsing.
"""

from __future__ import annotations


class BatchModePolicy:
    """Deterministic rules for choosing batch (sync) over streaming.

    Rules (evaluated in order; first True wins):

    1. **Tool-heavy previous turn:** If the last turn contained ≥1 tool call,
       the next response is likely structured XML → prefer batch.
    2. **Multi-task pending:** If ≥3 tasks are pending → likely multi-step
       batch → prefer batch.
    3. **Recent schema failures:** If the model produced malformed XML in
       the last 2 turns → streaming is risky → prefer batch.
    4. **Safe fallback:** Otherwise allow streaming (default).

    All inputs are plain scalars / lists so the decision is reproducible.
    """

    def __init__(self, schema_failure_threshold: int = 2, pending_task_threshold: int = 3) -> None:
        self.schema_failure_threshold = schema_failure_threshold
        self.pending_task_threshold = pending_task_threshold

    def should_use_batch(
        self,
        *,
        last_turn_tool_count: int = 0,
        pending_task_count: int = 0,
        recent_schema_failures: int = 0,
    ) -> bool:
        """Return ``True`` if batch (sync) mode is preferred.

        All arguments are keyword-only to prevent positional drift.
        """
        if last_turn_tool_count > 0:
            return True
        if pending_task_count >= self.pending_task_threshold:
            return True
        if recent_schema_failures >= self.schema_failure_threshold:
            return True
        return False

    def decide_stream_flag(
        self,
        *,
        user_requested_stream: bool | None = None,
        last_turn_tool_count: int = 0,
        pending_task_count: int = 0,
        recent_schema_failures: int = 0,
    ) -> bool:
        """Return the final ``stream`` boolean for the AI engine.

        Priority:
        1. If user explicitly requested ``stream=False`` → respect it.
        2. If user explicitly requested ``stream=True`` AND policy says batch
           → log a warning but respect user override (they may be debugging).
        3. Otherwise apply ``should_use_batch``.
        """
        prefer_batch = self.should_use_batch(
            last_turn_tool_count=last_turn_tool_count,
            pending_task_count=pending_task_count,
            recent_schema_failures=recent_schema_failures,
        )

        if user_requested_stream is False:
            return False
        if user_requested_stream is True and prefer_batch:
            # User override: still stream, but this is logged as a override
            return True
        # Default: policy decides
        return not prefer_batch


# Module-level singleton for convenience.
_default_policy = BatchModePolicy()


def should_use_batch(
    last_turn_tool_count: int = 0,
    pending_task_count: int = 0,
    recent_schema_failures: int = 0,
) -> bool:
    """Convenience wrapper around the default policy."""
    return _default_policy.should_use_batch(
        last_turn_tool_count=last_turn_tool_count,
        pending_task_count=pending_task_count,
        recent_schema_failures=recent_schema_failures,
    )


def decide_stream_flag(
    user_requested_stream: bool | None = None,
    last_turn_tool_count: int = 0,
    pending_task_count: int = 0,
    recent_schema_failures: int = 0,
) -> bool:
    """Convenience wrapper around the default policy."""
    return _default_policy.decide_stream_flag(
        user_requested_stream=user_requested_stream,
        last_turn_tool_count=last_turn_tool_count,
        pending_task_count=pending_task_count,
        recent_schema_failures=recent_schema_failures,
    )


__all__ = [
    "BatchModePolicy",
    "decide_stream_flag",
    "should_use_batch",
]
