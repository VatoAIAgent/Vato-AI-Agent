"""
Repository Index — workspace-wide symbol indexing for large-scale navigation.

Provides fast symbol discovery (function/class/variable definitions) across
1000+ file repos so the agent can answer "where is authenticate_user?" in
milliseconds instead of reading every file.

Supported languages (v1):
  - Python  (ast-based, robust)
  - JS / TS (regex-based, fast)
  - PHP     (regex-based, fast)

Index is persisted as JSON under workspace/.vato_index/symbols.json and
invalidated automatically when file mtimes change.
"""

from __future__ import annotations

import ast
import hashlib
import json
import logging
import os
import re
import threading
from typing import Any


# ═══════════════════════════════════════════════════════════════════════
# Data structures
# ═══════════════════════════════════════════════════════════════════════

class SymbolRecord:
    """A single symbol found in the codebase."""

    __slots__ = ("name", "kind", "file_path", "line", "column", "snippet")

    def __init__(
        self,
        name: str,
        kind: str,
        file_path: str,
        line: int = 0,
        column: int = 0,
        snippet: str = "",
    ) -> None:
        self.name = name
        self.kind = kind  # "function", "class", "method", "variable", "constant"
        self.file_path = file_path
        self.line = line
        self.column = column
        self.snippet = snippet

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "kind": self.kind,
            "file_path": self.file_path,
            "line": self.line,
            "column": self.column,
            "snippet": self.snippet,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> SymbolRecord:
        return cls(
            name=data.get("name", ""),
            kind=data.get("kind", ""),
            file_path=data.get("file_path", ""),
            line=data.get("line", 0),
            column=data.get("column", 0),
            snippet=data.get("snippet", ""),
        )


# ═══════════════════════════════════════════════════════════════════════
# Parsers
# ═══════════════════════════════════════════════════════════════════════

class PythonSymbolParser:
    """AST-based symbol extraction for Python files."""

    @staticmethod
    def parse(file_path: str, content: str) -> list[SymbolRecord]:
        symbols: list[SymbolRecord] = []
        try:
            tree = ast.parse(content, filename=file_path)
        except SyntaxError:
            return symbols
        except Exception:
            return symbols

        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef):
                symbols.append(
                    SymbolRecord(
                        name=node.name,
                        kind="function",
                        file_path=file_path,
                        line=node.lineno or 0,
                        column=node.col_offset or 0,
                        snippet=_first_line(content, node.lineno),
                    )
                )
            elif isinstance(node, ast.ClassDef):
                symbols.append(
                    SymbolRecord(
                        name=node.name,
                        kind="class",
                        file_path=file_path,
                        line=node.lineno or 0,
                        column=node.col_offset or 0,
                        snippet=_first_line(content, node.lineno),
                    )
                )
                # methods inside class
                for child in ast.iter_child_nodes(node):
                    if isinstance(child, ast.FunctionDef):
                        symbols.append(
                            SymbolRecord(
                                name=f"{node.name}.{child.name}",
                                kind="method",
                                file_path=file_path,
                                line=child.lineno or 0,
                                column=child.col_offset or 0,
                                snippet=_first_line(content, child.lineno),
                            )
                        )
            elif isinstance(node, ast.AsyncFunctionDef):
                symbols.append(
                    SymbolRecord(
                        name=node.name,
                        kind="function",
                        file_path=file_path,
                        line=node.lineno or 0,
                        column=node.col_offset or 0,
                        snippet=_first_line(content, node.lineno),
                    )
                )
        return symbols


class RegexSymbolParser:
    """Regex-based symbol extraction for JS/TS/PHP files (v1)."""

    # function foo(  |  const foo =  |  let foo =  |  var foo =
    # class Foo {     |  class Foo extends Bar {
    _FUNCTION_RE = re.compile(
        r"function\s+(\w+)\s*\(",
        re.MULTILINE,
    )
    _VAR_RE = re.compile(
        r"(?:const|let|var)\s+(\w+)\s*[=:]",
        re.MULTILINE,
    )
    _CLASS_RE = re.compile(
        r"class\s+(\w+)(?:\s+extends\s+\w+)?\s*\{",
        re.MULTILINE,
    )
    _METHOD_RE = re.compile(
        r"(\w+)\s*\([^)]*\)\s*\{",
        re.MULTILINE,
    )
    # PHP specific
    _PHP_FUNCTION_RE = re.compile(
        r"function\s+(\w+)\s*\(",
        re.MULTILINE | re.IGNORECASE,
    )
    _PHP_CLASS_RE = re.compile(
        r"class\s+(\w+)(?:\s+extends\s+\w+)?(?:\s+implements\s+[\w,\s]+)?\s*\{",
        re.MULTILINE | re.IGNORECASE,
    )

    @classmethod
    def parse(cls, file_path: str, content: str) -> list[SymbolRecord]:
        symbols: list[SymbolRecord] = []
        ext = os.path.splitext(file_path)[1].lower()

        if ext == ".php":
            # PHP functions
            for m in cls._PHP_FUNCTION_RE.finditer(content):
                line = content[: m.start()].count("\n") + 1
                symbols.append(
                    SymbolRecord(
                        name=m.group(1),
                        kind="function",
                        file_path=file_path,
                        line=line,
                        snippet=_first_line(content, line),
                    )
                )
            # PHP classes
            for m in cls._PHP_CLASS_RE.finditer(content):
                line = content[: m.start()].count("\n") + 1
                symbols.append(
                    SymbolRecord(
                        name=m.group(1),
                        kind="class",
                        file_path=file_path,
                        line=line,
                        snippet=_first_line(content, line),
                    )
                )
            return symbols

        # JS / TS — functions
        for m in cls._FUNCTION_RE.finditer(content):
            line = content[: m.start()].count("\n") + 1
            symbols.append(
                SymbolRecord(
                    name=m.group(1),
                    kind="function",
                    file_path=file_path,
                    line=line,
                    snippet=_first_line(content, line),
                )
            )

        # JS / TS — variables (const/let/var)
        for m in cls._VAR_RE.finditer(content):
            line = content[: m.start()].count("\n") + 1
            symbols.append(
                SymbolRecord(
                    name=m.group(1),
                    kind="variable",
                    file_path=file_path,
                    line=line,
                    snippet=_first_line(content, line),
                )
            )

        for m in cls._CLASS_RE.finditer(content):
            line = content[: m.start()].count("\n") + 1
            symbols.append(
                SymbolRecord(
                    name=m.group(1),
                    kind="class",
                    file_path=file_path,
                    line=line,
                    snippet=_first_line(content, line),
                )
            )

        return symbols


def _first_line(content: str, line_no: int) -> str:
    """Return the raw text of line *line_no* (1-based)."""
    lines = content.splitlines()
    if 1 <= line_no <= len(lines):
        return lines[line_no - 1].strip()
    return ""


def _file_hash(file_path: str) -> str:
    """MD5 hash of file content + mtime for cache invalidation."""
    try:
        stat = os.stat(file_path)
        mtime = str(int(stat.st_mtime))
        with open(file_path, "rb") as f:
            return hashlib.md5(f.read() + mtime.encode()).hexdigest()
    except Exception:
        return ""


# ═══════════════════════════════════════════════════════════════════════
# Repository Index
# ═══════════════════════════════════════════════════════════════════════

class RepositoryIndex:
    """Workspace-wide symbol index with JSON persistence."""

    INDEX_DIR = ".vato_index"
    INDEX_FILE = "symbols.json"

    def __init__(self, root_path: str) -> None:
        self.root_path = os.path.normpath(root_path)
        self._symbols: list[SymbolRecord] = []
        self._by_name: dict[str, list[SymbolRecord]] = {}
        self._by_file: dict[str, list[SymbolRecord]] = {}
        self._file_hashes: dict[str, str] = {}
        self._lock = threading.RLock()

    # ── Public API ────────────────────────────────────────────────────

    def index_workspace(self, extensions: tuple[str, ...] = (".py", ".js", ".ts", ".php")) -> int:
        """Scan workspace, parse symbols, build index. Returns symbol count."""
        symbols: list[SymbolRecord] = []
        file_hashes: dict[str, str] = {}

        for dirpath, _dirnames, filenames in os.walk(self.root_path):
            # Skip hidden dirs and venvs
            if any(part.startswith(".") for part in dirpath.split(os.sep)):
                continue
            for fname in filenames:
                ext = os.path.splitext(fname)[1].lower()
                if ext not in extensions:
                    continue
                fpath = os.path.join(dirpath, fname)
                try:
                    with open(fpath, "r", encoding="utf-8", errors="ignore") as f:
                        content = f.read()
                except Exception:
                    continue

                file_hashes[fpath] = _file_hash(fpath)

                if ext == ".py":
                    symbols.extend(PythonSymbolParser.parse(fpath, content))
                elif ext in (".js", ".ts", ".php"):
                    symbols.extend(RegexSymbolParser.parse(fpath, content))

        with self._lock:
            self._symbols = symbols
            self._file_hashes = file_hashes
            self._rebuild_lookups()
            self._save_index()

        return len(symbols)

    def search_symbol(self, query: str, limit: int = 5) -> list[SymbolRecord]:
        """Fuzzy symbol search. Returns up to *limit* matches."""
        q = query.lower().strip()
        if not q:
            return []

        with self._lock:
            # 1. Exact name match
            exact = self._by_name.get(q, [])
            # 2. Prefix match
            prefix = [s for name, syms in self._by_name.items() if name.startswith(q) for s in syms]
            # 3. Substring match
            substr = [s for name, syms in self._by_name.items() if q in name and name != q for s in syms]

        # Deduplicate while preserving priority
        seen: set[str] = set()
        results: list[SymbolRecord] = []
        for s in exact + prefix + substr:
            key = f"{s.file_path}:{s.line}:{s.name}"
            if key not in seen:
                seen.add(key)
                results.append(s)
            if len(results) >= limit:
                break
        return results

    def get_file_symbols(self, file_path: str) -> list[SymbolRecord]:
        """Return all symbols discovered in *file_path*."""
        with self._lock:
            return list(self._by_file.get(file_path, []))

    def invalidate_if_changed(self) -> bool:
        """Re-index if any tracked file changed on disk. Returns True if re-indexed."""
        changed = False
        with self._lock:
            for fpath, old_hash in list(self._file_hashes.items()):
                if not os.path.exists(fpath):
                    changed = True
                    break
                new_hash = _file_hash(fpath)
                if new_hash != old_hash:
                    changed = True
                    break
        if changed:
            self.index_workspace()
        return changed

    def get_stats(self) -> dict[str, Any]:
        """Quick stats for diagnostics."""
        with self._lock:
            return {
                "total_symbols": len(self._symbols),
                "unique_names": len(self._by_name),
                "files_indexed": len(self._file_hashes),
                "root_path": self.root_path,
            }

    # ── Persistence ───────────────────────────────────────────────────

    def _index_path(self) -> str:
        return os.path.join(self.root_path, self.INDEX_DIR, self.INDEX_FILE)

    def _save_index(self) -> None:
        path = self._index_path()
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            data = {
                "version": 1,
                "root_path": self.root_path,
                "symbols": [s.to_dict() for s in self._symbols],
                "file_hashes": self._file_hashes,
            }
            with open(path, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2, ensure_ascii=False)
        except Exception as e:
            logging.debug(f"RepositoryIndex save error: {e}")

    def load_index(self) -> bool:
        """Load persisted index. Returns False if missing or stale."""
        path = self._index_path()
        if not os.path.exists(path):
            return False
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if data.get("root_path") != self.root_path:
                return False
            symbols = [SymbolRecord.from_dict(d) for d in data.get("symbols", [])]
            file_hashes = data.get("file_hashes", {})
            with self._lock:
                self._symbols = symbols
                self._file_hashes = file_hashes
                self._rebuild_lookups()
            # Validate against disk
            return not self.invalidate_if_changed()
        except Exception as e:
            logging.debug(f"RepositoryIndex load error: {e}")
            return False

    # ── Internal helpers ──────────────────────────────────────────────

    def _rebuild_lookups(self) -> None:
        self._by_name = {}
        self._by_file = {}
        for s in self._symbols:
            self._by_name.setdefault(s.name.lower(), []).append(s)
            self._by_file.setdefault(s.file_path, []).append(s)
