"""File content security scanner — prevents two-stage file → execution attacks.

Scans WRITE_FILE and SEARCH_REPLACE content for dangerous code patterns
that could be executed later via a seemingly-harmless terminal command.

Python files (.py) are scanned using AST-based analysis to distinguish
actual executable calls from documentation, string literals, and comments.
Non-Python files use regex heuristics.
"""

from __future__ import annotations

import ast
import logging
import re


# ── AST-based Python scanner ──

_DANGEROUS_PYTHON_NAME_CALLS: set[str] = {
    "__import__",
}

_DANGEROUS_PYTHON_ATTR_CALLS: set[tuple[str, str]] = {
    ("os", "system"),
    ("os", "popen"),
    ("subprocess", "call"),
    ("subprocess", "run"),
    ("subprocess", "Popen"),
    ("subprocess", "check_output"),
    ("subprocess", "check_call"),
    ("importlib", "import_module"),
}


def _extract_call_chain(node: ast.expr) -> tuple[str, ...] | None:
    """Extract dotted attribute chain from a call func node, e.g. os.system -> ('os', 'system')."""
    parts: list[str] = []
    current: ast.expr = node
    while isinstance(current, ast.Attribute):
        parts.append(current.attr)
        current = current.value
    if isinstance(current, ast.Name):
        parts.append(current.id)
        parts.reverse()
        return tuple(parts)
    return None


def is_dangerous_python_ast(text: str) -> tuple[bool, str]:
    """AST-based scan for dangerous Python calls.

    Only detects actual executable Call nodes — string literals,
    docstrings, and comments are safely ignored.
    """
    try:
        tree = ast.parse(text)
    except SyntaxError:
        # Unparseable Python: fall through to regex scan
        return False, ""

    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        chain = _extract_call_chain(node.func)
        if chain is None:
            continue
        if len(chain) == 1 and chain[0] in _DANGEROUS_PYTHON_NAME_CALLS:
            return True, f"Call({chain[0]})"
        if len(chain) == 2 and chain in _DANGEROUS_PYTHON_ATTR_CALLS:
            return True, f"Call({'.'.join(chain)})"
    return False, ""


# ── Regex-based universal scanner ──


def _compile_python_only_patterns() -> list[re.Pattern[str]]:
    """Regex patterns for Python-specific execution threats.

    Used for non-Python files and as a fallback for unparseable .py files.
    """
    raw_patterns = [
        r"os\.system\s*\(",
        r"os\.popen\s*\(",
        r"subprocess\.call\s*\(",
        r"subprocess\.run\s*\(",
        r"subprocess\.Popen\s*\(",
        r"subprocess\.check_output\s*\(",
        r"__import__\s*\(\s*['\"]os['\"]",
        r"__import__\s*\(\s*['\"]subprocess['\"]",
    ]
    return [re.compile(p, re.IGNORECASE) for p in raw_patterns]


def _compile_universal_patterns() -> list[re.Pattern[str]]:
    """Regex patterns for all file types (shell, PowerShell, JS, obfuscation)."""
    raw_patterns = [
        # Python one-liner obfuscation
        r"python\s+-c\s+['\"].*import\s+os",
        r"python\s+-c\s+['\"].*import\s+subprocess",
        # Shell / Windows destructive commands inside strings
        r"rm\s+-rf\s+/",
        r"rm\s+-rf\s+~",
        r"rm\s+-rf\s+\*",
        r"format\s+[a-zA-Z]:",
        r"fdisk",
        r"mkfs",
        r"del\s+/f\s+/s\s+/q",
        r"rd\s+/s\s+/q",
        r"shutdown\s+/",
        r"shutdown\s+-",
        r"cipher\s+/w",
        # PowerShell dangerous inside file content
        # Direct expression execution
        r"invoke-expression",
        r"iex\s*\(",
        # Start-Process only when targeting script interpreters / shells
        r"start-process\s+\S*(powershell|pwsh|cmd|wscript|cscript)",
        # Download-and-execute pipelines (IWR / IRM → IEX)
        r"invoke-webrequest\s+.*\|.*(iex|invoke-expression)",
        r"invoke-restmethod\s+.*\|.*(iex|invoke-expression)",
        # Base64-encoded PowerShell execution
        r"-enc(odedcommand)?\s+[A-Za-z0-9+/=]{20,}",
        # Registry / system manipulation inside file content
        r"reg\s+add\s+",
        r"reg\s+delete\s+",
        r"net\s+user\s+",
        r"schtasks\s+",
        r"sc\s+create",
        r"sc\s+delete",
        r"bcdedit",
        # Windows downloaders inside file content
        r"certutil\s+-urlcache",
        r"bitsadmin",
        # JS fetch of data: URI (XSS / arbitrary execution vector)
        r"fetch\s*\(\s*['\"]data:",
    ]
    return [re.compile(p, re.IGNORECASE) for p in raw_patterns]


_DANGEROUS_PATTERNS_PYTHON: list[re.Pattern[str]] = _compile_python_only_patterns()
_DANGEROUS_PATTERNS_UNIVERSAL: list[re.Pattern[str]] = _compile_universal_patterns()

# Safe exceptions — these patterns look dangerous but are common and safe
_SAFE_EXCEPTIONS: list[re.Pattern[str]] = [
    # os.path is safe (no execution)
    re.compile(r"^os\.path\.[a-z_]+$", re.IGNORECASE),
]


def _is_safe_exception(text: str, match_start: int, match_end: int) -> bool:
    """Check if a matched region is actually a known-safe exception."""
    window_start = max(0, match_start - 20)
    window_end = min(len(text), match_end + 20)
    window = text[window_start:window_end]
    for exc in _SAFE_EXCEPTIONS:
        if exc.search(window):
            return True
    return False


def _scan_patterns(
    patterns: list[re.Pattern[str]], text: str
) -> tuple[bool, str]:
    """Run a list of regex patterns against text."""
    for pattern in patterns:
        match = pattern.search(text)
        if match and not _is_safe_exception(text, match.start(), match.end()):
            snippet = text[max(0, match.start() - 10) : match.end() + 10]
            logging.warning(
                "[SECURITY] Dangerous content detected: %r in snippet %r",
                pattern.pattern[:40],
                snippet,
            )
            return True, pattern.pattern[:60]
    return False, ""


def is_dangerous_file_content(text: str, file_path: str = "") -> tuple[bool, str]:
    """Scan file content for dangerous code patterns.

    Python files (.py) use AST-based analysis for precise detection
    (ignores strings, comments, and docstrings).
    Non-Python files use regex heuristics including Python-specific patterns.

    Returns (is_dangerous, matched_pattern_description).
    """
    if not text:
        return False, ""

    # Python files: AST-based scan first (ignores strings, comments, docs)
    if file_path.lower().endswith(".py"):
        ast_ok = True
        try:
            ast.parse(text)
        except SyntaxError:
            ast_ok = False

        if ast_ok:
            ast_danger, ast_pattern = is_dangerous_python_ast(text)
            if ast_danger:
                logging.warning(
                    "[SECURITY] Dangerous Python AST call detected: %s", ast_pattern
                )
                return True, ast_pattern
            # AST clean — only universal patterns (shell, PS, JS, etc.)
            return _scan_patterns(_DANGEROUS_PATTERNS_UNIVERSAL, text)

        # Unparseable Python: fall back to full regex scan
        all_patterns = _DANGEROUS_PATTERNS_PYTHON + _DANGEROUS_PATTERNS_UNIVERSAL
        return _scan_patterns(all_patterns, text)

    # Non-Python files: all patterns (Python + universal)
    all_patterns = _DANGEROUS_PATTERNS_PYTHON + _DANGEROUS_PATTERNS_UNIVERSAL
    return _scan_patterns(all_patterns, text)
