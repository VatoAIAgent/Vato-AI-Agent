"""Semantically-aware terminal output summarizer.

Replaces blunt head+tail truncation with command-type-aware summarization
that preserves failure signals (failed tests, lint errors, build errors)
even when raw output is 10,000+ characters.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import List, Set, Tuple


@dataclass
class TerminalSummary:
    """Structured result from summarization."""

    text: str
    command: str = ""
    exit_code: int | None = None
    was_truncated: bool = False
    failure_signals: List[str] = field(default_factory=list)


class TerminalSummarizer:
    """Summarize terminal output based on command type."""

    MAX_RAW_LENGTH: int = 600

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def summarize(self, command: str, output: str, exit_code: int | None = None) -> TerminalSummary:
        """Return a semantic summary of terminal output.

        Short output (< MAX_RAW_LENGTH) is returned verbatim.
        Long output is summarized according to command type.
        """
        cmd = str(command or "").strip()
        raw = str(output or "").strip()

        if len(raw) <= self.MAX_RAW_LENGTH:
            return TerminalSummary(
                text=raw,
                command=cmd,
                exit_code=exit_code,
                was_truncated=False,
                failure_signals=self._extract_failure_signals(raw),
            )

        # Long output: pick strategy by command type
        if self._is_test_command(cmd):
            summary_text = self._summarize_test_output(raw, exit_code)
        elif self._is_lint_command(cmd):
            summary_text = self._summarize_lint_output(raw, exit_code)
        elif self._is_build_command(cmd):
            summary_text = self._summarize_build_output(raw, exit_code)
        else:
            summary_text = self._generic_summary(raw, exit_code)

        return TerminalSummary(
            text=summary_text,
            command=cmd,
            exit_code=exit_code,
            was_truncated=True,
            failure_signals=self._extract_failure_signals(raw),
        )

    # ------------------------------------------------------------------
    # Command-type detection
    # ------------------------------------------------------------------

    @staticmethod
    def _is_test_command(cmd: str) -> bool:
        tokens = ["pytest", "unittest", "test", "jest", "mocha", "cargo test", "go test", "dotnet test"]
        lowered = cmd.lower()
        return any(token in lowered for token in tokens)

    @staticmethod
    def _is_lint_command(cmd: str) -> bool:
        tokens = ["ruff", "flake8", "pylint", "eslint", "prettier", "black", "mypy", "pyright", "stylelint"]
        lowered = cmd.lower()
        return any(token in lowered for token in tokens)

    @staticmethod
    def _is_build_command(cmd: str) -> bool:
        tokens = ["build", "compile", "webpack", "vite", "tsc", "gcc", "g++", "make", "cmake", "npm run build"]
        lowered = cmd.lower()
        return any(token in lowered for token in tokens)

    # ------------------------------------------------------------------
    # Summarizers by command type
    # ------------------------------------------------------------------

    def _summarize_test_output(self, output: str, exit_code: int | None) -> str:
        """Extract failed test names, assertion messages, and file:line refs."""
        lines: List[str] = [f"[TEST SUMMARY] exit_code={exit_code if exit_code is not None else '?' }"]

        # pytest: "FAILED tests/unit/test_x.py::test_name - message"
        # unittest: "FAIL: test_name (module.Class)"
        # pytest verbose: "path::test FAILED"  AND  "FAILED path::test - msg"
        failed_tests_pytest = re.findall(
            r"^(\S+(?:::\S+)?)\s+FAILED\s*$",
            output,
            re.MULTILINE,
        )
        failed_tests_short = re.findall(
            r"^FAILED\s+(\S+(?:::\S+)?)\s*[-:]?\s*(.*?)$",
            output,
            re.MULTILINE,
        )
        failed_tests = [(name, "") for name in failed_tests_pytest] + failed_tests_short
        # unittest style
        unittest_failures = re.findall(
            r"^FAIL:\s+(\S+)\s*(.*?)$",
            output,
            re.MULTILINE,
        )

        # Error / Exception blocks
        error_blocks = re.findall(
            r"(\w+Error|AssertionError|Exception|\.Error):\s*(.*?)(?=\n{2,}|\Z)",
            output,
            re.DOTALL,
        )

        # File:line references (pytest traceback style)
        file_refs = re.findall(r"(\S+\.py):(\d+)", output)

        if failed_tests:
            lines.append("FAILED TESTS:")
            for test_name, msg in failed_tests[:12]:
                lines.append(f"  - {test_name}: {msg.strip()[:120]}")

        if unittest_failures:
            lines.append("FAILED TESTS:")
            for test_name, msg in unittest_failures[:12]:
                lines.append(f"  - {test_name}: {msg.strip()[:120]}")

        if error_blocks:
            lines.append("ERROR MESSAGES:")
            for err_type, msg in error_blocks[:6]:
                lines.append(f"  {err_type}: {msg.strip()[:200]}")

        if file_refs:
            unique_refs = sorted({(f, l) for f, l in file_refs})[:10]
            lines.append(f"REFERENCES: {', '.join(f'{f}:{l}' for f, l in unique_refs)}")

        # If we found nothing structured, fall back to generic
        if len(lines) == 1:
            lines.append(self._generic_body(output))

        return "\n".join(lines)

    def _summarize_lint_output(self, output: str, exit_code: int | None) -> str:
        """Extract lint rule violations with file:line:col references."""
        lines: List[str] = [f"[LINT SUMMARY] exit_code={exit_code if exit_code is not None else '?' }"]

        # ruff / flake8 / pylint / eslint common patterns
        violations = re.findall(
            r"(\S+\.\w+):(\d+):(?:\d+:)?\s*(.*?)(?=\n|$)",
            output,
        )

        # ruff: "path:line:col RULE message"
        # eslint: "path:line:col error|warn message [rule]"
        # flake8: "path:line:col CODE message"

        if violations:
            seen: Set[Tuple[str, str, str]] = set()
            lines.append("VIOLATIONS:")
            for filepath, lineno, msg in violations[:15]:
                key = (filepath, lineno, msg.strip())
                if key in seen:
                    continue
                seen.add(key)
                lines.append(f"  {filepath}:{lineno}  {msg.strip()[:120]}")
        else:
            # Some linters output plain text (e.g., prettier --check)
            fail_match = re.search(r"(error|warning|failed|problem)s?:\s*(\d+)", output, re.IGNORECASE)
            if fail_match:
                lines.append(f"ISSUES: {fail_match.group(2)} {fail_match.group(1)}(s)")
            else:
                lines.append(self._generic_body(output))

        return "\n".join(lines)

    def _summarize_build_output(self, output: str, exit_code: int | None) -> str:
        """Extract build errors and warnings."""
        lines: List[str] = [f"[BUILD SUMMARY] exit_code={exit_code if exit_code is not None else '?' }"]

        # Compiler error patterns
        errors = re.findall(
            r"(error|Error|ERROR)[\s\[]*(.*?)(?=\n{2,}|\Z)",
            output,
            re.DOTALL,
        )
        # TypeScript / webpack / vite specific
        ts_errors = re.findall(
            r"(TS\d+).*?:\s*(.*?)(?=\n|$)",
            output,
        )
        # File:line references in build output
        file_refs = re.findall(r"(\S+\.(py|js|ts|tsx|jsx|java|cpp|c|h|go|rs)):?(\d+)", output)

        if ts_errors:
            lines.append("TYPE ERRORS:")
            for code, msg in ts_errors[:8]:
                lines.append(f"  {code}: {msg.strip()[:160]}")

        if errors and not ts_errors:
            lines.append("ERRORS:")
            for _, msg in errors[:8]:
                lines.append(f"  {msg.strip()[:160]}")

        if file_refs:
            unique_refs = sorted({(f, l) for f, _, l in file_refs})[:10]
            lines.append(f"REFERENCES: {', '.join(f'{f}:{l}' for f, l in unique_refs)}")

        if len(lines) == 1:
            lines.append(self._generic_body(output))

        return "\n".join(lines)

    def _generic_summary(self, output: str, exit_code: int | None) -> str:
        """Preserve head and tail with a structural midsection when possible."""
        lines: List[str] = [
            f"[TERMINAL SUMMARY] exit_code={exit_code if exit_code is not None else '?' } "
            f"original_length={len(output)} chars",
        ]
        lines.append(self._generic_body(output))
        return "\n".join(lines)

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _generic_body(output: str) -> str:
        """Head + tail + midsection strategy."""
        head = output[:250].strip()
        tail = output[-250:].strip()

        # Try to grab a midsection that looks like an error or failure
        mid_candidates = re.findall(
            r"(?:failed|error|FAIL|exception|traceback).*?(?=\n{2,}|\Z)",
            output,
            re.IGNORECASE | re.DOTALL,
        )
        mids = [c.strip()[:300] for c in mid_candidates[:3]]

        parts: List[str] = []
        if head:
            parts.append(f"--- HEAD ---\n{head}")
        if mids:
            parts.append("--- MID (failure hints) ---\n" + "\n".join(mids))
        if tail:
            parts.append(f"--- TAIL ---\n{tail}")

        return "\n".join(parts) if parts else output[:500]

    @staticmethod
    def _extract_failure_signals(output: str) -> List[str]:
        """Return a list of high-signal keywords indicating failure."""
        signals: List[str] = []
        lowered = output.lower()
        if "fail" in lowered or "failed" in lowered:
            signals.append("fail")
        if "error" in lowered:
            signals.append("error")
        if "assertionerror" in lowered:
            signals.append("assertion")
        if "traceback" in lowered:
            signals.append("traceback")
        if "timeout" in lowered:
            signals.append("timeout")
        if re.search(r"exit_code\s*=\s*[1-9]", output):
            signals.append("nonzero_exit")
        return signals
