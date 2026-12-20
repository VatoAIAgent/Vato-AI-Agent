"""Structured test runner for the RUN_TESTS tool."""

from __future__ import annotations

import logging
import os
import re
import subprocess
from typing import Any


def _discover_framework(cwd: str) -> str:
    """Auto-discover the most likely test framework for *cwd*."""
    if os.path.exists(os.path.join(cwd, "pytest.ini")):
        return "pytest"
    if os.path.exists(os.path.join(cwd, "pyproject.toml")):
        return "pytest"
    if os.path.exists(os.path.join(cwd, "package.json")):
        return "jest"
    if os.path.exists(os.path.join(cwd, "Cargo.toml")):
        return "cargo"
    if os.path.exists(os.path.join(cwd, "go.mod")):
        return "go"
    return "pytest"


def execute_run_tests(
    framework: str = "",
    path: str = "",
    pattern: str = "",
    cwd: str = "",
) -> dict[str, Any]:
    """Run tests using the given framework and return structured results.

    Parameters
    ----------
    framework:
        One of ``pytest``, ``jest``, ``cargo``, ``go``, ``unittest``.
        Empty string triggers auto-discovery.
    path:
        Directory or file to target.  Empty means project root.
    pattern:
        Filter pattern (``-k`` for pytest, ``--testNamePattern`` for jest).
    cwd:
        Working directory.  Empty falls back to ``os.getcwd()``.
    """
    if not cwd:
        cwd = os.getcwd()
    cwd = os.path.abspath(cwd)

    if not framework:
        framework = _discover_framework(cwd)
    framework = framework.lower()

    if framework in ("pytest", "python"):
        cmd = ["python", "-m", "pytest"]
        if path:
            cmd.append(path)
        if pattern:
            cmd.extend(["-k", pattern])
        cmd.extend(["-v", "--tb=short", "--color=no"])
    elif framework in ("jest", "node", "npm"):
        cmd = ["npm", "test", "--"]
        if pattern:
            cmd.extend(["--testNamePattern", pattern])
        if path:
            cmd.append(path)
    elif framework == "cargo":
        cmd = ["cargo", "test"]
        if pattern:
            cmd.append(pattern)
    elif framework == "go":
        cmd = ["go", "test", "./..."]
        if path:
            cmd = ["go", "test", path]
    elif framework in ("unittest", "unit"):
        if path:
            cmd = ["python", "-m", "unittest", path]
        else:
            cmd = ["python", "-m", "unittest", "discover", "-v"]
    else:
        return {"success": False, "error": f"Unknown framework: {framework}"}

    try:
        result = subprocess.run(
            cmd,
            cwd=cwd,
            capture_output=True,
            text=True,
            timeout=120,
        )
        stdout = result.stdout or ""
        stderr = result.stderr or ""
        combined = stdout + "\n" + stderr

        failures: list[dict[str, str]] = []
        if framework in ("pytest", "python"):
            for m in re.finditer(r"FAILED\s+(.+?)\s+-\s+(.+)", combined):
                failures.append({"test": m.group(1).strip(), "error": m.group(2).strip()})
            for m in re.finditer(r"ERROR\s+(.+?)\s+-\s+(.+)", combined):
                failures.append({"test": m.group(1).strip(), "error": m.group(2).strip()})
        elif framework in ("unittest", "unit"):
            for m in re.finditer(r"FAIL:\s+(.+)", combined):
                failures.append({"test": m.group(1).strip(), "error": "Assertion failed"})
            for m in re.finditer(r"ERROR:\s+(.+)", combined):
                failures.append({"test": m.group(1).strip(), "error": "Error during test"})
        elif framework in ("jest", "node", "npm"):
            for m in re.finditer(r"●\s+(.+)", combined):
                failures.append({"test": m.group(1).strip(), "error": "Test failed"})
        elif framework == "cargo":
            for m in re.finditer(r"test\s+(.+?)\s+\.\.\.\s+FAILED", combined):
                failures.append({"test": m.group(1).strip(), "error": "Assertion failed"})
        elif framework == "go":
            for m in re.finditer(r"---\s+FAIL:\s+(.+?)\s+\((.+?)\)", combined):
                failures.append({"test": m.group(1).strip(), "error": m.group(2).strip()})

        return {
            "success": result.returncode == 0,
            "exit_code": result.returncode,
            "stdout": stdout,
            "stderr": stderr,
            "failures": failures,
            "framework": framework,
        }
    except Exception as exc:
        logging.warning("[test_runner] execution failed: %s", exc)
        return {"success": False, "error": str(exc), "framework": framework}
