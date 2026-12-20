"""Git helpers for the GIT_STATUS and GIT_DIFF tools."""

from __future__ import annotations

import logging
import os
import subprocess
from typing import Any


def _run_git(args: list[str], cwd: str, timeout: float = 30.0) -> tuple[bool, str]:
    """Run a git command and return (success, output_or_stderr)."""
    try:
        result = subprocess.run(
            ["git"] + args,
            cwd=cwd,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        return result.returncode == 0, (result.stdout or result.stderr or "")
    except Exception as exc:
        logging.debug("[git_tools] git command failed: %s", exc)
        return False, str(exc)


def execute_git_status(repo_path: str = "") -> dict[str, Any]:
    """Return structured git-status for the repository at *repo_path*."""
    if not repo_path:
        repo_path = os.getcwd()
    repo_path = os.path.abspath(repo_path)
    if not os.path.isdir(os.path.join(repo_path, ".git")):
        return {
            "success": False,
            "error": "Not a git repository",
            "modified": [],
            "untracked": [],
            "deleted": [],
            "staged": [],
        }

    ok, out = _run_git(["status", "--porcelain"], repo_path)
    if not ok:
        return {"success": False, "error": out}

    modified: list[str] = []
    untracked: list[str] = []
    deleted: list[str] = []
    staged: list[str] = []

    for line in out.splitlines():
        if len(line) < 3:
            continue
        status = line[:2]
        path = line[3:].strip()
        if status[0] in "MADRC" or status[1] == "M":
            modified.append(path)
        if status[0] == "?":
            untracked.append(path)
        if status[1] == "D" or status[0] == "D":
            deleted.append(path)
        if status[0] in "MADRC":
            staged.append(path)

    return {
        "success": True,
        "modified": modified,
        "untracked": untracked,
        "deleted": deleted,
        "staged": staged,
    }


def execute_git_diff(
    repo_path: str = "",
    file_path: str = "",
    commit1: str = "",
    commit2: str = "",
) -> dict[str, Any]:
    """Return diff text for the repository or a specific file."""
    if not repo_path:
        repo_path = os.getcwd()
    repo_path = os.path.abspath(repo_path)

    args = ["diff", "--no-color"]
    if commit1 and commit2:
        args.extend([commit1, commit2])
    elif commit1:
        args.append(commit1)
    if file_path:
        args.extend(["--", file_path])

    ok, out = _run_git(args, repo_path)
    return {
        "success": ok,
        "diff": out,
        "has_changes": bool(out.strip()),
    }
