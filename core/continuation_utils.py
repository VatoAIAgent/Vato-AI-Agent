import logging
import re
import os
from typing import Any, Dict, List, Optional, Tuple
from collections.abc import Callable, Iterable


# NOTE: Canonical form is `<TASK_COMPLETED index="N">text</TASK_COMPLETED>`.
# Some models (mirroring the `[✅ DONE]` / `[⏳ TODO]` TODO_LIST markers in
# followup prompts) emit the square-bracket / BBCode variant
# `[TASK_COMPLETED index="N"]text[/TASK_COMPLETED]`. The parser still accepts
# this shape solely to prevent silent task-drop failures, but every occurrence
# is logged as a compliance warning because the prompt declares it INVALID.
# The prompt still instructs models to prefer the angle-bracket form.
_TASK_COMPLETED_RE = re.compile(
    r'(?:<TASK_COMPLETED(?P<attrs_angle>\s[^>]*)?>(?P<body_angle>.*?)</TASK_COMPLETED>'
    r'|\[TASK_COMPLETED(?P<attrs_square>\s[^\]]*)?\](?P<body_square>.*?)\[/TASK_COMPLETED\])',
    re.DOTALL | re.IGNORECASE,
)
# Unclosed / label-style fallback: some models emit a single-line marker with
# NO closing tag, e.g. `[TASK_COMPLETED index="2"]index.html - Ana sayfa\n`.
# Without this tolerance, all 4 completions from such a turn silently dropped
# and the final `<ALL_TASKS_COMPLETED>` surfaced a bogus "5 eksik görev" warn
# (observed 2026-04-24, UO premium site build). Body terminates at first
# newline or next marker bracket. Only applied for spans not already covered
# by the closed-form regex above.
_TASK_COMPLETED_UNCLOSED_RE = re.compile(
    r'(?:<TASK_COMPLETED(?P<attrs_angle>\s[^>]*)?>(?P<body_angle>[^\r\n<]*?)(?=[\r\n]|<|\Z)'
    r'|\[TASK_COMPLETED(?P<attrs_square>\s[^\]]*)?\](?P<body_square>[^\r\n\[]*?)(?=[\r\n]|\[|\Z))',
    re.IGNORECASE,
)
_TASK_COMPLETED_INDEX_ATTR_RE = re.compile(
    r'''index\s*=\s*(?:"(\d+)"|'(\d+)'|(\d+))''',
    re.IGNORECASE,
)
# Implicit completion fallback: tasks whose description literally says
# "Emit X", "Print X", "Output X", etc. are considered done when X appears
# in the assistant response, even if the model forgets the formal
# <TASK_COMPLETED> tag. High-confidence, current-task-only guard to avoid
# false positives.
_EMIT_TASK_LEADERS_RE = re.compile(
    r'^\s*(emit|print|output|declare|write|state|report|send|show|display|'
    r'confirm|verify|produce|generate|return|yield)\s+',
    re.IGNORECASE,
)
_MARKER_ARTIFACT_RE = re.compile(
    r'([A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+\s*:\s*[A-Z0-9._/-]{2,64})',
    re.IGNORECASE,
)
_LOGGER = logging.getLogger(__name__)

_ALL_TASKS_COMPLETED_RE = re.compile(
    r'(?:'
    r'<ALL_TASKS_COMPLETED\s*/>'  # self-closing
    r'|<ALL_TASKS_COMPLETED>(.*?)</ALL_TASKS_COMPLETED>'  # angle with content (group 1)
    r'|<ALL_TASKS_COMPLETED>'  # angle opening only
    r'|\[ALL_TASKS_COMPLETED\](.*?)\[/ALL_TASKS_COMPLETED\]'  # square with content (group 2)
    r'|\[ALL_TASKS_COMPLETED\]'  # square opening only
    r')',
    re.DOTALL | re.IGNORECASE,
)
# DeepSeek v4/v4-flash sometimes emits <｜｜DSML｜｜> instead of <parameter>.
# These patterns accept both shapes as defense-in-depth.
_CALL_OPEN_RE = re.compile(r'<(?:call|invoke)\s+name=["\']([^"\']+)["\']>', re.IGNORECASE)
_PARAM_RE = re.compile(
    r'<(?:parameter|｜｜DSML｜｜)\s+name=["\']([^"\']+)["\']>(.*?)(?=</(?:parameter|｜｜DSML｜｜)>|<(?:parameter|｜｜DSML｜｜)\s+name=|</(?:call|invoke)>|$)',
    re.DOTALL | re.IGNORECASE,
)
_PLACEHOLDER_NAME_RE = re.compile(r'(\w+_(?:PLACEHOLDER|CONTENT))')
_HTML_COMMENT_PLACEHOLDER_RE = re.compile(r'<!--\s*([A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+)\s*-->')
_CODE_PLACEHOLDER_COMMENT_RE = re.compile(r'/\*\s*(\w+_PLACEHOLDER)\s*\*/')
_PYTHON_PLACEHOLDER_COMMENT_RE = re.compile(r'^\s*#\s*(\w+_PLACEHOLDER)\s*$', re.MULTILINE)


def _has_substantive_non_placeholder_code_content(content: str, extension: str) -> bool:
    text = content or ""
    if extension in {'.js', '.css'}:
        stripped = _CODE_PLACEHOLDER_COMMENT_RE.sub('', text)
    elif extension == '.py':
        stripped = _CODE_PLACEHOLDER_COMMENT_RE.sub('', text)
        stripped = _PYTHON_PLACEHOLDER_COMMENT_RE.sub('', stripped)
    else:
        stripped = text
    return bool(stripped.strip())


def extract_explicit_task_completions(full_response: str) -> List[str]:
    """Backward-compatible accessor: sadece görev metinlerini döner.

    Yeni kod için :func:`extract_explicit_task_completion_records` tercih edilmeli;
    orası `index` bilgisini de taşır. Bu wrapper eski çağıranları bozmamak için
    korunuyor.
    """
    return [str(record["text"]) for record in extract_explicit_task_completion_records(full_response)]


def extract_explicit_task_completion_records(full_response: str) -> List[Dict[str, object]]:
    """`<TASK_COMPLETED>` taglerini (opsiyonel `index="N"`) kayıt olarak çıkart.

    Returns:
        List[Dict]: her kayıt `{"text": str, "index": Optional[int]}` şeklindedir.
        `index` 1-tabanlıdır (kullanıcı/AI perspektifi). `None` ise sadece metin
        tabanlı eşleştirme yapılır.

    Hem kapanışlı (kanonik) hem de label-stili kapanışsız formu destekler:
        <TASK_COMPLETED index="2">text</TASK_COMPLETED>   (canonical)
        [TASK_COMPLETED index="2"]text[/TASK_COMPLETED]   (tolerated)
        [TASK_COMPLETED index="2"]text                     (tolerated, line-terminated)
    """
    response = full_response or ""
    records: List[Dict[str, object]] = []
    consumed_spans: List[Tuple[int, int]] = []
    # Pass 1: closed form (preferred, body may span newlines).
    for match in _TASK_COMPLETED_RE.finditer(response):
        attrs_blob = match.group("attrs_angle") or match.group("attrs_square") or ""
        body_raw = match.group("body_angle")
        is_square = False
        if body_raw is None:
            body_raw = match.group("body_square") or ""
            is_square = True
        body = body_raw.strip()
        consumed_spans.append(match.span())
        if not body:
            continue
        if is_square:
            _LOGGER.warning(
                "[FORMAT] Deprecated square-bracket TASK_COMPLETED from model; "
                "prompt compliance violated. Body: %s", body[:80]
            )
        index_value = _parse_task_completed_index(attrs_blob)
        records.append({"text": body, "index": index_value})
    # Pass 2: unclosed / label-style fallback. Skip positions already covered
    # by a closed-form match so we never double-count.
    for match in _TASK_COMPLETED_UNCLOSED_RE.finditer(response):
        start, end = match.span()
        if any(s <= start < e for s, e in consumed_spans):
            continue
        attrs_blob = match.group("attrs_angle") or match.group("attrs_square") or ""
        body_raw = match.group("body_angle")
        is_square = False
        if body_raw is None:
            body_raw = match.group("body_square") or ""
            is_square = True
        body = body_raw.strip()
        if not body:
            continue
        if is_square:
            _LOGGER.warning(
                "[FORMAT] Deprecated square-bracket TASK_COMPLETED from model; "
                "prompt compliance violated. Body: %s", body[:80]
            )
        index_value = _parse_task_completed_index(attrs_blob)
        records.append({"text": body, "index": index_value})
    return records


def _extract_emit_artifact(task_content: str) -> Optional[str]:
    """Extract the expected literal artifact from an emit-style task.

    Example:
        "Emit CONSISTENCY_RESTORED:true" -> "CONSISTENCY_RESTORED:true"
        "Print final summary" -> "final summary"

    Returns None if the task does not start with an emit/print/output verb or
    if the artifact is too short or too long to be a reliable signal.
    """
    text = str(task_content or "").strip()
    match = _EMIT_TASK_LEADERS_RE.match(text)
    if match:
        artifact = text[match.end():].strip()
        artifact = artifact.strip('"\'').strip(".:;")
        if 5 <= len(artifact) <= 120:
            return artifact

    # Fallback for marker-style output tasks that may not start with emit verbs,
    # e.g. "SADECE ...: CONSISTENCY_RESTORED:true".
    marker_match = _MARKER_ARTIFACT_RE.search(text)
    if marker_match:
        marker = marker_match.group(1).strip().strip('"\'').strip(".:;")
        if 8 <= len(marker) <= 120:
            return marker

    return None


def _response_contains_artifact(response: str, artifact: str) -> bool:
    """Check whether the artifact appears in the response.

    Tolerates whitespace and minor punctuation differences, but requires a
    literal or near-literal match to keep the confidence high.
    """
    if not response or not artifact:
        return False
    norm_response = re.sub(r"\s+", " ", response.lower()).strip()
    norm_artifact = re.sub(r"\s+", " ", artifact.lower()).strip()
    if norm_artifact in norm_response:
        return True
    # Truncated-stream tolerance: if the model starts emitting the artifact and
    # response ends with an ellipsis, accept a strong prefix match.
    if len(norm_artifact) >= 12 and ("..." in norm_response or "…" in norm_response):
        prefix_len = max(10, int(len(norm_artifact) * 0.65))
        if norm_artifact[:prefix_len] in norm_response:
            return True
    stripped_response = re.sub(r"[^\w:]", "", norm_response)
    stripped_artifact = re.sub(r"[^\w:]", "", norm_artifact)
    if stripped_artifact and stripped_artifact in stripped_response:
        return True
    return False


def detect_implicit_task_completion_records(
    full_response: str,
    active_tasks: List[Dict[str, Any]],
) -> List[Dict[str, object]]:
    """Detect pending tasks that are implicitly completed by the response.

    High-confidence fallback for emit/print/output/declare tasks where the AI
    produces the expected artifact but forgets the formal ``<TASK_COMPLETED>``
    tag. All pending emit-style tasks are considered, so the final signal/output
    task can be detected even when earlier meta-tasks are still pending. Only
    tasks whose description starts with an emit/print/output verb are checked,
    which keeps false positives low.

    Returns:
        List of records in the same shape as ``extract_explicit_task_completion_records``:
        ``{"text": str, "index": None, "implicit": True}``.
    """
    if not full_response or not active_tasks:
        return []

    records: List[Dict[str, object]] = []
    seen_contents: set[str] = set()
    for task in active_tasks:
        if task.get("completed"):
            continue
        task_content = str(task.get("content", "") or "").strip()
        if not task_content:
            continue
        if task_content in seen_contents:
            continue
        seen_contents.add(task_content)

        artifact = _extract_emit_artifact(task_content)
        if artifact and _response_contains_artifact(full_response, artifact):
            _LOGGER.info(
                "Implicit task completion detected: task=%r artifact=%r",
                task_content[:80],
                artifact[:80],
            )
            records.append({"text": task_content, "index": None, "implicit": True})

    return records


def _parse_task_completed_index(attrs_blob: str) -> Optional[int]:
    if not attrs_blob:
        return None
    index_match = _TASK_COMPLETED_INDEX_ATTR_RE.search(attrs_blob)
    if not index_match:
        return None
    raw_index = index_match.group(1) or index_match.group(2) or index_match.group(3)
    try:
        parsed = int(raw_index)
        if parsed >= 1:
            return parsed
    except (TypeError, ValueError):
        return None
    return None


# Prose success tokens that can stand in for a formal <ALL_TASKS_COMPLETED>
# when the model emits no tool calls and no XML completion tag.  These are
# intentionally narrow: only strong, unambiguous markers that a human reviewer
# would also read as "I am done".
_PROSE_ALL_TASKS_COMPLETED_TOKENS = (
    "ALL_TASKS_COMPLETED",
    "CONSISTENCY_RESTORED:true",
    "ALL_PROJECTS_ISOLATED_AND_CONSISTENT:true",
    "ALL_CHECKS_PASS",
    "ALL_CHECKS_PASS:true",
    "FINAL_VERIFICATION_COMPLETE",
    "TÜM GÖREVLER TAMAMLANDI",
    "ALL TASKS COMPLETED",
)


def extract_all_tasks_completed_message(full_response: str) -> Optional[str]:
    match = _ALL_TASKS_COMPLETED_RE.search(full_response or "")
    if not match:
        return None
    # Group 1 = angle-bracket body, Group 2 = square-bracket body (either may be None).
    body = match.group(1) if match.group(1) is not None else match.group(2)
    body = (body or "").strip()
    # Accept bare opening tags (e.g. <ALL_TASKS_COMPLETED>) as valid signals
    # when the regex matched an unclosed tag variant.
    if not body:
        return "ALL_TASKS_COMPLETED"
    return body


def extract_prose_all_tasks_completed_message(full_response: str) -> Optional[str]:
    """Detect a prose completion signal when the model forgets the XML tag.

    This is a strict fallback: only when the model explicitly emits one of the
    canonical success markers (e.g. ``CONSISTENCY_RESTORED:true``) do we treat
    the response as if ``<ALL_TASKS_COMPLETED/>`` had been sent.  The caller is
    expected to gate this on no tool calls and no formal XML completion signal.
    """
    if not full_response:
        return None
    response = full_response.strip()
    for token in _PROSE_ALL_TASKS_COMPLETED_TOKENS:
        # Tolerate whitespace around colon for boolean markers while keeping
        # word-boundary-like isolation for short tokens.
        if ":" in token:
            left, right = token.split(":", 1)
            escaped = re.escape(left) + r"\s*:\s*" + re.escape(right)
        else:
            escaped = re.escape(token)
        pattern = rf"(?:^|[\s\-–—]){escaped}(?:$|[\s\-–—.,;!])"
        if re.search(pattern, response, re.IGNORECASE):
            return "ALL_TASKS_COMPLETED"
    return None


# Task descriptions that look like deterministic state assertions and can be
# verified by inspecting the file system rather than requiring a formal tag.
_TASK_SR_RE = re.compile(
    r"SEARCH_REPLACE\s+['\"]?([^'\"\:\n]+)['\"]?\s*:\s*(.+?)\s*(?:→|->|to)\s*(.+)",
    re.IGNORECASE,
)
_TASK_WRITE_RE = re.compile(
    r"WRITE_FILE\s+['\"]?([^'\"\:\n]+)['\"]?",
    re.IGNORECASE,
)
_TASK_READ_RE = re.compile(
    r"READ_FILE\s+['\"]?([^'\"\:\n]+)['\"]?",
    re.IGNORECASE,
)


def _response_contains_read_file_result(response: str, file_path: str) -> bool:
    """Return True if a [READ_FILE_RESULT] block for file_path appears in response."""
    if not response or not file_path:
        return False
    norm_path = str(file_path).lower().replace("\\", "/").strip("./")
    # Match both [READ_FILE_RESULT] path and [READ_FILE_RESULT] path\n```...```
    pattern = re.compile(
        rf"\[READ_FILE_RESULT\]\s*[^\n]*{re.escape(norm_path)}[^\n]*",
        re.IGNORECASE,
    )
    return bool(pattern.search(response))


def detect_state_based_task_completion_records(
    full_response: str,
    active_tasks: List[Dict[str, Any]],
    read_file_fn: Callable[[str], Optional[str]],
) -> List[Dict[str, object]]:
    """Check pending tasks against actual file-system state.

    Only safe, deterministic patterns are handled.  This is intentionally
    narrower than the full task language: it covers the common case where the
    model performed the work (SEARCH_REPLACE, WRITE_FILE, READ_FILE) but forgot
    the formal ``<TASK_COMPLETED>`` tag.
    """
    records: List[Dict[str, object]] = []
    if not active_tasks or not read_file_fn:
        return records

    for task in active_tasks:
        if task.get("completed"):
            continue
        task_content = str(task.get("content", "") or "").strip()
        if not task_content:
            continue

        sr_match = _TASK_SR_RE.search(task_content)
        if sr_match:
            file_path = sr_match.group(1).strip()
            search = sr_match.group(2).strip()
            replace = sr_match.group(3).strip()
            try:
                content = read_file_fn(file_path)
                if content and search not in content and replace in content:
                    records.append({"text": task_content, "index": None, "implicit": True})
                    continue
            except Exception:
                pass

        wf_match = _TASK_WRITE_RE.search(task_content)
        if wf_match:
            file_path = wf_match.group(1).strip()
            try:
                if read_file_fn(file_path):
                    records.append({"text": task_content, "index": None, "implicit": True})
                    continue
            except Exception:
                pass

        rf_match = _TASK_READ_RE.search(task_content)
        if rf_match:
            file_path = rf_match.group(1).strip()
            if _response_contains_read_file_result(full_response, file_path):
                records.append({"text": task_content, "index": None, "implicit": True})
                continue

    return records


def extract_incomplete_tool_call(full_response: str) -> Optional[Dict[str, object]]:
    response = full_response or ""
    open_calls = list(_CALL_OPEN_RE.finditer(response))
    if not open_calls:
        return None

    close_count = len(re.findall(r'</(?:call|invoke)>', response, re.IGNORECASE))
    if len(open_calls) <= close_count:
        return None

    last_open = open_calls[-1]
    remaining = response[last_open.start():]
    if re.search(r'</(?:call|invoke)>', remaining, re.IGNORECASE):
        return None

    params: Dict[str, str] = {}
    for param_match in _PARAM_RE.finditer(remaining):
        params[param_match.group(1)] = param_match.group(2).strip()

    info: Dict[str, object] = {
        "tool_name": last_open.group(1).upper(),
        "params": params,
    }

    file_path = (params.get("file_path") or "").strip()
    if file_path:
        info["file_path"] = file_path

    placeholder_names: List[str] = []
    for field_name in ("search", "replace", "content"):
        field_value = params.get(field_name) or ""
        for placeholder_name in _PLACEHOLDER_NAME_RE.findall(field_value):
            if placeholder_name not in placeholder_names:
                placeholder_names.append(placeholder_name)
    if placeholder_names:
        info["placeholder_names"] = placeholder_names

    return info


def collect_unfilled_placeholders(
    written_files: Iterable[str],
    read_file: Callable[[str], Optional[str]],
) -> List[str]:
    unfilled: List[str] = []
    for filename in written_files:
        try:
            content = read_file(filename)
        except Exception:
            continue
        if not content:
            continue

        extension = os.path.splitext(str(filename or '').lower())[1]
        placeholders: List[str] = []

        code_placeholders = _CODE_PLACEHOLDER_COMMENT_RE.findall(content)
        if extension in {'.js', '.ts', '.jsx', '.tsx', '.css', '.py'}:
            if code_placeholders and not _has_substantive_non_placeholder_code_content(content, extension):
                placeholders.extend(code_placeholders)
        else:
            placeholders.extend(code_placeholders)

        python_placeholders = _PYTHON_PLACEHOLDER_COMMENT_RE.findall(content)
        if extension == '.py':
            if python_placeholders and not _has_substantive_non_placeholder_code_content(content, extension):
                placeholders.extend(python_placeholders)
        else:
            placeholders.extend(python_placeholders)

        placeholders += re.findall(r'<!--\s*(\w+_(?:PLACEHOLDER|CONTENT))\s*-->', content, re.IGNORECASE)
        for placeholder_name in placeholders:
            unfilled.append(f"{filename}: {placeholder_name}")
    return unfilled


def should_schedule_placeholder_continuation(
    full_response: str,
    written_files: Iterable[str],
    read_file: Callable[[str], Optional[str]],
    continuation_count: int,
    max_continuations: int = 12,
) -> Tuple[bool, List[str]]:
    if continuation_count >= max_continuations:
        return False, []

    unfilled = collect_unfilled_placeholders(written_files, read_file)
    completion_signal = extract_all_tasks_completed_message(full_response)
    if completion_signal is not None and not unfilled:
        return False, []
    return bool(unfilled), unfilled


def can_accept_completion_signal(
    written_files: Iterable[str],
    read_file: Callable[[str], Optional[str]],
) -> Tuple[bool, List[str]]:
    unfilled = collect_unfilled_placeholders(written_files, read_file)
    return not bool(unfilled), unfilled