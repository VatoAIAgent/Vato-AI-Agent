"""Structured file-tree listing for the LIST_FILES tool."""

from __future__ import annotations

import fnmatch
import os
from typing import Any


def execute_list_files(
    directory: str = ".",
    pattern: str = "*",
    recursive: bool = True,
    max_depth: int | None = None,
    root_path: str = "",
) -> dict[str, Any]:
    """List files and directories matching *pattern* under *directory*.

    Parameters
    ----------
    directory:
        Target directory relative to *root_path* (default ``.``).
    pattern:
        Glob-style filter, e.g. ``*.py`` (default ``*``).
    recursive:
        Walk subdirectories when ``True`` (default).
    max_depth:
        Hard depth limit for recursive walks. ``None`` means unlimited.
    root_path:
        Absolute workspace root.  If empty, falls back to ``os.getcwd()``.
    """
    base = os.path.join(root_path, directory) if root_path else directory
    base = os.path.abspath(base)
    if not os.path.isdir(base):
        return {
            "success": False,
            "error": f"Directory not found: {directory}",
        }

    files: list[str] = []
    dirs: list[str] = []

    if recursive and max_depth is not None:
        for walk_root, walk_dirs, filenames in os.walk(base):
            # depth = number of separators relative to base
            rel = os.path.relpath(walk_root, base)
            depth = rel.count(os.sep) if rel != "." else 0
            if depth >= max_depth:
                # prevent deeper descent
                walk_dirs[:] = []
                continue
            for f in filenames:
                if fnmatch.fnmatch(f, pattern):
                    files.append(
                        os.path.relpath(os.path.join(walk_root, f), base)
                    )
            for d in walk_dirs:
                dirs.append(
                    os.path.relpath(os.path.join(walk_root, d), base)
                )
    elif recursive:
        for walk_root, walk_dirs, filenames in os.walk(base):
            for f in filenames:
                if fnmatch.fnmatch(f, pattern):
                    files.append(
                        os.path.relpath(os.path.join(walk_root, f), base)
                    )
            for d in walk_dirs:
                dirs.append(
                    os.path.relpath(os.path.join(walk_root, d), base)
                )
    else:
        for entry in os.listdir(base):
            full = os.path.join(base, entry)
            if os.path.isfile(full) and fnmatch.fnmatch(entry, pattern):
                files.append(entry)
            elif os.path.isdir(full):
                dirs.append(entry)

    return {
        "success": True,
        "directory": directory,
        "files": sorted(files),
        "directories": sorted(dirs),
        "total_files": len(files),
        "total_dirs": len(dirs),
    }
