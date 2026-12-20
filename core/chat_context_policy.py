from __future__ import annotations

import logging
from typing import Any


MAX_MESSAGES_HARD_CAP = 120  # Phase 1C: absolute ceiling regardless of context size


def get_chat_history_window_sizes(ctx_tokens: int = 0, fidelity_mode: str = "balanced") -> tuple[int, int]:
    """Scale history windows with larger context profiles instead of hard caps."""
    tokens = max(1024, int(ctx_tokens or 0))
    mode = str(fidelity_mode or "balanced").strip().lower()

    history_cap = 512 if mode == "high_fidelity" else 384
    small_cap = 384 if mode == "high_fidelity" else 256

    history_window = max(2, min(history_cap, int(6 * (tokens / 4096))))
    small_window = max(2, min(small_cap, int(4 * (tokens / 4096))))
    # Phase 1C: enforce absolute message ceiling
    history_window = min(history_window, MAX_MESSAGES_HARD_CAP)
    small_window = min(small_window, MAX_MESSAGES_HARD_CAP)
    return history_window, small_window


def _summarize_system_result(content: str) -> str:
    """Replace large system result messages with a compact summary.

    Covers READ_FILE_RESULT, TERMINAL_RESULT, PYTHON_SANDBOX_RESULT.
    Falls back to generic truncation for any large message.
    """
    if not isinstance(content, str):
        return content
    size_hint = f"{len(content)} chars"
    for prefix in ("[READ_FILE_RESULT]", "[TERMINAL_RESULT]", "[PYTHON_SANDBOX_RESULT]"):
        if prefix in content:
            # Extract first line for context, hard-truncate to avoid single-line bloat
            first_line = content.splitlines()[0] if content else ""
            preview = first_line.replace(prefix, "").strip()
            if len(preview) > 500:
                preview = preview[:500] + "..."
            summarized = f"{prefix} {preview} ({size_hint}) — result verified, omitted for brevity"
            logging.info("[_summarize_system_result] prefix=%s original=%d summarized=%d", prefix, len(content), len(summarized))
            return summarized
    # Phase 2b: Generic fallback for any large message without known prefix
    first_line = content.splitlines()[0] if content else ""
    if len(first_line) > 500:
        first_line = first_line[:500] + "..."
    summarized = f"[LARGE_OUTPUT] {first_line} ({size_hint}) — content omitted for brevity"
    logging.info("[_summarize_system_result] fallback original=%d summarized=%d", len(content), len(summarized))
    return summarized


def trim_chat_history_with_anchor(
    messages: Any, window_size: int, protect_tail: int = 0, turn_index: int = 0
) -> list[dict[str, Any]]:
    """Keep the earliest user request anchored while trimming recent history.

    Phase 3: Messages marked with truncation_protected=True and whose
    protection_expires_turn >= turn_index are injected back into the tail
    so they survive the window cut.
    """
    if not isinstance(messages, list):
        return []

    # Phase 2: Summarize system/assistant tool-output messages only.
    # NEVER summarize raw user messages or creative assistant responses;
    # those are handled by budget truncation in main_window.py.
    _SUMMARIZE_THRESHOLD = 10000  # chars
    _result_prefixes = ("[READ_FILE_RESULT]", "[TERMINAL_RESULT]", "[PYTHON_SANDBOX_RESULT]")
    summarized_all: list[dict[str, Any]] = []
    _summarize_count = 0
    for msg in messages:
        _content = str(msg.get("content") or "")
        _hit = any(p in _content for p in _result_prefixes)
        _is_tool = msg.get("is_tool_output") is True
        _is_sys = str(msg.get("role") or "").strip() == "system"
        if (_hit or _is_tool or _is_sys) and len(_content) > _SUMMARIZE_THRESHOLD:
            _copy = dict(msg) if isinstance(msg, dict) else {"role": str(msg.get("role")), "content": _content}
            _copy["content"] = _summarize_system_result(_content)
            summarized_all.append(_copy)
            _summarize_count += 1
        else:
            summarized_all.append(msg)
    messages = summarized_all
    logging.info("[trim_chat_history_with_anchor] summarized %d/%d tool-output messages above %d chars", _summarize_count, len(messages), _SUMMARIZE_THRESHOLD)

    limit = max(2, int(window_size or 0) + int(protect_tail or 0))
    limit = min(limit, MAX_MESSAGES_HARD_CAP)
    if len(messages) <= limit:
        return list(messages)

    anchor_index = None
    for idx, msg in enumerate(messages):
        if str((msg or {}).get("role") or "").strip() == "user":
            anchor_index = idx
            break

    tail = list(messages[-limit:])

    # Phase 3: Replay protection — collect protected messages outside the tail
    protected: list[Any] = []
    if turn_index and len(messages) > limit:
        for msg in messages[:-limit]:
            if msg.get("truncation_protected") and msg.get("protection_expires_turn", 0) >= turn_index:
                protected.append(msg)

    if anchor_index is None or anchor_index >= len(messages) - limit:
        if protected:
            return protected + tail
        return tail

    # anchor is outside tail: anchor + protected + most-recent tail entries
    result = [messages[anchor_index]]
    result.extend(protected)
    result.extend(tail[-(limit - 1):])
    return result


def get_prompt_budget_chars(budget_type: str, ctx_tokens: int = 0, fidelity_mode: str = "balanced") -> int:
    """Return context-aware character budgets used while building prompt history."""
    tokens = max(1024, int(ctx_tokens or 0))
    mode = str(fidelity_mode or "balanced").strip().lower()
    scale = 1.6 if mode == "high_fidelity" else 1.0

    def _scaled(value: int) -> int:
        return int(max(1, value) * scale)

    if budget_type == "original_request":
        return max(2800, min(_scaled(96000), int(tokens * (3.0 if mode == "high_fidelity" else 2.0))))
    if budget_type == "user_history":
        return max(2200, min(_scaled(20000), int(tokens * (1.6 if mode == "high_fidelity" else 1.0))))
    if budget_type == "assistant_tool_output":
        return max(4000, min(_scaled(36000), int(tokens * (3.0 if mode == "high_fidelity" else 1.8))))
    if budget_type == "assistant_last_turn":
        return max(5000, min(_scaled(60000), int(tokens * (3.2 if mode == "high_fidelity" else 2.4))))
    if budget_type == "assistant_continuation_tail":
        return max(2200, min(_scaled(50000), int(tokens * (1.5 if mode == "high_fidelity" else 1.0))))
    if budget_type == "assistant_history":
        return max(1400, min(_scaled(8000), int(tokens * (0.4 if mode == "high_fidelity" else 0.25))))
    if budget_type == "system_instruction":
        return max(2000, min(_scaled(8000), int(tokens * (0.6 if mode == "high_fidelity" else 0.4))))
    return max(2000, min(_scaled(36000), int(tokens * (1.6 if mode == "high_fidelity" else 1.2))))