"""Track downstream effects of a change by finding references to affected symbols.

Given a changed file or a specific symbol, SIDE_EFFECT_TRACKER discovers the
top-level definitions in that scope and reports where each is referenced across
the workspace. This helps the model understand the impact of a change before it
commits to <TASK_COMPLETED>.
"""

from __future__ import annotations

import ast
import os
from dataclasses import dataclass
from typing import Iterable

from core.find_references import ReferenceRecord, find_references


@dataclass
class SideEffect:
    """A single downstream effect."""

    symbol: str
    reference: ReferenceRecord


@dataclass
class SideEffectResult:
    """Aggregated downstream effects for a file or symbol."""

    symbol: str
    file_path: str
    line: int
    kind: str
    downstream: list[ReferenceRecord]


def _iter_python_files(root_path: str) -> Iterable[str]:
    """Yield Python files under *root_path*, skipping hidden directories."""
    for dirpath, dirnames, filenames in os.walk(root_path):
        dirnames[:] = [d for d in dirnames if not d.startswith(".")]
        for fname in filenames:
            if os.path.splitext(fname)[1].lower() == ".py":
                yield os.path.join(dirpath, fname)


def _definitions_in_file(file_path: str) -> list[tuple[str, int, str]]:
    """Return top-level definitions in a Python file as (name, line, kind)."""
    try:
        with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
            content = f.read()
    except Exception:
        return []
    try:
        tree = ast.parse(content, filename=file_path)
    except Exception:
        return []

    defs: list[tuple[str, int, str]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef):
            defs.append((node.name, node.lineno or 1, "class"))
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            defs.append((node.name, node.lineno or 1, "function"))
    return defs


def track_side_effects(
    file_path: str | None = None,
    symbol: str | None = None,
    root_path: str | None = None,
    limit: int = 20,
) -> list[SideEffectResult]:
    """Return downstream effects for a changed file or a specific symbol.

    Args:
        file_path: Path to a changed file. Top-level definitions in this file
            are tracked.
        symbol: Specific symbol to track. If given, *file_path* is ignored.
        root_path: Workspace root to search for references.
        limit: Maximum total downstream references to return.

    Returns:
        List of SideEffectResult objects, one per tracked symbol.
    """
    root_path = os.path.normpath(root_path) if root_path else os.getcwd()
    if not root_path or not os.path.isdir(root_path):
        return []

    symbols_to_track: list[tuple[str, str | None, int, str]] = []
    if symbol:
        symbols_to_track.append((symbol, None, 0, "symbol"))
    elif file_path and os.path.isfile(file_path):
        for name, line, kind in _definitions_in_file(file_path):
            symbols_to_track.append((name, file_path, line, kind))
    else:
        return []

    results: list[SideEffectResult] = []
    remaining = limit
    for name, def_path, def_line, kind in symbols_to_track:
        if remaining <= 0:
            break
        definition_locations: set[tuple[str, int]] = set()
        if def_path:
            definition_locations.add((def_path, def_line))
        refs = find_references(name, root_path, definition_locations, limit=remaining)
        if refs:
            results.append(
                SideEffectResult(
                    symbol=name,
                    file_path=def_path or "",
                    line=def_line,
                    kind=kind,
                    downstream=refs,
                )
            )
            remaining -= len(refs)

    return results


def format_side_effects(results: list[SideEffectResult]) -> str:
    """Return a chat-friendly string for side-effect results."""
    if not results:
        return "  (no downstream effects found)"
    lines: list[str] = []
    for r in results:
        lines.append(f"  Effects of {r.kind} {r.symbol} @ {r.file_path}:{r.line}:")
        if r.downstream:
            for ref in r.downstream:
                lines.append(f"    - {ref.kind} {ref.file_path}:{ref.line}")
        else:
            lines.append("    (no references found)")
    return "\n".join(lines)
