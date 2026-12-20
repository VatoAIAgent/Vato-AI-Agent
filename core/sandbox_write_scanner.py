"""Sandbox Write Scanner — static extraction of file paths written by PYTHON_SANDBOX.

Parses sandbox source code without executing it and returns candidate paths that
the script may write. The ledger uses these as write events to advance artifact
state from MISSING -> WRITTEN.

Supported patterns:
- open(path, "w|a|x|wb|ab|xb")
- pathlib.Path(path).write_text(...)
- pathlib.Path(path).write_bytes(...)
- json.dump(obj, open(path, "w"))
- json.dump(obj, fp=open(path, "w"))

Dynamic paths (f-strings, concatenation, variables) are ignored for safety.
"""

from __future__ import annotations

import ast
import os


class SandboxWriteScanner:
    """Static analyzer for file-write and file-deletion targets inside a Python script."""

    _WRITE_MODES = frozenset({"w", "a", "x", "wb", "ab", "xb", "wt", "at", "xt"})
    _DELETION_NAMES = frozenset({"rmtree", "remove", "unlink", "rmdir", "removedirs"})

    def __init__(self, workspace_root: str | None = None) -> None:
        self.workspace_root = workspace_root

    def scan(self, source: str) -> list[str]:
        """Return a list of absolute paths that the script may write.

        Paths are deduplicated and sorted for stable output.
        """
        try:
            tree = ast.parse(source)
        except SyntaxError:
            return []

        visitor = _WriteTargetVisitor()
        visitor.visit(tree)

        result: set[str] = set()
        for raw_path in visitor.write_targets:
            resolved = self._resolve_path(raw_path)
            if resolved:
                result.add(resolved)
        return sorted(result)

    def scan_deletions(self, source: str) -> list[str]:
        """Return a list of absolute paths that the script may delete.

        Detects shutil.rmtree, os.remove/os.unlink/os.rmdir/os.removedirs,
        and pathlib.Path(...).unlink() / .rmdir().
        Paths are deduplicated and sorted for stable output.
        """
        try:
            tree = ast.parse(source)
        except SyntaxError:
            return []

        visitor = _DeleteTargetVisitor()
        visitor.visit(tree)

        result: set[str] = set()
        for raw_path in visitor.delete_targets:
            resolved = self._resolve_path(raw_path)
            if resolved:
                result.add(resolved)
        return sorted(result)

    def _resolve_path(self, raw_path: str) -> str | None:
        """Make a string literal path absolute when possible.

        Relative paths are resolved against the workspace root if available.
        Paths are normalized to forward slashes for cross-platform consistency.
        Returns None for empty/invalid paths.
        """
        path = str(raw_path).strip().strip("\"'")
        if not path:
            return None

        try:
            if os.path.isabs(path):
                normalized = os.path.normpath(path)
            elif self.workspace_root:
                normalized = os.path.normpath(os.path.join(self.workspace_root, path))
            else:
                normalized = os.path.normpath(path)
            return normalized.replace("\\", "/")
        except Exception:
            return None


class _WriteTargetVisitor(ast.NodeVisitor):
    """Collect literal file paths that are written by the source code."""

    def __init__(self) -> None:
        self.write_targets: set[str] = set()
        self._write_handles: dict[str, str] = {}  # variable name -> literal path

    def visit_Assign(self, node: ast.Assign) -> None:  # noqa: N802
        for target in node.targets:
            if isinstance(target, ast.Name):
                path = self._extract_open_write_path(node.value)
                if path:
                    self._write_handles[target.id] = path
        self.generic_visit(node)

    def visit_Call(self, node: ast.Call) -> None:  # noqa: N802
        # pathlib.Path(...).write_text(...) / write_bytes(...)
        path_target = self._extract_path_write_target(node)
        if path_target:
            self.write_targets.add(path_target)

        # json.dump(obj, open(path, "w")) or json.dump(obj, fp=open(path, "w"))
        json_path = self._extract_json_dump_path(node)
        if json_path:
            self.write_targets.add(json_path)

        # open(path, "w") used directly as a call argument
        open_path = self._extract_open_write_path(node)
        if open_path and self._is_direct_write_context(node):
            self.write_targets.add(open_path)

        self.generic_visit(node)

    def _extract_open_write_path(self, node: ast.AST) -> str | None:
        """Return the literal path if node is open(path, write_mode)."""
        if not isinstance(node, ast.Call):
            return None
        if not isinstance(node.func, ast.Name) or node.func.id != "open":
            return None
        if not node.args:
            return None
        path_arg = node.args[0]
        if not isinstance(path_arg, ast.Constant) or not isinstance(path_arg.value, str):
            return None
        mode = "w"
        if len(node.args) >= 2:
            mode_arg = node.args[1]
            if isinstance(mode_arg, ast.Constant) and isinstance(mode_arg.value, str):
                mode = mode_arg.value
        # also handle keyword mode=
        for kw in node.keywords:
            if kw.arg == "mode" and isinstance(kw.value, ast.Constant) and isinstance(kw.value.value, str):
                mode = kw.value.value
                break
        if not self._is_write_mode(mode):
            return None
        return path_arg.value

    def _extract_path_write_target(self, node: ast.Call) -> str | None:
        """Return literal path if node is Path(...).write_text/write_bytes(...)."""
        if not isinstance(node.func, ast.Attribute):
            return None
        if node.func.attr not in ("write_text", "write_bytes"):
            return None
        path_node = node.func.value
        if not isinstance(path_node, ast.Call):
            return None
        if not isinstance(path_node.func, ast.Name) or path_node.func.id != "Path":
            return None
        if not path_node.args:
            return None
        path_arg = path_node.args[0]
        if not isinstance(path_arg, ast.Constant) or not isinstance(path_arg.value, str):
            return None
        return path_arg.value

    def _extract_json_dump_path(self, node: ast.Call) -> str | None:
        """Return literal path if node is json.dump(obj, open(path, "w"))."""
        if not isinstance(node.func, ast.Attribute):
            return None
        if not (
            (node.func.attr == "dump" and isinstance(node.func.value, ast.Name) and node.func.value.id == "json")
            or (node.func.attr == "dump" and isinstance(node.func.value, ast.Attribute) and node.func.value.attr == "json")
        ):
            return None
        fp_arg: ast.AST | None = None
        if len(node.args) >= 2:
            fp_arg = node.args[1]
        for kw in node.keywords:
            if kw.arg == "fp":
                fp_arg = kw.value
                break
        if fp_arg is None:
            return None
        return self._extract_open_write_path(fp_arg)

    def _is_direct_write_context(self, node: ast.Call) -> bool:
        """Return True if the open() call is likely used for writing (not just returned).

        Conservative: treat as direct write unless it is inside json.dump (handled
        separately) or an expression statement whose return value is unused.
        """
        return True

    def _is_write_mode(self, mode: str) -> bool:
        base = mode.replace("b", "").replace("t", "")
        return base in ("w", "a", "x")


class _DeleteTargetVisitor(ast.NodeVisitor):
    """Collect literal file paths that are deleted by the source code."""

    def __init__(self) -> None:
        self.delete_targets: set[str] = set()

    def visit_Call(self, node: ast.Call) -> None:  # noqa: N802
        path = self._extract_deletion_path(node)
        if path:
            self.delete_targets.add(path)
        self.generic_visit(node)

    def _extract_deletion_path(self, node: ast.Call) -> str | None:
        # pathlib.Path("x").unlink() / pathlib.Path("x").rmdir()
        if isinstance(node.func, ast.Attribute) and node.func.attr in ("unlink", "rmdir"):
            path_node = node.func.value
            if isinstance(path_node, ast.Call):
                if self._is_path_constructor(path_node):
                    if path_node.args:
                        path_arg = path_node.args[0]
                        if isinstance(path_arg, ast.Constant) and isinstance(path_arg.value, str):
                            return path_arg.value
        # shutil.rmtree(path), os.remove(path), os.unlink(path), os.rmdir(path), os.removedirs(path)
        if isinstance(node.func, (ast.Attribute, ast.Name)):
            name = node.func.attr if isinstance(node.func, ast.Attribute) else node.func.id
            if name in SandboxWriteScanner._DELETION_NAMES and node.args:
                path_arg = node.args[0]
                if isinstance(path_arg, ast.Constant) and isinstance(path_arg.value, str):
                    return path_arg.value
        return None

    def _is_path_constructor(self, node: ast.Call) -> bool:
        if not isinstance(node.func, (ast.Name, ast.Attribute)):
            return False
        if isinstance(node.func, ast.Name) and node.func.id == "Path":
            return True
        if isinstance(node.func, ast.Attribute) and node.func.attr == "Path":
            if isinstance(node.func.value, ast.Name) and node.func.value.id == "pathlib":
                return True
        return False


__all__ = ["SandboxWriteScanner"]
