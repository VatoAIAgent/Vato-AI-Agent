"""Semantic dependency graph for multi-file refactor determinism.

Builds file-level dependency edges from import/include/require statements
so the system can surface affected files to the model before it discovers
them manually.
"""

from __future__ import annotations

import ast
import os
import re
from collections import deque
from dataclasses import dataclass, field
from typing import Any, Dict, List, Set, Tuple


@dataclass
class DependencyGraph:
    """File-level dependency graph with symbol reference tracking."""

    # file_path -> set of files it directly depends on (imports/includes)
    edges: Dict[str, Set[str]] = field(default_factory=dict)
    # file_path -> set of files that directly depend on it (reverse edges)
    reverse_edges: Dict[str, Set[str]] = field(default_factory=dict)
    # symbol name -> list of (file_path, line) where referenced
    symbol_references: Dict[str, List[Tuple[str, int]]] = field(default_factory=dict)
    # file_path -> last known mtime for incremental invalidation
    _file_mtimes: Dict[str, float] = field(default_factory=dict)

    # ------------------------------------------------------------------
    # Core queries
    # ------------------------------------------------------------------

    def _resolve_file_key(self, file_path: str) -> str:
        """Return the graph key matching file_path (exact or basename fallback)."""
        normalized = self._norm(file_path)
        if normalized in self.edges or normalized in self.reverse_edges:
            return normalized
        basename = os.path.basename(normalized)
        for key in set(self.edges.keys()) | set(self.reverse_edges.keys()):
            if os.path.basename(key) == basename:
                return key
        return normalized

    def get_downstream(self, file_path: str, depth: int = 2) -> Set[str]:
        """Return all files transitively affected by a change to file_path."""
        key = self._resolve_file_key(file_path)
        visited: Set[str] = set()
        queue: deque[Tuple[str, int]] = deque([(key, 0)])
        while queue:
            current, d = queue.popleft()
            if d >= depth:
                continue
            for dep in self.reverse_edges.get(current, set()):
                if dep not in visited:
                    visited.add(dep)
                    queue.append((dep, d + 1))
        return visited

    def get_upstream(self, file_path: str, depth: int = 2) -> Set[str]:
        """Return all files that file_path directly or transitively depends on."""
        key = self._resolve_file_key(file_path)
        visited: Set[str] = set()
        queue: deque[Tuple[str, int]] = deque([(key, 0)])
        while queue:
            current, d = queue.popleft()
            if d >= depth:
                continue
            for dep in self.edges.get(current, set()):
                if dep not in visited:
                    visited.add(dep)
                    queue.append((dep, d + 1))
        return visited

    def get_orphan_references(self, old_symbol: str) -> List[Tuple[str, int]]:
        """After renaming a symbol, find files that still reference the old name."""
        return list(self.symbol_references.get(old_symbol, []))

    def get_affected_files(self, file_path: str, depth: int = 2) -> Set[str]:
        """Convenience alias for downstream + the file itself."""
        result = self.get_downstream(file_path, depth=depth)
        result.add(self._resolve_file_key(file_path))
        return result

    # ------------------------------------------------------------------
    # Building / incremental update
    # ------------------------------------------------------------------

    def build_for_workspace(self, root_path: str, extensions: Tuple[str, ...] = (".py", ".js", ".ts", ".tsx", ".jsx", ".php", ".html", ".css")) -> int:
        """Build the graph by scanning the workspace. Returns number of edges found."""
        root = os.path.normpath(root_path)
        total_edges = 0
        for dirpath, _dirnames, filenames in os.walk(root):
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
                self._file_mtimes[fpath] = os.path.getmtime(fpath)
                deps, sym_refs = self._extract_dependencies(fpath, content, root)
                if deps:
                    self.edges.setdefault(fpath, set()).update(deps)
                    for dep in deps:
                        self.reverse_edges.setdefault(dep, set()).add(fpath)
                    total_edges += len(deps)
                for sym, refs in sym_refs.items():
                    self.symbol_references.setdefault(sym, []).extend(refs)
        return total_edges

    def invalidate_file(self, file_path: str) -> None:
        """Remove all edges and references for a file so it can be re-scanned."""
        normalized = self._norm(file_path)
        old_deps = self.edges.pop(normalized, set())
        for dep in old_deps:
            self.reverse_edges.get(dep, set()).discard(normalized)
        # Remove symbol references from this file
        for sym, refs in list(self.symbol_references.items()):
            self.symbol_references[sym] = [(fp, ln) for fp, ln in refs if fp != normalized]
            if not self.symbol_references[sym]:
                del self.symbol_references[sym]
        self._file_mtimes.pop(normalized, None)

    def update_file(self, file_path: str, root_path: str) -> None:
        """Re-scan a single file and update its edges incrementally."""
        self.invalidate_file(file_path)
        fpath = self._norm(file_path)
        try:
            with open(fpath, "r", encoding="utf-8", errors="ignore") as f:
                content = f.read()
        except Exception:
            return
        self._file_mtimes[fpath] = os.path.getmtime(fpath)
        deps, sym_refs = self._extract_dependencies(fpath, content, root_path)
        if deps:
            self.edges.setdefault(fpath, set()).update(deps)
            for dep in deps:
                self.reverse_edges.setdefault(dep, set()).add(fpath)
        for sym, refs in sym_refs.items():
            self.symbol_references.setdefault(sym, []).extend(refs)

    # ------------------------------------------------------------------
    # Serialization
    # ------------------------------------------------------------------

    def to_dict(self) -> dict[str, Any]:
        return {
            "edges": {k: sorted(v) for k, v in self.edges.items()},
            "symbol_references": {
                k: [{"file": fp, "line": ln} for fp, ln in v]
                for k, v in self.symbol_references.items()
            },
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> DependencyGraph:
        graph = cls()
        for k, v in data.get("edges", {}).items():
            graph.edges[k] = set(v)
        for k, v in data.get("edges", {}).items():
            for dep in v:
                graph.reverse_edges.setdefault(dep, set()).add(k)
        for k, refs in data.get("symbol_references", {}).items():
            graph.symbol_references[k] = [(r["file"], r["line"]) for r in refs]
        return graph

    # ------------------------------------------------------------------
    # Internal: extraction by language
    # ------------------------------------------------------------------

    def _extract_dependencies(self, file_path: str, content: str, root_path: str) -> Tuple[Set[str], Dict[str, List[Tuple[str, int]]]]:
        """Return (set of dependency file paths, dict of symbol references)."""
        ext = os.path.splitext(file_path)[1].lower()
        if ext == ".py":
            return self._extract_python(file_path, content, root_path)
        if ext in (".js", ".ts", ".tsx", ".jsx"):
            return self._extract_js_ts(file_path, content, root_path)
        if ext == ".php":
            return self._extract_php(file_path, content, root_path)
        if ext == ".html":
            return self._extract_html(file_path, content, root_path)
        if ext == ".css":
            return self._extract_css(file_path, content, root_path)
        return set(), {}

    # -- Python --
    def _extract_python(self, file_path: str, content: str, root_path: str) -> Tuple[Set[str], Dict[str, List[Tuple[str, int]]]]:
        deps: Set[str] = set()
        refs: Dict[str, List[Tuple[str, int]]] = {}
        try:
            tree = ast.parse(content, filename=file_path)
        except SyntaxError:
            return deps, refs
        for node in ast.walk(tree):
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                if isinstance(node, ast.ImportFrom) and node.module:
                    resolved = self._resolve_python_module(node.module, file_path, root_path)
                    if resolved:
                        deps.add(resolved)
                    for alias in node.names:
                        refs.setdefault(alias.name, []).append((file_path, alias.lineno or 0))
                elif isinstance(node, ast.Import):
                    for alias in node.names:
                        resolved = self._resolve_python_module(alias.name, file_path, root_path)
                        if resolved:
                            deps.add(resolved)
                        refs.setdefault(alias.asname or alias.name, []).append((file_path, alias.lineno or 0))
            # Function calls that look like cross-file references
            elif isinstance(node, ast.Call):
                if isinstance(node.func, ast.Name):
                    refs.setdefault(node.func.id, []).append((file_path, node.lineno or 0))
        return deps, refs

    def _resolve_python_module(self, module_name: str, source_file: str, root_path: str) -> str:
        """Try to resolve a dotted module name to a file path."""
        parts = module_name.split(".")
        # Relative imports: try alongside source file first
        source_dir = os.path.dirname(source_file)
        for rel_path in [
            os.path.join(source_dir, *parts) + ".py",
            os.path.join(source_dir, *parts, "__init__.py"),
            os.path.join(root_path, *parts) + ".py",
            os.path.join(root_path, *parts, "__init__.py"),
        ]:
            if os.path.exists(rel_path):
                return os.path.normpath(rel_path)
        return ""

    # -- JS / TS --
    def _extract_js_ts(self, file_path: str, content: str, root_path: str) -> Tuple[Set[str], Dict[str, List[Tuple[str, int]]]]:
        deps: Set[str] = set()
        refs: Dict[str, List[Tuple[str, int]]] = {}
        # import { x } from './path' | import * as x from 'path'
        for m in re.finditer(r"import\s+(?:.*?\s+from\s+)?['\"]([^'\"]+)['\"]", content):
            resolved = self._resolve_js_path(m.group(1), file_path, root_path)
            if resolved:
                deps.add(resolved)
        # require('./path')
        for m in re.finditer(r"require\s*\(\s*['\"]([^'\"]+)['\"]\s*\)", content):
            resolved = self._resolve_js_path(m.group(1), file_path, root_path)
            if resolved:
                deps.add(resolved)
        # export { x } — record symbol references for orphan detection
        for m in re.finditer(r"export\s+(?:default\s+)?(?:function|class|const|let|var)?\s*(\w+)", content):
            refs.setdefault(m.group(1), []).append((file_path, content[:m.start()].count("\n") + 1))
        # Global function calls (best-effort symbol reference)
        for m in re.finditer(r"\b(\w+)\s*\(", content):
            refs.setdefault(m.group(1), []).append((file_path, content[:m.start()].count("\n") + 1))
        return deps, refs

    def _resolve_js_path(self, raw_path: str, source_file: str, root_path: str) -> str:
        """Resolve a JS/TS import/require path to an absolute file path."""
        if raw_path.startswith("."):
            base = os.path.join(os.path.dirname(source_file), raw_path)
            for ext in ("", ".js", ".ts", ".tsx", ".jsx", "/index.js", "/index.ts"):
                candidate = base + ext
                if os.path.isfile(candidate):
                    return os.path.normpath(candidate)
        elif raw_path.startswith("/"):
            candidate = os.path.join(root_path, raw_path.lstrip("/"))
            if os.path.isfile(candidate):
                return os.path.normpath(candidate)
        # Node modules and bare imports are skipped (external dependency)
        return ""

    # -- PHP --
    def _extract_php(self, file_path: str, content: str, root_path: str) -> Tuple[Set[str], Dict[str, List[Tuple[str, int]]]]:
        deps: Set[str] = set()
        refs: Dict[str, List[Tuple[str, int]]] = {}
        # include / require / include_once / require_once
        for m in re.finditer(r"(?:include|require)(?:_once)?\s*\(\s*['\"]([^'\"]+)['\"]\s*\)", content, re.IGNORECASE):
            resolved = self._resolve_relative_path(m.group(1), file_path, root_path)
            if resolved:
                deps.add(resolved)
        # use Namespace\Class;
        for m in re.finditer(r"use\s+([\\\w]+)", content):
            refs.setdefault(m.group(1), []).append((file_path, content[:m.start()].count("\n") + 1))
        return deps, refs

    # -- HTML --
    def _extract_html(self, file_path: str, content: str, root_path: str) -> Tuple[Set[str], Dict[str, List[Tuple[str, int]]]]:
        deps: Set[str] = set()
        # <script src="...">, <link href="...">
        for m in re.finditer(r'<(?:script|link)[^>]+(?:src|href)\s*=\s*["\']([^"\']+)["\']', content, re.IGNORECASE):
            resolved = self._resolve_relative_path(m.group(1), file_path, root_path)
            if resolved:
                deps.add(resolved)
        return deps, {}

    # -- CSS --
    def _extract_css(self, file_path: str, content: str, root_path: str) -> Tuple[Set[str], Dict[str, List[Tuple[str, int]]]]:
        deps: Set[str] = set()
        # @import "..." or @import url(...)
        for m in re.finditer(r'@import\s+(?:url\s*\(\s*)?[\'"]([^\'"]+)[\'"]', content, re.IGNORECASE):
            resolved = self._resolve_relative_path(m.group(1), file_path, root_path)
            if resolved:
                deps.add(resolved)
        return deps, {}

    # -- Helpers --
    def _resolve_relative_path(self, raw_path: str, source_file: str, root_path: str) -> str:
        """Resolve a relative or absolute path to an absolute file path."""
        if raw_path.startswith(("http://", "https://", "//", "data:")):
            return ""
        if raw_path.startswith("/"):
            candidate = os.path.join(root_path, raw_path.lstrip("/"))
        else:
            candidate = os.path.join(os.path.dirname(source_file), raw_path)
        if os.path.isfile(candidate):
            return os.path.normpath(candidate)
        return ""

    @staticmethod
    def _norm(path: str) -> str:
        return os.path.normpath(path or "")
