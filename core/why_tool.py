"""Guard tool that requires the AI to justify a tool call before it is executed.

This is intentionally lightweight: the model emits WHY_TOOL with the tool it
plans to call and a human-readable reason. The helper validates that the reason
exists and is substantive. Weak or missing reasons are surfaced as warnings so
the model can self-correct without breaking the workflow.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class WhyResult:
    """Result of a WHY_TOOL validation."""

    ok: bool
    message: str


def validate_reason(tool_call: str, reason: str) -> WhyResult:
    """Validate the reason given for a planned tool call.

    Returns a WhyResult.  ``ok=True`` means the reason is accepted and the
    orchestration pipeline should continue.  ``ok=False`` means the reason is
    missing or too weak; the returned message is shown to the model.
    """
    tool_call = str(tool_call or "").strip()
    reason = str(reason or "").strip()

    if not tool_call:
        return WhyResult(False, "WHY_TOOL requires a tool_call to explain.")
    if not reason:
        return WhyResult(False, f"No reason provided for {tool_call}.")
    if len(reason) < 15:
        return WhyResult(
            False,
            f"Reason for {tool_call} is too short ({len(reason)} chars). Provide a concrete, specific justification.",
        )

    lower = reason.lower()
    vague_starts = (
        "just because",
        "because i said so",
        "i need to do it",
        "to do this",
        "for this",
    )
    if any(lower.startswith(start) for start in vague_starts):
        return WhyResult(
            False,
            f"Reason for {tool_call} is too vague. Explain what the tool will reveal or change.",
        )

    return WhyResult(True, f"Reason for {tool_call} accepted: {reason}")
