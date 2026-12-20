"""
Python Sandbox Executor
Yapılandırılmış Python kod çalıştırma katmanı.

- subprocess + timeout ile yalıtılmış çalıştırma
- stdout/stderr/exit_code yapılandırılmış çıktı
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

from core.sandbox_write_scanner import SandboxWriteScanner


@dataclass(frozen=True, slots=True)
class SandboxResult:
    """Yapılandırılmış sandbox çalıştırma sonucu."""
    code: str
    stdout: str
    stderr: str
    exit_code: int
    blocked: bool
    block_reason: str
    elapsed_ms: float


def execute_python_sandbox(
    code: str,
    timeout: float = 10.0,
    max_output_bytes: int = 256_000,
    cwd: str | None = None,
) -> SandboxResult:
    """Execute Python *code* in a subprocess with *timeout*.

    Steps:
      1. Write code to a temporary file.
      2. Run ``sys.executable <temp_file>`` in a subprocess with *timeout*.
      3. Capture stdout/stderr up to *max_output_bytes*.
      4. Return structured ``SandboxResult``.

    Args:
        cwd: Working directory for the sandbox subprocess. When provided,
            relative paths in the code resolve against this directory.
    """
    start = time.perf_counter()

    # Security scan: block deletion calls before executing the submitted code.
    deletion_paths = SandboxWriteScanner(workspace_root=cwd).scan_deletions(code)
    if deletion_paths:
        elapsed_ms = (time.perf_counter() - start) * 1000
        targets = ", ".join(deletion_paths)
        return SandboxResult(
            code=code,
            stdout="",
            stderr=f"Sandbox blocked: file/folder deletion is not allowed inside PYTHON_SANDBOX. Detected targets: {targets}",
            exit_code=-4,
            blocked=True,
            block_reason=f"Deletion of files/directories is not allowed inside PYTHON_SANDBOX: {targets}",
            elapsed_ms=elapsed_ms,
        )

    temp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".py", delete=False, encoding="utf-8"
        ) as f:
            f.write(code)
            temp_path = Path(f.name)

        # Force UTF-8 output from the child Python process regardless of
        # Windows console codepage (cp1254/cp1252) so Turkish characters
        # (ğ, ü, ş, ı, ç, ö) survive the pipe round-trip.
        _env = os.environ.copy()
        _env["PYTHONIOENCODING"] = "utf-8"
        proc = subprocess.run(
            [sys.executable, str(temp_path)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            env=_env,
            cwd=cwd,
        )
        stdout = proc.stdout[:max_output_bytes]
        stderr = proc.stderr[:max_output_bytes]
        exit_code = proc.returncode
    except subprocess.TimeoutExpired:
        stdout = ""
        stderr = f"Sandbox timeout after {timeout}s"
        exit_code = -2
    except Exception as exc:
        stdout = ""
        stderr = f"Sandbox execution error: {exc}"
        exit_code = -3
    finally:
        if temp_path is not None:
            try:
                temp_path.unlink(missing_ok=True)
            except Exception:
                pass

    elapsed_ms = (time.perf_counter() - start) * 1000
    return SandboxResult(
        code=code,
        stdout=stdout,
        stderr=stderr,
        exit_code=exit_code,
        blocked=False,
        block_reason="",
        elapsed_ms=elapsed_ms,
    )
