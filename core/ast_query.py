"""AST-based code queries for Python files.

Supports structured queries such as ``find_class("Agent")`` or
``find_calls("execute_tool")`` over a single file or the whole workspace.
"""

from __future__ import annotations

import ast
import os
import re
from dataclasses import dataclass


@dataclass
class AstQueryResult:
    """A single AST query match."""

    file_path: str
    line: int
    end_line: int
    name: str
    kind: str
    snippet: str


DEFAULT_LIMIT = 20
_QUERY_RE = re.compile(r"(\w+)\s*\(\s*(.*?)\s*\)", re.DOTALL)


def parse_query(query: str) -> tuple[str, list[str]]:
    """Parse a query like ``find_class(\"Agent\")`` into (function_name, args)."""
    m = _QUERY_RE.match(query.strip())
    if not m:
        return ("", [])
    func_name = m.group(1)
    args_str = m.group(2)
    args = _split_args(args_str)
    return func_name, args


def _split_args(args_str: str) -> list[str]:
    """Split comma-separated arguments while respecting quotes."""
    args: list[str] = []
    current = ""
    in_quote = False
    quote_char = ""
    for ch in args_str:
        if ch in ('"', "'"):
            if not in_quote:
                in_quote = True
                quote_char = ch
            elif quote_char == ch:
                in_quote = False
                quote_char = ""
            else:
                current += ch
        elif ch == "," and not in_quote:
            args.append(current.strip())
            current = ""
        else:
            current += ch
    if current.strip():
        args.append(current.strip())
    return [_strip_quotes(a) for a in args if a.strip()]


def _strip_quotes(value: str) -> str:
    value = value.strip()
    if (value.startswith('"') and value.endswith('"')) or (value.startswith("'") and value.endswith("'")):
        return value[1:-1].strip()
    return value


def _first_line(content: str, line_no: int) -> str:
    lines = content.splitlines()
    if 1 <= line_no <= len(lines):
        return lines[line_no - 1].strip()
    return ""


def _matches(name: str, pattern: str) -> bool:
    """Exact match or substring match."""
    return pattern.lower() in name.lower()


def _query_single_file(
    file_path: str,
    content: str,
    func_name: str,
    args: list[str],
) -> list[AstQueryResult]:
    """Run a parsed AST query against a single Python file."""
    try:
        tree = ast.parse(content, filename=file_path)
    except Exception:
        return []

    results: list[AstQueryResult] = []
    parent_map: dict[ast.AST, ast.AST] = {}
    for parent in ast.walk(tree):
        for child in ast.iter_child_nodes(parent):
            parent_map[child] = parent

    def _record(node: ast.AST, name: str, kind: str) -> None:
        line = getattr(node, "lineno", 1) or 1
        end_line = getattr(node, "end_lineno", line) or line
        results.append(
            AstQueryResult(
                file_path=file_path,
                line=line,
                end_line=end_line,
                name=name,
                kind=kind,
                snippet=_first_line(content, line),
            )
        )

    if func_name == "find_class":
        pattern = args[0] if args else ""
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef) and _matches(node.name, pattern):
                _record(node, node.name, "class")

    elif func_name == "find_function":
        pattern = args[0] if args else ""
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and _matches(node.name, pattern):
                _record(node, node.name, "function")

    elif func_name == "find_method":
        if len(args) >= 2:
            class_pattern, method_pattern = args[0], args[1]
        elif len(args) == 1:
            parts = args[0].split(".")
            class_pattern = parts[0] if parts else ""
            method_pattern = parts[-1] if len(parts) > 1 else ""
        else:
            return results
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef) and _matches(node.name, class_pattern):
                for child in ast.iter_child_nodes(node):
                    if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)) and _matches(child.name, method_pattern):
                        _record(child, f"{node.name}.{child.name}", "method")

    elif func_name == "find_calls":
        pattern = args[0] if args else ""
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                call_name = ""
                if isinstance(node.func, ast.Name) and _matches(node.func.id, pattern):
                    call_name = node.func.id
                elif isinstance(node.func, ast.Attribute) and _matches(node.func.attr, pattern):
                    call_name = node.func.attr
                if call_name:
                    _record(node, call_name, "call")

    elif func_name == "find_imports":
        pattern = args[0] if args else ""
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if _matches(alias.name, pattern) or _matches(alias.asname or "", pattern):
                        _record(node, alias.name, "import")
            elif isinstance(node, ast.ImportFrom):
                module_name = node.module or ""
                if _matches(module_name, pattern):
                    _record(node, module_name, "import_from")
                for alias in node.names:
                    if _matches(alias.name, pattern) or _matches(alias.asname or "", pattern):
                        _record(node, alias.name, "import_from")

    return results


def ast_query(
    query: str,
    file_path: str | None = None,
    root_path: str | None = None,
    limit: int = DEFAULT_LIMIT,
) -> list[AstQueryResult]:
    """Run an AST query and return matches.

    Args:
        query: Query string such as ``find_class(\"Agent\")``.
        file_path: Optional single Python file to scan.
        root_path: Optional workspace root to scan (used when file_path is None).
        limit: Maximum results to return.

    Returns:
        List of AstQueryResult sorted by file path and line number.
    """
    func_name, args = parse_query(query)
    if not func_name:
        return []

    results: list[AstQueryResult] = []

    if file_path and os.path.isfile(file_path):
        try:
            with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
                content = f.read()
        except Exception:
            return []
        results.extend(_query_single_file(file_path, content, func_name, args))
        return results[:limit]

    root_path = os.path.normpath(root_path) if root_path else os.getcwd()
    if not root_path or not os.path.isdir(root_path):
        return []

    for dirpath, _dirnames, filenames in os.walk(root_path):
        if any(part.startswith(".") for part in dirpath.split(os.sep)):
            continue
        for fname in filenames:
            if os.path.splitext(fname)[1].lower() != ".py":
                continue
            fpath = os.path.join(dirpath, fname)
            try:
                with open(fpath, "r", encoding="utf-8", errors="ignore") as f:
                    content = f.read()
            except Exception:
                continue
            results.extend(_query_single_file(fpath, content, func_name, args))
            if len(results) >= limit:
                break
        if len(results) >= limit:
            break

    results.sort(key=lambda r: (r.file_path, r.line))
    return results[:limit]


def format_results(results: list[AstQueryResult]) -> str:
    """Return a human-readable string for chat output."""
    if not results:
        return "(no matches found)"
    lines: list[str] = []
    for r in results:
        lines.append(f"  - {r.kind} {r.name} @ {r.file_path}:{r.line}")
    return "\n".join(lines)
