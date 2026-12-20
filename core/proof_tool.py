"""Proof tool: execute a verification command and evaluate its result.

PROOF_TOOL is a thin wrapper around a shell/command execution that frames the
command as an explicit proof step.  The model supplies a command and an
optional expectation (e.g. ``exit_code_zero`` or ``output_contains:success``).
The result is returned to the model so it can decide whether to proceed to
<TASK_COMPLETED> or fix remaining problems.
"""

from __future__ import annotations

import os
import subprocess
from dataclasses import dataclass


@dataclass
class ProofResult:
    """Result of a PROOF_TOOL verification command."""

    success: bool
    command: str
    exit_code: int | None
    stdout: str
    stderr: str
    output: str
    expectation: str
    message: str


def _evaluate_output(output: str, expectation: str) -> bool:
    """Evaluate whether *output* satisfies *expectation*."""
    if expectation == "exit_code_zero":
        return True  # exit code is checked separately
    if expectation.startswith("output_contains:"):
        needle = expectation.split(":", 1)[1]
        return needle in output
    if expectation.startswith("output_not_contains:"):
        needle = expectation.split(":", 1)[1]
        return needle not in output
    return True


def run_proof(
    command: str,
    expectation: str = "exit_code_zero",
    cwd: str | None = None,
    timeout: float = 60.0,
) -> ProofResult:
    """Run a proof command and return a structured result.

    Args:
        command: The shell command to execute.
        expectation: How to interpret success. Defaults to ``exit_code_zero``.
            Also supports ``output_contains:<text>`` and ``output_not_contains:<text>``.
        cwd: Working directory for the command.  Defaults to the current process directory.
        timeout: Maximum seconds to wait for the command.
    """
    command = str(command or "").strip()
    expectation = str(expectation or "exit_code_zero").strip()
    if not command:
        return ProofResult(
            success=False,
            command=command,
            exit_code=None,
            stdout="",
            stderr="",
            output="",
            expectation=expectation,
            message="PROOF_TOOL requires a non-empty command.",
        )

    try:
        result = subprocess.run(
            command,
            shell=True,
            cwd=cwd if cwd and os.path.isdir(cwd) else None,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        return ProofResult(
            success=False,
            command=command,
            exit_code=None,
            stdout="",
            stderr="",
            output="",
            expectation=expectation,
            message=f"Proof command timed out after {timeout}s: {command}",
        )
    except Exception as exc:
        return ProofResult(
            success=False,
            command=command,
            exit_code=None,
            stdout="",
            stderr="",
            output="",
            expectation=expectation,
            message=f"Failed to run proof command: {exc}",
        )

    stdout = result.stdout or ""
    stderr = result.stderr or ""
    output = (stdout + ("\n" + stderr if stderr else "")).strip()
    output_ok = _evaluate_output(output, expectation)

    if expectation == "exit_code_zero":
        command_ok = result.returncode == 0
    else:
        command_ok = True

    success = command_ok and output_ok
    if success:
        message = f"Proof passed: {command}"
    else:
        parts: list[str] = []
        if not command_ok:
            parts.append(f"exit code {result.returncode}")
        if not output_ok:
            parts.append(f"expectation {expectation!r} not met")
        message = f"Proof failed ({', '.join(parts)}): {command}"

    return ProofResult(
        success=success,
        command=command,
        exit_code=result.returncode,
        stdout=stdout,
        stderr=stderr,
        output=output,
        expectation=expectation,
        message=message,
    )


def format_proof_result(result: ProofResult) -> str:
    """Return a chat-friendly string for a proof result."""
    lines = [f"[PROOF_TOOL_RESULT] {result.message}"]
    if not result.success and result.output:
        lines.append(f"Output:\n{result.output}")
    return "\n".join(lines)
