"""Deterministic prompt builder with token budgeting and versioned schema.

Design doc reference:
  docs/production-grade-deterministic-architecture.md §4

Guarantee: same workspace state + same history → **bit-identical** system prompt.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class PromptBudget:
    """Fixed token budget allocation for deterministic prompt construction.

    The numbers are calibrated for a 32k context window.  Adjust by creating a
    new frozen instance — never mutate an existing budget in place.
    """

    system_prompt_max: int = 24_000
    chat_history_max: int = 6_000
    todo_list_max: int = 500
    tool_descriptions_max: int = 1_500
    total_max: int = 32_000


# Default budget instance — used when no custom budget is supplied.
DEFAULT_BUDGET = PromptBudget()


@dataclass(frozen=True)
class PromptSchemaVersion:
    """Version identifier for a prompt schema.

    Format: ``major.minor.patch`` (e.g. ``3.3.0``).
    """

    major: int
    minor: int
    patch: int

    def __str__(self) -> str:
        return f"{self.major}.{self.minor}.{self.patch}"


# Current schema version — bump on any material prompt template change.
CURRENT_SCHEMA = PromptSchemaVersion(3, 3, 0)


def _approx_token_count(text: str) -> int:
    """Fast, deterministic token estimate.

    Uses the conservative rule ``len(words) + len(chars)//4``.
    Not exact, but deterministic and good enough for budgeting.
    """
    words = text.split()
    return len(words) + len(text) // 4


def _compress_chat_history(messages: list[dict[str, str]], max_tokens: int) -> list[dict[str, str]]:
    """Deterministically compress chat history to fit ``max_tokens``.

    Compression rules (applied in order, all deterministic):

    1. System/tool messages are **never** dropped.
    2. Score each user/assistant message:
       - Base score = index (recency bias)
       - +10 if message contains <invoke> or <call> tags
       - +5 if message contains <TASK_COMPLETED>
       - +3 if message contains [READ_FILE_RESULT] or [TERMINAL_RESULT]
       - -length_penalty = len(text) // 200
    3. Sort by score descending; keep top messages until budget exhausted.
    4. Always preserve the *most recent* user message and the *most recent*
       assistant message, even if they would be dropped by score.

    Returns a new list; never mutates the input.
    """
    if not messages:
        return []

    # Separate system/tool messages (always kept)
    system_msgs: list[dict[str, str]] = []
    scored: list[tuple[float, int, dict[str, str]]] = []

    for idx, msg in enumerate(messages):
        role = msg.get("role", "")
        content = msg.get("content", "")
        if role in ("system", "tool"):
            system_msgs.append(msg)
            continue

        score = float(idx)
        text = str(content or "").lower()
        if "<invoke" in text or "<call" in text:
            score += 10.0
        if "<task_completed" in text:
            score += 5.0
        if "[read_file_result]" in text or "[terminal_result]" in text:
            score += 3.0
        score -= len(text) // 200
        scored.append((score, idx, msg))

    # Sort by score descending, then by original index ascending (stable)
    scored.sort(key=lambda t: (-t[0], t[1]))

    # Compute system message token cost
    system_text = "\n".join(str(m.get("content", "")) for m in system_msgs)
    system_cost = _approx_token_count(system_text)
    remaining = max(0, max_tokens - system_cost)

    # Keep top-scored messages until budget exhausted
    kept: list[dict[str, str]] = []
    kept_indices: set[int] = set()
    for _score, idx, msg in scored:
        cost = _approx_token_count(str(msg.get("content", "")))
        if cost <= remaining:
            kept.append(msg)
            kept_indices.add(idx)
            remaining -= cost

    # Ensure last user and last assistant are preserved
    last_user: dict[str, str] | None = None
    last_assistant: dict[str, str] | None = None
    for msg in messages:
        role = msg.get("role", "")
        if role == "user":
            last_user = msg
        elif role in ("assistant", "ai"):
            last_assistant = msg

    for msg in (last_user, last_assistant):
        if msg is not None and msg not in kept:
            # Simple linear search; list is small enough
            kept.append(msg)

    # Reconstruct in original order
    result: list[dict[str, str]] = []
    seen_ids: set[int] = set()

    # System messages first
    for msg in system_msgs:
        result.append(msg)
        seen_ids.add(id(msg))

    for msg in messages:
        if msg in kept and id(msg) not in seen_ids:
            result.append(msg)
            seen_ids.add(id(msg))

    # Add any kept messages that weren't in the original order (shouldn't happen)
    for msg in kept:
        if id(msg) not in seen_ids:
            result.append(msg)
            seen_ids.add(id(msg))

    return result


def _truncate_todo_list(todo_text: str, max_tokens: int) -> str:
    """Truncate todo list from the bottom, adding a ``... (N more)`` indicator.

    Deterministic: same text + same limit → same output.
    """
    cost = _approx_token_count(todo_text)
    if cost <= max_tokens:
        return todo_text

    lines = todo_text.splitlines()
    kept_lines: list[str] = []
    kept_cost = 0
    for line in lines:
        line_cost = _approx_token_count(line)
        if kept_cost + line_cost + 3 <= max_tokens:  # +3 for "..." line
            kept_lines.append(line)
            kept_cost += line_cost
        else:
            dropped = len(lines) - len(kept_lines)
            kept_lines.append(f"... ({dropped} more tasks)")
            break

    return "\n".join(kept_lines)


class DeterministicPromptBuilder:
    """Build a deterministic system prompt from versioned templates and budgets.

    Usage::

        builder = DeterministicPromptBuilder(
            template=pm.build_runtime_prompt_content("main_system"),
            budget=PromptBudget(),
        )
        prompt = builder.build(
            workspace_root="/project",
            read_files_list=["a.py", "b.py"],
            todo_list_items=["1. fix bug", "2. add test"],
            tool_descriptions="...",
            chat_history=[{"role": "user", "content": "..."}, ...],
        )

    The ``build()`` method returns a ``str``.  Calling it twice with the same
    arguments yields the same string (determinism guarantee).
    """

    def __init__(
        self,
        template: str,
        budget: PromptBudget = DEFAULT_BUDGET,
        schema_version: PromptSchemaVersion = CURRENT_SCHEMA,
    ) -> None:
        self.template = str(template or "").strip()
        self.budget = budget
        self.schema_version = schema_version

    def build(
        self,
        *,
        workspace_root: str = "",
        read_files_list: list[str] | None = None,
        todo_list_items: list[str] | None = None,
        tool_descriptions: str = "",
        execution_protocols: str = "",
        chat_history: list[dict[str, str]] | None = None,
        extra_slots: dict[str, str] | None = None,
    ) -> str:
        """Render the prompt with all slots filled and budgets enforced.

        All arguments are keyword-only to prevent accidental positional drift.
        """
        # ── Slot values (deterministic ordering via sorted keys) ──────────
        read_files = sorted(str(f) for f in (read_files_list or []))
        read_files_str = "\n".join(f"- {p}" for p in read_files) if read_files else ""

        todo_items = list(todo_list_items or [])
        todo_text = "\n".join(str(t) for t in todo_items)
        todo_text = _truncate_todo_list(todo_text, self.budget.todo_list_max)

        tool_desc = str(tool_descriptions or "")
        if _approx_token_count(tool_desc) > self.budget.tool_descriptions_max:
            tool_desc = tool_desc[: self.budget.tool_descriptions_max * 3]  # rough char cap

        # ── Template substitution ──────────────────────────────────────────
        slots: dict[str, str] = {
            "workspace_root": str(workspace_root),
            "read_files_list": read_files_str,
            "todo_list_items": todo_text,
            "tool_descriptions": tool_desc,
            "execution_protocols": str(execution_protocols or ""),
            "schema_version": str(self.schema_version),
        }
        if extra_slots:
            # Merge deterministic sorted order
            for key in sorted(extra_slots):
                slots.setdefault(key, str(extra_slots[key]))

        # Simple substitution: {key} → value
        prompt = self.template
        for key, value in sorted(slots.items()):
            prompt = prompt.replace(f"{{{key}}}", value)

        # ── Chat history compression ─────────────────────────────────────
        history = list(chat_history or [])
        if history:
            history = _compress_chat_history(history, self.budget.chat_history_max)
            # Prepend history to prompt as a formatted block
            history_block = self._format_history(history)
            prompt = f"{history_block}\n\n{prompt}"

        # ── Final size guard ─────────────────────────────────────────────
        total_cost = _approx_token_count(prompt)
        if total_cost > self.budget.total_max:
            # Harsh fallback: truncate from the end
            excess = total_cost - self.budget.total_max
            char_drop = excess * 3  # rough chars per token
            prompt = prompt[: max(0, len(prompt) - char_drop)]
            prompt = prompt.rsplit("\n", 1)[0]  # cut to last whole line
            prompt += "\n\n[PROMPT_TRUNCATED: exceeded deterministic budget]"

        return prompt

    @staticmethod
    def _format_history(messages: list[dict[str, str]]) -> str:
        """Render a chat history block deterministically."""
        lines: list[str] = []
        for msg in messages:
            role = str(msg.get("role", "unknown")).upper()
            content = str(msg.get("content", "")).strip()
            if content:
                lines.append(f"[{role}]\n{content}")
        return "\n\n".join(lines)

    def snapshot(self) -> dict[str, Any]:
        """Serialisable descriptor of this builder configuration."""
        return {
            "schema_version": str(self.schema_version),
            "budget": {
                "system_prompt_max": self.budget.system_prompt_max,
                "chat_history_max": self.budget.chat_history_max,
                "todo_list_max": self.budget.todo_list_max,
                "tool_descriptions_max": self.budget.tool_descriptions_max,
                "total_max": self.budget.total_max,
            },
        }


__all__ = [
    "CURRENT_SCHEMA",
    "DEFAULT_BUDGET",
    "DeterministicPromptBuilder",
    "PromptBudget",
    "PromptSchemaVersion",
    "_approx_token_count",
    "_compress_chat_history",
    "_truncate_todo_list",
]
