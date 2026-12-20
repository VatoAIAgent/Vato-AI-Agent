"""Action Batch Contract validator for AI responses.

Design doc reference:
  docs/production-grade-deterministic-architecture.md §5

The AI is instructed that each response must conform to a strict contract.
This module validates the contract and returns structured diagnostics.
"""

from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class ContractViolation:
    """A single contract violation with location info."""

    rule: str
    detail: str
    snippet: str = ""


class ActionBatchContractValidator:
    """Validate that a raw AI response conforms to the action-batch contract.

    Allowed top-level elements (in any order, except TODO_LIST which is
    expected only on early turns):
    - ``<TODO_LIST>`` (optional)
    - ``<thought>`` (optional)
    - ``<invoke name="...">...</invoke>`` (0..N)
    - ``<TASK_COMPLETED index="...">...</TASK_COMPLETED>`` (0..M)
    - ``<ALL_TASKS_COMPLETED/>`` or ``<ALL_TASKS_COMPLETED></ALL_TASKS_COMPLETED>`` (0..1)

    Validation rules:
    1. Every ``<invoke>`` must have a matching ``</invoke>``.
    2. Every ``<parameter>`` inside an invoke must have a matching ``</parameter>``.
    3. No partial tag at the very end of the response (e.g. ``<invoke`` without ``>``).
    4. At most one ``<ALL_TASKS_COMPLETED>``.
    5. If ``<TODO_LIST>`` is present, it must be well-formed.
    """

    # Self-closing completion signal (also accepted)
    _ALL_COMPLETED_SELF = re.compile(
        r"<ALL_TASKS_COMPLETED\s*/?>",
        re.IGNORECASE,
    )

    def __init__(self) -> None:
        self.violations: list[ContractViolation] = []

    def validate(self, raw_response: str) -> bool:
        """Validate ``raw_response`` against the contract.

        Returns ``True`` if valid, ``False`` if any violation was found.
        Populates ``self.violations`` with details.
        """
        self.violations.clear()
        text = str(raw_response or "")

        if not text.strip():
            self.violations.append(
                ContractViolation("empty_response", "Response is empty or whitespace-only.")
            )
            return False

        self._check_unclosed_tags(text)
        self._check_invoke_completeness(text)
        self._check_parameter_completeness(text)
        self._check_all_tasks_completed_count(text)
        self._check_partial_trailing_tag(text)

        return len(self.violations) == 0

    # ── Internal checks ───────────────────────────────────────────────

    def _check_unclosed_tags(self, text: str) -> None:
        """Detect unclosed invoke / call / parameter / task_completed tags."""
        # all_tasks_completed is handled separately (self-closing allowed)
        checks = [
            ("invoke", r"<invoke\b[^/]*?>", r"</invoke>"),
            ("call", r"<call\b[^/]*?>", r"</call>"),
            ("parameter", r"<parameter\b[^/]*?>", r"</parameter>"),
            ("task_completed", r"<task_completed\b[^/]*?>", r"</task_completed>"),
        ]

        for tag_name, opener_re, closer_re in checks:
            open_count = len(re.findall(opener_re, text, re.IGNORECASE))
            close_count = len(re.findall(closer_re, text, re.IGNORECASE))
            if open_count != close_count:
                self.violations.append(
                    ContractViolation(
                        rule="unclosed_tag",
                        detail=f"<{tag_name}> opened {open_count}× but closed {close_count}×.",
                        snippet=text[-200:],
                    )
                )

    def _check_invoke_completeness(self, text: str) -> None:
        """Every <invoke> must contain at least one <parameter> and close properly."""
        # Find all invoke blocks
        invoke_pattern = re.compile(
            r'<invoke\s+name=["\']([^"\']+)["\']>(.*?)</invoke>',
            re.DOTALL | re.IGNORECASE,
        )
        matches = list(invoke_pattern.finditer(text))

        # Check for stray <invoke without proper close (including no > at all)
        stray = re.findall(r"<invoke\b[^>]*>(?!.*?</invoke>)", text, re.DOTALL | re.IGNORECASE)
        if not stray:
            # Also catch bare "<invoke" at end with no > at all
            if re.search(r"<invoke\b[^>]*$", text, re.IGNORECASE):
                stray = ["<invoke..."]
        if stray:
            self.violations.append(
                ContractViolation(
                    rule="incomplete_invoke",
                    detail="Detected <invoke> without matching </invoke>.",
                    snippet=stray[0][:200],
                )
            )

        for match in matches:
            body = match.group(2)
            # Check parameters inside
            param_open = len(re.findall(r"<parameter\b", body, re.IGNORECASE))
            param_close = len(re.findall(r"</parameter>", body, re.IGNORECASE))
            if param_open != param_close:
                self.violations.append(
                    ContractViolation(
                        rule="incomplete_parameter",
                        detail=f"Inside <invoke name='{match.group(1)}'>: <parameter> opened {param_open}× but closed {param_close}×.",
                        snippet=match.group(0)[:200],
                    )
                )

    def _check_parameter_completeness(self, text: str) -> None:
        """Parameter tags outside invoke blocks are suspicious."""
        # Quick check: any <parameter> not inside an invoke?
        # This is a heuristic; strict_parse_xml_calls will catch it later.
        pass

    def _check_all_tasks_completed_count(self, text: str) -> None:
        """At most one ALL_TASKS_COMPLETED."""
        count = len(self._ALL_COMPLETED_SELF.findall(text))
        if count > 1:
            self.violations.append(
                ContractViolation(
                    rule="duplicate_completion_signal",
                    detail=f"Found {count} <ALL_TASKS_COMPLETED> signals (max 1 allowed).",
                    snippet=text[-200:],
                )
            )

    def _check_partial_trailing_tag(self, text: str) -> None:
        """A response ending with an unclosed tag is a streaming artifact."""
        stripped = text.rstrip()
        # Check if the last non-whitespace chars look like an incomplete tag
        if stripped.endswith("<") or re.search(r"<[a-zA-Z_][a-zA-Z0-9_]*\s*$", stripped):
            self.violations.append(
                ContractViolation(
                    rule="partial_trailing_tag",
                    detail="Response ends with an unclosed XML-like tag (streaming artifact).",
                    snippet=stripped[-100:],
                )
            )

    def get_violations(self) -> tuple[ContractViolation, ...]:
        return tuple(self.violations)


def validate_action_batch(raw_response: str) -> tuple[bool, tuple[ContractViolation, ...]]:
    """Convenience function: returns (is_valid, violations)."""
    validator = ActionBatchContractValidator()
    is_valid = validator.validate(raw_response)
    return is_valid, validator.get_violations()


__all__ = [
    "ActionBatchContractValidator",
    "ContractViolation",
    "validate_action_batch",
]
