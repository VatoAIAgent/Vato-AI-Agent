"""Find usage references to a symbol across the workspace.

Provides text-based and AST-based reference discovery for Python, JS/TS, and PHP.
A reference is a site where a symbol is *used*, not where it is defined.
"""

from __future__ import annotations

import ast
import os
import re
from dataclasses import dataclass
from typing import Iterable


@dataclass
class ReferenceRecord:
    """A single usage site of a symbol."""

    file_path: str
    line: int
    column: int
    kind: str
    snippet: str


DEFAULT_LIMIT = 20
_REFERENCE_EXTENSIONS = (".py", ".js", ".ts", ".php")


def find_references(
    symbol: str,
    root_path: str,
    definition_locations: set[tuple[str, int]] | None = None,
    limit: int = DEFAULT_LIMIT,
) -> list[ReferenceRecord]:
    """Return reference sites for *symbol* under *root_path*.

    Args:
        symbol: Symbol name to search for. May be qualified (e.g. "Class.method").
        root_path: Workspace root to scan.
        definition_locations: Optional set of (file_path, line) tuples to exclude
            because they are definitions.
        limit: Maximum number of references to return.

    Returns:
        List of ReferenceRecord objects sorted by file path then line.
    """
    root_path = os.path.normpath(root_path)
    if not symbol or not root_path or not os.path.isdir(root_path):
        return []

    simple_names = _symbol_search_names(symbol)
    results: list[ReferenceRecord] = []

    for dirpath, _dirnames, filenames in os.walk(root_path):
        if any(part.startswith(".") for part in dirpath.split(os.sep)):
            continue
        for fname in filenames:
            ext = os.path.splitext(fname)[1].lower()
            if ext not in _REFERENCE_EXTENSIONS:
                continue
            fpath = os.path.join(dirpath, fname)
            try:
                with open(fpath, "r", encoding="utf-8", errors="ignore") as f:
                    content = f.read()
            except Exception:
                continue
            if not any(name in content for name in simple_names):
                continue
            if ext == ".py":
                refs = _find_references_python(fpath, content, symbol, definition_locations)
            else:
                refs = _find_references_regex(fpath, content, symbol, definition_locations)
            results.extend(refs)
            if len(results) >= limit:
                break
        if len(results) >= limit:
            break

    results.sort(key=lambda r: (r.file_path, r.line))
    return results[:limit]


def _symbol_search_names(symbol: str) -> set[str]:
    """Return the set of names we need to look for in file content.

    For a simple symbol, just the symbol. For qualified names, also the final part
    so that attribute uses such as ``self.method`` are found.
    """
    parts = symbol.split(".")
    return {symbol, parts[-1]}


def _is_definition(
    fpath: str, line: int, definition_locations: set[tuple[str, int]] | None
) -> bool:
    if definition_locations is None:
        return False
    return (fpath, line) in definition_locations


def _first_line(content: str, line_no: int) -> str:
    lines = content.splitlines()
    if 1 <= line_no <= len(lines):
        return lines[line_no - 1].strip()
    return ""


def _build_parent_map(tree: ast.AST) -> dict[ast.AST, ast.AST]:
    """Build a child -> parent mapping for the AST."""
    parent_map: dict[ast.AST, ast.AST] = {}
    for parent in ast.walk(tree):
        for child in ast.iter_child_nodes(parent):
            parent_map[child] = parent
    return parent_map


def _collect_local_definition_lines(tree: ast.AST, names: Iterable[str]) -> set[int]:
    """Return the definition lines for any function/class/method whose name is in *names*."""
    lines: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            if node.name in names:
                lines.add(node.lineno)
        if isinstance(node, ast.ClassDef):
            for child in ast.iter_child_nodes(node):
                if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)) and child.name in names:
                    lines.add(child.lineno)
    return lines


def _find_references_python(
    file_path: str,
    content: str,
    symbol: str,
    definition_locations: set[tuple[str, int]] | None,
) -> list[ReferenceRecord]:
    """Find references in a Python file using the AST."""
    results: list[ReferenceRecord] = []
    try:
        tree = ast.parse(content, filename=file_path)
    except Exception:
        return results

    parts = symbol.split(".")
    is_qualified = len(parts) > 1
    base_name = parts[0] if is_qualified else ""
    final_name = parts[-1]
    search_names = {base_name, final_name, symbol} if is_qualified else {symbol}

    local_def_lines = _collect_local_definition_lines(tree, search_names)
    parent_map = _build_parent_map(tree)

    def _kind_for(node: ast.AST) -> str:
        parent = parent_map.get(node)
        if isinstance(parent, ast.Call):
            return "call"
        return "name" if isinstance(node, ast.Name) else "attribute"

    def _should_skip(line: int) -> bool:
        return _is_definition(file_path, line, definition_locations) or line in local_def_lines

    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and node.id == symbol:
            if _should_skip(node.lineno):
                continue
            results.append(
                ReferenceRecord(
                    file_path=file_path,
                    line=node.lineno or 1,
                    column=node.col_offset or 0,
                    kind=_kind_for(node),
                    snippet=_first_line(content, node.lineno),
                )
            )
        elif isinstance(node, ast.Attribute) and node.attr == final_name:
            # For a qualified symbol, try to ensure the base matches when possible.
            if is_qualified and isinstance(node.value, ast.Name) and node.value.id != base_name:
                # Still keep self.method / other.method references because they are
                # likely the same method; mark as attribute rather than exact.
                pass
            if _should_skip(node.lineno):
                continue
            results.append(
                ReferenceRecord(
                    file_path=file_path,
                    line=node.lineno or 1,
                    column=node.col_offset or 0,
                    kind=_kind_for(node),
                    snippet=_first_line(content, node.lineno),
                )
            )

    return results


# Definition-line heuristics for regex fallback languages.
_DEF_PATTERNS = {
    ".js": re.compile(
        r"(?:^\s*(?:export\s+|default\s+)?(?:function|class|const|let|var)\s+)(\w+)",
        re.MULTILINE,
    ),
    ".ts": re.compile(
        r"(?:^\s*(?:export\s+|default\s+)?(?:function|class|const|let|var|interface|type)\s+)(\w+)",
        re.MULTILINE,
    ),
    ".php": re.compile(
        r"(?:^\s*(?:function|class)\s+)(\w+)",
        re.MULTILINE | re.IGNORECASE,
    ),
}


def _find_references_regex(
    file_path: str,
    content: str,
    symbol: str,
    definition_locations: set[tuple[str, int]] | None,
) -> list[ReferenceRecord]:
    """Find references in JS/TS/PHP using fast regex heuristics."""
    results: list[ReferenceRecord] = []
    ext = os.path.splitext(file_path)[1].lower()
    def_pattern = _DEF_PATTERNS.get(ext)

    def_lines: set[int] = set()
    if def_pattern is not None:
        for m in def_pattern.finditer(content):
            if m.group(1) == symbol:
                def_lines.add(content[: m.start()].count("\n") + 1)

    esc = re.escape(symbol)
    # Match symbol as a whole word, but allow qualified access like "foo.symbol".
    pattern = re.compile(rf"(?:\b|\.){esc}\b")

    for line_no, raw_line in enumerate(content.splitlines(), start=1):
        if not pattern.search(raw_line):
            continue
        if _is_definition(file_path, line_no, definition_locations) or line_no in def_lines:
            continue
        stripped = raw_line.strip()
        # Skip pure comment lines.
        if stripped.startswith("//") or stripped.startswith("#") or stripped.startswith("*"):
            continue
        results.append(
            ReferenceRecord(
                file_path=file_path,
                line=line_no,
                column=0,
                kind="reference",
                snippet=stripped,
            )
        )

    return results
