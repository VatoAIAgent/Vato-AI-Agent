"""Pure, stateless helpers for parsing AI responses in the atomic coordinator.

Extracted from `ui/main_window.py::_execute_atomic_file_operations` as a first
real pipeline slice. None of these helpers touch `self`; they are pure string /
dict transforms and can be tested in isolation.

The two compiled regexes (`XML_CALL_RE`, `XML_PARAM_RE`) are exposed so the
coordinator and any future pipeline phases reuse the same pattern definitions
and avoid re-compiling on every call.
"""

from __future__ import annotations

import base64
import hashlib
import logging
import re
import xml.etree.ElementTree as ET
from typing import Any

# Tool-name buckets used by `normalize_tool_params`. Defined once at module load.
_FILE_TOOLS = frozenset({"WRITE_FILE", "SEARCH_REPLACE", "READ_FILE", "BATCH_SEARCH_REPLACE"})
_SEARCH_TOOLS = frozenset({"SEARCH_SYMBOL", "FIND_REFERENCES"})
_CODE_TOOLS = frozenset({"PYTHON_SANDBOX", "RUN_TESTS"})
_TERMINAL_TOOLS = frozenset({"TERMINAL", "RUN_COMMAND", "GIT_STATUS", "GIT_DIFF"})

_FILE_PATH_ALIASES = ("path", "filepath", "file", "target_file")
_SYMBOL_ALIASES = ("symbol", "query", "name", "term", "search_term")
_CODE_ALIASES = ("code", "script", "python", "py")
_COMMAND_ALIASES = ("cmd", "terminal_command", "run", "script")
_SEARCH_ALIASES = ("find", "old", "search_text")
_REPLACE_ALIASES = ("new", "replace_text", "replacement")

# Response sanitization patterns, compiled once.
_AI_PREFIX_RE = re.compile(r"AI:\s*", re.IGNORECASE)
_THOUGHT_RE = re.compile(r"<thought>.*?</thought>", re.DOTALL | re.IGNORECASE)
_BAD_PARAM_NAME_RE = re.compile(
    r'<parameter\s+name=["\']param_name["\']>(.*?)</parameter>',
    re.DOTALL | re.IGNORECASE,
)

# Normalize direct tool tags (e.g. <SEARCH_REPLACE>...</SEARCH_REPLACE>)
# to canonical <invoke name="SEARCH_REPLACE">...</invoke> so the single
# XML_CALL_RE pattern handles both shapes without duplication.
_DIRECT_TOOL_TAG_RE = re.compile(
    r'<(WRITE_FILE|SEARCH_REPLACE|READ_FILE|SEARCH_SYMBOL|FIND_REFERENCES|AST_QUERY|SURPRISE_DETECTOR|WHY_TOOL|PROOF_TOOL|SIDE_EFFECT_TRACKER|PYTHON_SANDBOX|BATCH_SEARCH_REPLACE|TERMINAL|RUN_COMMAND|LIST_FILES|GIT_STATUS|GIT_DIFF|RUN_TESTS)\b[^>]*>(.*?)</\1>',
    re.DOTALL | re.IGNORECASE,
)

# XML shape patterns. Exposed as public module attributes so callers reuse them.
XML_CALL_RE = re.compile(
    r'<(?:call|invoke)\s+name=["\']([^"\']+)["\']>(.*?)</(?:call|invoke)>',
    re.DOTALL | re.IGNORECASE,
)
# DeepSeek v4/v4-flash sometimes emits <｜｜DSML｜｜ name="..."> instead of <parameter name="...">.
# The closing tag is usually still </parameter>, so we only need to recognise the opener.
XML_PARAM_RE = re.compile(
    r'<(?:parameter|｜｜DSML｜｜)\s+name=["\']([^"\']+)["\']>(.*?)'
    r'(?=</parameter>|</｜｜DSML｜｜>|<(?:parameter|｜｜DSML｜｜)\s+name=|</(?:call|invoke)>|$)',
    re.DOTALL | re.IGNORECASE,
)

# Raw pattern strings kept for call sites that still pass them as kwargs.
XML_CALL_PATTERN = XML_CALL_RE.pattern
XML_PARAM_PATTERN = XML_PARAM_RE.pattern

# Well-formed parameter payloads (explicit </parameter> closer). Used by
# sanitize_ai_response to mask payload contents so that response-level
# repair regexes (adjacent-tag fix, thought strip, echo strip, direct tool
# tag normalization) can never corrupt file contents inside WRITE_FILE /
# SEARCH_REPLACE parameters (inspector finding F1.1, 2026-07-14).
_PARAM_PAYLOAD_RE = re.compile(
    r'(<parameter\s+name=["\'][^"\']+["\']>)(.*?)(</parameter>)',
    re.DOTALL | re.IGNORECASE,
)
_PARAM_SENTINEL_PREFIX = "\x00VATO_PARAM_"
_PARAM_SENTINEL_SUFFIX = "\x00"


def _mask_param_payloads(text: str) -> tuple[str, list[str]]:
    """Replace parameter payloads with opaque sentinels; return (masked, payloads)."""
    payloads: list[str] = []

    def _repl(m: re.Match[str]) -> str:
        payloads.append(m.group(2))
        sentinel = f"{_PARAM_SENTINEL_PREFIX}{len(payloads) - 1}{_PARAM_SENTINEL_SUFFIX}"
        return f"{m.group(1)}{sentinel}{m.group(3)}"

    return _PARAM_PAYLOAD_RE.sub(_repl, text), payloads


def _unmask_param_payloads(text: str, payloads: list[str]) -> str:
    """Restore payloads captured by :func:`_mask_param_payloads`."""
    for idx, payload in enumerate(payloads):
        text = text.replace(
            f"{_PARAM_SENTINEL_PREFIX}{idx}{_PARAM_SENTINEL_SUFFIX}", payload, 1
        )
    return text


def sanitize_ai_response(full_response: str) -> str:
    """Strip model artifacts that break downstream XML parsing.

    - Removes leading/inline ``AI:`` prefix.
    - Strips ``<thought>...</thought>`` blocks.
    - Rewrites the common ``<parameter name="param_name">X</parameter>`` mistake
      into the canonical ``<parameter name="action">X</parameter>`` shape.
    - Normalizes direct tool tags (``<SEARCH_REPLACE>...</SEARCH_REPLACE>``)
      into canonical ``<invoke name="SEARCH_REPLACE">...</invoke>``.
    """
    if not full_response:
        return full_response
    # ── Stage 1: parameter tag-shape repairs (must run BEFORE masking so the
    # payload masker sees canonical <parameter ...>...</parameter> spans). ──
    # DeepSeek v4/v4-flash sometimes emits <｜｜DSML｜｜ name="..."> instead of <parameter name="...">.
    # It may also emit the closing counterpart </｜｜DSML｜｜> or a malformed <<｜｜DSML｜｜ opener.
    full_response = re.sub(
        r'<<｜｜DSML｜｜\s+name=["\']([^"\']+)["\']>',
        r'<parameter name="\1">',
        full_response,
    )
    full_response = re.sub(
        r'<｜｜DSML｜｜\s+name=["\']([^"\']+)["\']>',
        r'<parameter name="\1">',
        full_response,
    )
    full_response = re.sub(r"</｜｜DSML｜｜>", "</parameter>", full_response)
    # AI sometimes shortens </parameter> to </param> under token pressure.
    full_response = re.sub(r"</param>", "</parameter>", full_response)
    full_response = re.sub(r"<param\s+", "<parameter ", full_response)
    full_response = _BAD_PARAM_NAME_RE.sub(
        lambda m: f'<parameter name="action">{m.group(1)}</parameter>',
        full_response,
    )

    # ── Stage 2: mask parameter payloads so the response-level repairs below
    # can never rewrite file contents (F1.1 content-corruption fix). ──
    full_response, _masked_payloads = _mask_param_payloads(full_response)

    full_response = _AI_PREFIX_RE.sub("", full_response)
    full_response = _THOUGHT_RE.sub("", full_response)
    full_response = _DIRECT_TOOL_TAG_RE.sub(
        lambda m: f'<invoke name="{m.group(1).upper()}">{m.group(2)}</invoke>',
        full_response,
    )
    # AI sometimes emits an extra leading '<' before invoke/call tags under token pressure.
    full_response = re.sub(
        r'<<(?=(?:call|invoke)\s+name=)',
        '<',
        full_response,
    )
    # AI sometimes emits READ_FILE with a bare path instead of <parameter> tags.
    # E.g. <invoke name="READ_FILE">\n<project_alpha\\users.json>
    # Rewrite into canonical <parameter name="file_path"> form and close.
    # Guard: only rewrite when the invoke does NOT already contain a
    # <parameter name="file_path"> tag, otherwise dot-prefixed filenames like
    # .readonly_projects.json are truncated to the first dot segment (e.g. .readonly).
    full_response = re.sub(
        r'<invoke\s+name=["\']READ_FILE["\']>\s*'
        r'(?!.*<parameter\s+name=["\']file_path["\'])'
        r'([^<\n][^\n<>]*\.[a-zA-Z0-9]{1,8})\s*'
        r'</invoke>',
        r'<invoke name="READ_FILE">\n<parameter name="file_path">\1</parameter>\n</invoke>',
        full_response,
        flags=re.DOTALL | re.IGNORECASE,
    )
    # Phase 3A: General adjacent-tag boundary fix (</tag1><tag2> → </tag1>\n<tag2>)
    full_response = re.sub(
        r'</(\w+)><(\w+)',
        r'</\1>\n<\2',
        full_response,
    )
    # AI occasionally drops the opening '<' before invoke/call tags under
    # token pressure (e.g. "invoke name=" instead of "<invoke name=").
    # Also fix the "</invoke>invoke" duplicate-glitch where the opening '<'
    # is missing after a closing tag, which confuses downstream XML parsers.
    full_response = re.sub(
        r'</(invoke|call)>\s*?\n?\s*?(invoke|call)\s+name=',
        r'</\1>\n<\2 name=',
        full_response,
        flags=re.IGNORECASE,
    )
    full_response = re.sub(
        r'(?<!<)(invoke|call)\s+name=',
        r'<\1 name=',
        full_response,
    )
    # Strip AI echoes of prior tool result blocks.
    # These echoes are common after read-only turns and produce no-op
    # responses with zero actionable XML calls.
    # Two-pass: (1) strip echoes that precede an actionable tag,
    # (2) strip trailing echoes at the end of the response.
    _echo_markers = (
        "[TERMINAL_RESULT]",
        "[READ_FILE_RESULT]",
        "[SEARCH_SYMBOL_RESULT]",
        "[FIND_REFERENCES_RESULT]",
        "[AST_QUERY_RESULT]",
        "[SURPRISE_DETECTOR_RESULT]",
        "[WHY_TOOL_RESULT]",
        "[PROOF_TOOL_RESULT]",
        "[SIDE_EFFECT_TRACKER_RESULT]",
    )
    for _echo_marker in _echo_markers:
        full_response = re.sub(
            rf'{re.escape(_echo_marker)}[\s\S]*?(?=<invoke|<ALL_TASKS_COMPLETED|<TASK_COMPLETED)',
            '',
            full_response,
        )
        full_response = re.sub(
            rf'{re.escape(_echo_marker)}[\s\S]*$',
            '',
            full_response,
        )

    # ── Stage 3: restore masked parameter payloads byte-for-byte. ──
    full_response = _unmask_param_payloads(full_response, _masked_payloads)
    return full_response


def unwrap_cdata(value: str) -> str:
    """Return ``value`` without a surrounding ``<![CDATA[ ... ]]>`` wrapper.

    The original inline helper only looked at a leading wrapper; this preserves
    that exact behavior so extraction is a pure refactor.
    """
    if not value:
        return value
    v = value.strip()
    if v.startswith("<![CDATA["):
        v = v[len("<![CDATA[") :]
        if v.endswith("]]>"):
            v = v[: -len("]]>")]
        return v.strip("\n\r ")
    return value


def decode_base64_content(content: str) -> str:
    """Decode ``[BASE64:...]`` wrappers used by the model for binary-unsafe payloads.

    Mirrors the previous inline helper: on any decode failure returns the
    original content and emits a single info log so the call site keeps working.
    """
    if not content or not content.startswith("[BASE64:") or not content.endswith("]"):
        return content
    try:
        encoded = content[len("[BASE64:") : -1]
        return base64.b64decode(encoded).decode("utf-8")
    except (ValueError, UnicodeDecodeError, base64.binascii.Error) as err:  # type: ignore[attr-defined]
        logging.info("[atomic] Base64 decode failed, passing through: %s", err)
        return content


def normalize_tool_params(tool_name: str, params: dict[str, Any] | None) -> dict[str, Any]:
    """Translate AI parameter-name aliases to the canonical keys used by the coordinator.

    Pure: never mutates ``params`` and always returns a new dict.
    """
    normalized: dict[str, Any] = dict(params or {})
    tool_key = str(tool_name or "").strip().upper()

    if tool_key in _FILE_TOOLS and "file_path" not in normalized:
        for alias in _FILE_PATH_ALIASES:
            if alias in normalized and normalized.get(alias):
                normalized["file_path"] = normalized[alias]
                break

    if tool_key in _SEARCH_TOOLS and "symbol" not in normalized:
        for alias in _SYMBOL_ALIASES:
            if alias in normalized and normalized.get(alias):
                normalized["symbol"] = normalized[alias]
                break

    if tool_key == "AST_QUERY" and "query" not in normalized:
        for alias in ("query", "query_type", "expression", "target"):
            if alias in normalized and normalized.get(alias):
                normalized["query"] = normalized[alias]
                break
        if "file_path" not in normalized:
            for alias in _FILE_PATH_ALIASES:
                if alias in normalized and normalized.get(alias):
                    normalized["file_path"] = normalized[alias]
                    break

    if tool_key == "SURPRISE_DETECTOR":
        if "check" not in normalized:
            for alias in ("check", "expectation", "condition", "type"):
                if alias in normalized and normalized.get(alias):
                    normalized["check"] = normalized[alias]
                    break
        if "file_path" not in normalized:
            for alias in _FILE_PATH_ALIASES:
                if alias in normalized and normalized.get(alias):
                    normalized["file_path"] = normalized[alias]
                    break

    if tool_key == "WHY_TOOL":
        if "tool_call" not in normalized:
            for alias in ("tool_call", "tool", "action", "target"):
                if alias in normalized and normalized.get(alias):
                    normalized["tool_call"] = normalized[alias]
                    break
        if "reason" not in normalized:
            for alias in ("reason", "explanation", "justification"):
                if alias in normalized and normalized.get(alias):
                    normalized["reason"] = normalized[alias]
                    break

    if tool_key == "PROOF_TOOL":
        if "command" not in normalized:
            for alias in _COMMAND_ALIASES:
                if alias in normalized and normalized.get(alias):
                    normalized["command"] = normalized[alias]
                    break
        if "expectation" not in normalized:
            for alias in ("expectation", "expected", "assert"):
                if alias in normalized and normalized.get(alias):
                    normalized["expectation"] = normalized[alias]
                    break

    if tool_key == "SIDE_EFFECT_TRACKER":
        if "file_path" not in normalized:
            for alias in _FILE_PATH_ALIASES:
                if alias in normalized and normalized.get(alias):
                    normalized["file_path"] = normalized[alias]
                    break
        if "symbol" not in normalized:
            for alias in ("symbol", "name", "target"):
                if alias in normalized and normalized.get(alias):
                    normalized["symbol"] = normalized[alias]
                    break

    if tool_key in _CODE_TOOLS and "code" not in normalized:
        for alias in _CODE_ALIASES:
            if alias in normalized and normalized.get(alias):
                normalized["code"] = normalized[alias]
                break

    if tool_key in _TERMINAL_TOOLS and "command" not in normalized:
        for alias in _COMMAND_ALIASES:
            if alias in normalized and normalized.get(alias):
                normalized["command"] = normalized[alias]
                break

    if tool_key == "SEARCH_REPLACE":
        if "search" not in normalized:
            for alias in _SEARCH_ALIASES:
                if alias in normalized and normalized.get(alias):
                    normalized["search"] = normalized[alias]
                    break
        if "replace" not in normalized:
            for alias in _REPLACE_ALIASES:
                if alias in normalized and normalized.get(alias):
                    normalized["replace"] = normalized[alias]
                    break

    # Discovery / Git / Test aliases
    _DISCOVERY_ALIASES = ("directory", "dir", "folder", "path")
    if tool_key == "LIST_FILES" and "directory" not in normalized:
        for alias in _DISCOVERY_ALIASES:
            if alias in normalized and normalized.get(alias):
                normalized["directory"] = normalized[alias]
                break
        if "pattern" not in normalized and "glob" in normalized and normalized.get("glob"):
            normalized["pattern"] = normalized["glob"]
        if "recursive" not in normalized and "recurse" in normalized and normalized.get("recurse"):
            normalized["recursive"] = normalized["recurse"]
    if tool_key in ("GIT_STATUS", "GIT_DIFF") and "repo_path" not in normalized:
        for alias in _DISCOVERY_ALIASES:
            if alias in normalized and normalized.get(alias):
                normalized["repo_path"] = normalized[alias]
                break
    if tool_key == "GIT_DIFF" and "file_path" not in normalized:
        if "path" in normalized and normalized.get("path"):
            normalized["file_path"] = normalized["path"]
        if "file" in normalized and normalized.get("file"):
            normalized["file_path"] = normalized["file"]
    if tool_key == "RUN_TESTS" and "framework" not in normalized:
        if "test_framework" in normalized and normalized.get("test_framework"):
            normalized["framework"] = normalized["test_framework"]
        if "test_runner" in normalized and normalized.get("test_runner"):
            normalized["framework"] = normalized["test_runner"]

    return normalized


def detect_cross_invoke_dependencies(parsed_tool_calls: list[dict[str, Any]]) -> list[tuple[int, int, str]]:
    """Placeholder for cross-invoke dependency detection (barrier shadow mode).

    Returns an empty list until the full barrier pipeline is wired in.
    Each tuple is ``(dependent_idx, prerequisite_idx, reason)``.
    """
    return []


_POWERSHELL_EXTENSIONS: tuple[str, ...] = (".ps1", ".psm1", ".psd1")

# Typographic Unicode characters that frequently appear in AI-authored
# PowerShell scripts (SYNOPSIS / .DESCRIPTION comment blocks, narrative
# Write-Output strings) and break PowerShell 5.1's default ASCII / Win-1252
# parser with "invalid character" diagnostics that the model then keeps
# ignoring across turns. We replace them with their ASCII equivalents
# *only* for PowerShell file extensions; other languages tolerate the
# original characters and we don't want to silently mutate them.
_POWERSHELL_TYPOGRAPHIC_REPLACEMENTS: dict[str, str] = {
    "\u2010": "-",       # hyphen
    "\u2011": "-",       # non-breaking hyphen
    "\u2012": "-",       # figure dash
    "\u2013": "-",       # en-dash
    "\u2014": "-",       # em-dash
    "\u2015": "-",       # horizontal bar
    "\u2018": "'",       # left single quotation mark
    "\u2019": "'",       # right single quotation mark
    "\u201A": "'",       # single low-9 quotation
    "\u201B": "'",       # single high-reversed-9
    "\u201C": '"',       # left double quotation mark
    "\u201D": '"',       # right double quotation mark
    "\u201E": '"',       # double low-9 quotation
    "\u201F": '"',       # double high-reversed-9
    "\u2026": "...",     # horizontal ellipsis
    "\u00A0": " ",       # non-breaking space
    "\u2028": "\n",      # line separator
    "\u2029": "\n",      # paragraph separator
}


def sanitize_powershell_content(file_path: str, content: str) -> tuple[str, dict[str, int]]:
    """Replace typographic Unicode characters that break PowerShell parsing.

    Returns:
        ``(sanitized_content, counts)`` where ``counts`` maps each replaced
        character (as the original Unicode code point) to its replacement
        count. An empty ``counts`` dict means the content was untouched.

    Only applies to ``.ps1``, ``.psm1``, ``.psd1`` paths; other extensions
    pass through unchanged. The replacements are intentionally conservative
    and only touch characters that PowerShell 5.1 cannot parse outside of
    BOM-tagged UTF-8 files — they would surface as persistent diagnostics
    such as ``invalid character '–' (U+2013)`` after every WRITE_FILE.
    """
    if not content:
        return content, {}
    path_lower = str(file_path or "").strip().lower()
    if not path_lower.endswith(_POWERSHELL_EXTENSIONS):
        return content, {}
    counts: dict[str, int] = {}
    out = content
    for ch, replacement in _POWERSHELL_TYPOGRAPHIC_REPLACEMENTS.items():
        occurrences = out.count(ch)
        if occurrences:
            counts[ch] = occurrences
            out = out.replace(ch, replacement)
    return out, counts


def format_powershell_sanitize_summary(counts: dict[str, int]) -> str:
    """Render a one-line ``U+XXXX×N`` summary for ``sanitize_powershell_content`` counts."""
    if not counts:
        return ""
    parts = [f"U+{ord(ch):04X}\u00D7{count}" for ch, count in counts.items()]
    return ", ".join(parts)


# ──────────────────────────────────────────────────────────────────────────────
# Phase 1: Production-Grade Deterministic Pipeline
# Strict XML schema validation + canonicalization + at-most-once dedup
# ──────────────────────────────────────────────────────────────────────────────


class SchemaValidationError(Exception):
    """Raised when sanitized AI output fails strict XML schema validation.

    Attributes:
        message: Human-readable description of the violation.
        snippet: Up to 200 chars of the offending raw/sanitized text.
        tool_name: The tool name extracted before failure, or empty string.
    """

    def __init__(self, message: str, snippet: str = "", tool_name: str = "") -> None:
        super().__init__(message)
        self.snippet = snippet[:200]
        self.tool_name = tool_name


# Set of tool names we recognise as valid.
_VALID_TOOL_NAMES = frozenset({
    "WRITE_FILE", "SEARCH_REPLACE", "READ_FILE",
    "SEARCH_SYMBOL", "TERMINAL", "RUN_COMMAND",
    "LIST_FILES", "GIT_STATUS", "GIT_DIFF", "RUN_TESTS",
})

# Elements allowed inside <invoke> / <call>.
_VALID_INVOKE_CHILDREN = frozenset({"parameter", "｜｜DSML｜｜"})


def strict_parse_xml_calls(sanitized_response: str) -> list[dict[str, Any]]:
    """Two-pass Pass 2: strict XML parse after ``sanitize_ai_response``.

    Pass 1 (``sanitize_ai_response``) is defensive and never fails.
    Pass 2 (this function) validates the *canonical* XML structure using
    ``xml.etree.ElementTree`` and enforces:

    1. Every top-level ``<invoke>`` or ``<call>`` has a ``name`` attribute.
    2. The ``name`` is a known tool.
    3. Every child element is ``<parameter>`` (or the DSML alias).
    4. Every ``<parameter>`` has a ``name`` attribute.
    5. Unknown tags raise ``SchemaValidationError``.

    Returns:
        A list of dicts ``{"tool": str, "params": dict[str, str]}``.

    Raises:
        SchemaValidationError: On any structural violation.
    """
    if not sanitized_response:
        return []

    # Wrap in a synthetic root so ET can parse multiple top-level tags.
    wrapped = f"<root>{sanitized_response}</root>"
    try:
        root = ET.fromstring(wrapped)
    except ET.ParseError as exc:
        raise SchemaValidationError(
            f"Malformed XML after sanitization: {exc}",
            snippet=sanitized_response,
        ) from exc

    calls: list[dict[str, Any]] = []
    for child in root:
        tag = child.tag.lower()
        if tag not in ("invoke", "call"):
            # Skip non-invoke top-level noise (e.g. stray text, TODO_LIST)
            continue

        tool_name = (child.get("name") or "").strip().upper()
        if not tool_name:
            raise SchemaValidationError(
                "Missing 'name' attribute on <invoke> or <call> tag.",
                snippet=ET.tostring(child, encoding="unicode"),
            )
        if tool_name not in _VALID_TOOL_NAMES:
            raise SchemaValidationError(
                f"Unknown tool name: {tool_name!r}.",
                snippet=ET.tostring(child, encoding="unicode"),
                tool_name=tool_name,
            )

        params: dict[str, str] = {}
        for param in child:
            param_tag = param.tag.lower()
            if param_tag not in _VALID_INVOKE_CHILDREN:
                raise SchemaValidationError(
                    f"Unknown element <{param.tag}> inside <invoke name='{tool_name}'>.",
                    snippet=ET.tostring(param, encoding="unicode"),
                    tool_name=tool_name,
                )
            param_name = (param.get("name") or "").strip()
            if not param_name:
                raise SchemaValidationError(
                    "Missing 'name' attribute on <parameter>.",
                    snippet=ET.tostring(param, encoding="unicode"),
                    tool_name=tool_name,
                )
            # Extract text; ET collapses CDATA automatically.
            value = (param.text or "").strip()
            # Unwrap any residual CDATA wrapper that ET left as text.
            value = unwrap_cdata(value)
            params[param_name] = value

        calls.append({"tool": tool_name, "params": params})

    return calls


def canonicalize_tool_call(tool_call: dict[str, Any]) -> dict[str, Any]:
    """Return a deterministic, hashable representation of a single tool call.

    - Parameter keys are sorted alphabetically.
    - Tag names are upper-cased.
    - Values are stripped of trailing whitespace.
    """
    out: dict[str, Any] = {
        "tool": str(tool_call.get("tool", "")).strip().upper(),
        "params": {},
    }
    raw_params = tool_call.get("params") or {}
    for key in sorted(raw_params.keys()):
        out["params"][key] = str(raw_params[key]).rstrip()
    return out


def canonicalize_tool_calls(
    tool_calls: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[int]]:
    """Canonicalize a batch of tool calls and remove exact duplicates.

    Returns:
        ``(unique_calls, skipped_indices)`` where ``skipped_indices`` are the
        original indices that were dropped as duplicates.
    """
    seen_hashes: set[str] = set()
    unique: list[dict[str, Any]] = []
    skipped: list[int] = []

    for idx, call in enumerate(tool_calls):
        canonical = canonicalize_tool_call(call)
        # Deterministic JSON-serialised hash.
        payload = (
            canonical["tool"]
            + "|"
            + "|".join(f"{k}={canonical['params'][k]}" for k in sorted(canonical["params"]))
        )
        h = hashlib.sha256(payload.encode("utf-8")).hexdigest()
        if h in seen_hashes:
            skipped.append(idx)
            continue
        seen_hashes.add(h)
        unique.append(canonical)

    return unique, skipped


__all__ = [
    "XML_CALL_PATTERN",
    "XML_CALL_RE",
    "XML_PARAM_PATTERN",
    "XML_PARAM_RE",
    "canonicalize_tool_call",
    "canonicalize_tool_calls",
    "decode_base64_content",
    "detect_cross_invoke_dependencies",
    "format_powershell_sanitize_summary",
    "normalize_tool_params",
    "sanitize_ai_response",
    "sanitize_powershell_content",
    "strict_parse_xml_calls",
    "SchemaValidationError",
    "unwrap_cdata",
]
