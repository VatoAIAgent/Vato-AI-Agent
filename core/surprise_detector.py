"""Detect unexpected or anomalous states in source files.

A lightweight guard tool the AI can call after edits to verify there are no
obvious problems such as syntax errors, merge-conflict markers, or TODO/FIXME
leftovers in critical files.
"""

from __future__ import annotations

import ast
import os
import re
from dataclasses import dataclass


@dataclass
class Surprise:
    """A single unexpected finding."""

    file_path: str
    line: int
    kind: str
    message: str


_DEFAULT_CHECK = "syntax"


def check_surprise(file_path: str, check: str = _DEFAULT_CHECK) -> list[Surprise]:
    """Return a list of surprises found in *file_path* for the requested *check*.

    Supported checks:
      - syntax / parse: Python syntax errors (other languages currently ignored).
      - conflict / merge_conflict: leftover merge-conflict markers.
      - todo: TODO/FIXME/XXX/HACK markers.
      - all: run syntax + conflict + todo checks.
    """
    file_path = os.path.normpath(file_path)
    if not os.path.isfile(file_path):
        return [Surprise(file_path, 0, "missing", f"File not found: {file_path}")]

    try:
        with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
            content = f.read()
    except Exception as exc:
        return [Surprise(file_path, 0, "read_error", f"Could not read file: {exc}")]

    surprises: list[Surprise] = []
    check_lower = str(check).lower().strip()
    run_all = check_lower == "all"

    if run_all or check_lower in ("syntax", "parse"):
        ext = os.path.splitext(file_path)[1].lower()
        if ext == ".py":
            try:
                ast.parse(content, filename=file_path)
            except SyntaxError as exc:
                line = exc.lineno or 1
                surprises.append(
                    Surprise(file_path, line, "syntax_error", f"Syntax error: {exc.msg}")
                )

    if run_all or check_lower in ("conflict", "merge_conflict"):
        for i, line in enumerate(content.splitlines(), start=1):
            stripped = line.strip()
            if stripped.startswith("<<<<<<<") or stripped.startswith("=======") or stripped.startswith(">>>>>>>"):
                surprises.append(
                    Surprise(file_path, i, "merge_conflict", f"Merge conflict marker: {stripped}")
                )

    if run_all or check_lower == "todo":
        for i, line in enumerate(content.splitlines(), start=1):
            if re.search(r"\b(TODO|FIXME|XXX|HACK)\b", line, re.IGNORECASE):
                surprises.append(
                    Surprise(file_path, i, "todo_marker", f"Unexpected marker: {line.strip()}")
                )

    return surprises


def format_surprises(surprises: list[Surprise]) -> str:
    """Return a chat-friendly string for a list of surprises."""
    if not surprises:
        return "No surprises detected."
    lines: list[str] = []
    for s in surprises:
        lines.append(f"  - {s.kind} @ {s.file_path}:{s.line}: {s.message}")
    return "\n".join(lines)
