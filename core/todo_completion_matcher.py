from __future__ import annotations

import difflib
import re
from typing import Any


TODO_TASK_FILE_REGEX = re.compile(
    r'\b[a-z0-9_.\-/]+\.(?:'
    r'html|htm|css|scss|sass|less|styl|stylus|'
    r'js|mjs|cjs|jsx|ts|tsx|vue|svelte|'
    r'py|pyi|ipynb|'
    r'php|phtml|'
    r'json|jsonc|xml|yml|yaml|toml|ini|cfg|conf|config|env|'
    r'md|markdown|txt|rst|'
    r'sh|bat|cmd|ps1|'
    r'sql|sqlite|db|sqlite3|csv|tsv|'
    r'rb|go|rs|java|c|cpp|h|hpp|cs|swift|kt|scala|dart|lua|pl|r|'
    r'svg|png|jpg|jpeg|gif|webp|ico|'
    r'dockerfile|gitignore|gitattributes|lock'
    r')\b'
)

TODO_DOTFILE_REGEX = re.compile(
    r'(?<![a-z0-9_])(?:[a-z0-9_.\-/]*/)?\.[a-z0-9][a-z0-9_.-]{1,80}(?![a-z0-9_])',
    re.IGNORECASE,
)


def extract_todo_task_filenames(text: str) -> set[str]:
    if not text:
        return set()

    lowered = text.lower()
    raw: set[str] = set(TODO_TASK_FILE_REGEX.findall(lowered))
    raw.update(TODO_DOTFILE_REGEX.findall(lowered))
    names: set[str] = set()
    for hit in raw:
        names.add(hit)
        bare = hit.replace('\\', '/').rsplit('/', 1)[-1]
        if bare:
            names.add(bare)
    return names


def find_completed_todo_task_match(
    items: list[dict[str, Any]],
    task_description: str,
    *,
    task_index: int | None = None,
) -> dict[str, Any] | None:
    if task_index is not None:
        try:
            idx_int = int(task_index)
        except (TypeError, ValueError):
            idx_int = 0
        if 1 <= idx_int <= len(items):
            candidate = items[idx_int - 1]
            if candidate.get('completed', False):
                return candidate

    description_norm = str(task_description or '').lower().strip()
    if not description_norm:
        return None

    task_files = extract_todo_task_filenames(description_norm)
    for item in items:
        if not item.get('completed', False):
            continue
        content_norm = str(item.get('content', '') or '').lower().strip()
        if not content_norm:
            continue
        if task_files:
            item_files = extract_todo_task_filenames(content_norm)
            if task_files & item_files:
                return item
            continue
        if description_norm == content_norm:
            return item
        if description_norm in content_norm or content_norm in description_norm:
            return item
    return None


def find_incomplete_todo_task_match(
    items: list[dict[str, Any]],
    task_description: str,
    *,
    task_index: int | None = None,
) -> dict[str, Any] | None:
    if task_index is not None:
        try:
            idx_int = int(task_index)
        except (TypeError, ValueError):
            idx_int = 0
        if 1 <= idx_int <= len(items):
            return items[idx_int - 1]

    description_norm = str(task_description or '').lower().strip()
    if not description_norm:
        return None

    task_files = extract_todo_task_filenames(description_norm)
    best_match: dict[str, Any] | None = None
    best_ratio = 0.0

    for item in items:
        if item.get('completed', False):
            continue
        item_content = str(item.get('content', '') or '').lower().strip()
        if not item_content:
            continue

        if task_files:
            item_files = extract_todo_task_filenames(item_content)
            if not item_files:
                continue
            file_overlap = task_files.intersection(item_files)
            if not file_overlap:
                continue
            exact_file_match = task_files == item_files
            ratio = 1.0 if exact_file_match else 0.98
            if ratio > best_ratio:
                best_match = item
                best_ratio = ratio
            if exact_file_match:
                break
            continue

        if description_norm in item_content or item_content in description_norm:
            return item

        ratio = difflib.SequenceMatcher(None, description_norm, item_content).ratio()
        if ratio > best_ratio and ratio > 0.4:
            best_ratio = ratio
            best_match = item

    return best_match