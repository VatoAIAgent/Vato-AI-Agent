from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any
from collections.abc import Iterable, Sequence


SYSTEM_FOLLOWUP_REASONS: dict[str, str] = {
    "Proceed to the next task.": "next_task",
    "Sıradaki göreve geç.": "next_task",
    "Blocked required file retry.": "blocked_retry",
    "Validation blockers remain.": "validation_repair",
    "Validation repair requires": "validation_repair",
    "Validation repair needs": "validation_repair",
    "Validation repair mode": "validation_repair",
    "Your previous response was cut off": "truncation_recovery",
    "TERMINAL loop detected.": "loop_recovery",
    "Terminal command executed. Continue.": "terminal_continue",
    "Dosya yazımı başarılı oldu": "write_success_continue",
    "File read completed.": "read_success_continue",
    "Error: File not found:": "file_not_found_recovery",
    "Continue.": "generic_continue",
}

CONTINUATION_REASON_GUIDANCE: dict[str, str] = {
    "next_task": "Continue because the previous step is complete or should be skipped; move directly to the next incomplete task.",
    "blocked_retry": "Continue with a safer retry path; avoid repeating the blocked write or read pattern unchanged.",
    "validation_repair": "Continue in validation repair mode; focus only on the failing target and clear blockers before finalizing.",
    "truncation_recovery": "Continue from the last reliable point after truncation; advance to the next task instead of restarting completed work or rewriting finished files.",
    "loop_recovery": "Continue with a changed strategy; change approach instead of repeating the same looped command or no-progress pattern.",
    "terminal_continue": "Continue after the terminal step by using the command result to choose the next focused read, edit, or report action.",
    "write_success_continue": "Continue after a successful write by advancing to the next required task instead of rewriting the same file.",
    "read_success_continue": "Continue using the freshly read file context; prefer an exact anchored edit instead of another blind read.",
    "file_not_found_recovery": "Continue by creating the missing target if appropriate or by discovering the correct path before writing again.",
    "generic_continue": "Continue from the current state without restarting the plan or repeating already completed work.",
}

SYSTEM_FOLLOWUP_PREFIXES: tuple[str, ...] = tuple(SYSTEM_FOLLOWUP_REASONS.keys())

SYSTEM_FOLLOWUP_EXACT_PROMPTS: frozenset[str] = frozenset(
    {
        # English
        "File read. Continue.",
        "Error: File not found.",
        # Turkish
        "Dosyayı okudun, devam et.",
        "Hata: Dosya bulunamadı.",
        # German
        "Datei gelesen. Weiter.",
        "Fehler: Datei nicht gefunden.",
        "Weiter.",
        "Mach weiter.",
        # French
        "Fichier lu. Continuer.",
        "Erreur: Fichier non trouvé.",
        "Continue.",
        "Continuez.",
    }
)

SYSTEM_FOLLOWUP_EXACT_REASONS: dict[str, str] = {
    "File read. Continue.": "read_success_continue",
    "Error: File not found.": "file_not_found_recovery",
    "Dosyayı okudun, devam et.": "read_success_continue",
    "Hata: Dosya bulunamadı.": "file_not_found_recovery",
    "Datei gelesen. Weiter.": "read_success_continue",
    "Fehler: Datei nicht gefunden.": "file_not_found_recovery",
    "Fichier lu. Continuer.": "read_success_continue",
    "Erreur: Fichier non trouvé.": "file_not_found_recovery",
    "Weiter.": "generic_continue",
    "Mach weiter.": "generic_continue",
    "Continue.": "generic_continue",
    "Continuez.": "generic_continue",
}

VALIDATION_REPAIR_PREFIXES: tuple[str, ...] = (
    "Validation blockers remain.",
    "Validation repair requires",
    "Validation repair needs",
    "Validation repair mode",
)

BLOCKER_INVENTORY: dict[str, tuple[str, ...]] = {
    "safety": (
        "shared completion gate",
        "followup target scope",
        "blocked required file retry",
    ),
    "validation": (
        "validation blockers remain",
        "validation repair requires",
        "validation checkpoint",
        "verification command still reports failures",
    ),
    "anti_loop": (
        "consecutive system followups",
        "duplicate write skip",
        "terminal pending followup queue",
    ),
    "legacy_workaround": (
        "placeholder execution guard",
        "followup locked target file",
        "placeholder state migration helper",
    ),
}


@dataclass(frozen=True)
class FollowupPromptClassification:
    is_system_followup: bool
    followup_type: str | None = None
    continuation_reason: str = ""


def describe_continuation_reason(reason: str) -> str:
    normalized_reason = str(reason or "").strip().lower()
    if not normalized_reason:
        return ""
    return CONTINUATION_REASON_GUIDANCE.get(
        normalized_reason,
        "Continue from the current state without restarting completed work.",
    )


def classify_followup_prompt(prompt: str) -> FollowupPromptClassification:
    text = str(prompt or "")
    is_system_followup = text.startswith(SYSTEM_FOLLOWUP_PREFIXES) or text in SYSTEM_FOLLOWUP_EXACT_PROMPTS
    followup_type = "validation_repair" if text.startswith(VALIDATION_REPAIR_PREFIXES) else None

    continuation_reason = ""
    if is_system_followup:
        for prefix, reason in SYSTEM_FOLLOWUP_REASONS.items():
            if text.startswith(prefix):
                continuation_reason = reason
                break
        if not continuation_reason and text in SYSTEM_FOLLOWUP_EXACT_REASONS:
            continuation_reason = SYSTEM_FOLLOWUP_EXACT_REASONS[text]
        if not continuation_reason and followup_type == "validation_repair":
            continuation_reason = "validation_repair"
        if not continuation_reason:
            continuation_reason = "generic_continue"

    return FollowupPromptClassification(
        is_system_followup=is_system_followup,
        followup_type=followup_type,
        continuation_reason=continuation_reason,
    )


def determine_placeholder_followup_mode(
    *,
    has_unfilled_placeholders: bool,
    has_pending_validation_issues: bool,
    last_blocked_write_reason: str,
    last_blocked_search_replace_reason: str,
    last_validation_read_block_reason: str,
    next_placeholder: str,
    last_placeholder_block_reason: str,
) -> str:
    if not has_unfilled_placeholders:
        return "fill"
    if has_pending_validation_issues:
        return "repair"
    if str(last_blocked_write_reason or "").strip():
        return "repair"
    if str(last_blocked_search_replace_reason or "").strip():
        return "repair"
    if str(last_validation_read_block_reason or "").strip():
        return "repair"
    placeholder_name = next_placeholder.split(": ", 1)[-1] if ": " in next_placeholder else next_placeholder
    if "JS_PLACEHOLDER" in placeholder_name and str(last_placeholder_block_reason or "").strip():
        return "repair"
    return "fill"


def get_request_spec_shared_files(spec: Any) -> tuple[list[str], list[str], list[str]]:
    if not spec or not getattr(spec, "is_active", False):
        return [], [], []

    def _normalize_paths(paths: Iterable[str]) -> list[str]:
        normalized: list[str] = []
        for path in paths or []:
            clean = str(path or "").strip().lower()
            if clean:
                normalized.append(clean)
        return normalized

    html_files = _normalize_paths(getattr(spec, "required_html_files", []) or [])
    css_files = _normalize_paths(getattr(spec, "shared_css_files", []) or [])
    js_files = _normalize_paths(getattr(spec, "shared_js_files", []) or [])
    return html_files, css_files, js_files


def get_repair_working_set_files(
    *,
    primary_target: str,
    html_files: Sequence[str],
    css_files: Sequence[str],
    js_files: Sequence[str],
    blocker_files: Iterable[str],
    missing_required_files: Iterable[str],
    is_placeholder_continuation: bool,
) -> set[str]:
    allowed: set[str] = set()
    target = str(primary_target or "").strip().lower()
    if target:
        allowed.add(target)

    allowed.update(_normalize_path_set(blocker_files))
    allowed.update(_normalize_path_set(missing_required_files))

    if target.endswith(".js"):
        allowed.update(_normalize_path_set(html_files))
        allowed.update(_normalize_path_set(css_files))
    elif target.endswith(".css"):
        allowed.update(_normalize_path_set(html_files))
        allowed.update(_normalize_path_set(js_files))
    elif target.endswith((".html", ".htm")):
        allowed.update(_normalize_path_set(css_files))
        allowed.update(_normalize_path_set(js_files))

    if is_placeholder_continuation:
        allowed.update(_normalize_path_set(html_files))
        if target.endswith(".js"):
            allowed.update(_normalize_path_set(css_files))

    return {path for path in allowed if path}


def get_followup_allowed_target_files(
    *,
    is_system_followup: bool,
    primary_target: str,
    orchestration_mode_label: str,
    repair_working_set: Iterable[str],
) -> set[str]:
    if not is_system_followup:
        return set()
    target = str(primary_target or "").strip().lower()
    if not target:
        return set()
    if str(orchestration_mode_label or "").strip().lower() == "repair":
        repair_files = _normalize_path_set(repair_working_set)
        return repair_files or {target}
    return {target}


def is_followup_file_in_allowed_scope(file_path: str, allowed_files: Iterable[str]) -> bool:
    normalized = str(file_path or "").strip().lower()
    if not normalized:
        return False
    normalized_allowed = _normalize_path_set(allowed_files)
    if normalized in normalized_allowed:
        return True
    # Basename fallback yalnızca allowed listesi tek elemanlı ise güvenlidir.
    # Aksi halde src/index.js ile tests/index.js çakışır ve AI yanlış dosyaya
    # yazabilir. Birden çok dosya varsa tam yol eşleşmesi zorunludur.
    if len(normalized_allowed) != 1:
        return False
    basename = os.path.basename(normalized)
    return any(os.path.basename(path) == basename for path in normalized_allowed)


def _normalize_path_set(paths: Iterable[str]) -> set[str]:
    normalized: set[str] = set()
    for path in paths or []:
        clean = str(path or "").strip().lower()
        if clean:
            normalized.add(clean)
    return normalized


# ═══════════════════════════════════════════════════════════════════════════════
# Declarative intent → tool permission matrix
# ═══════════════════════════════════════════════════════════════════════════════
INTENT_TOOL_POLICY: dict[str, dict[str, bool]] = {
    # intent          → {tool_key: allowed}
    "chat":            {"READ_FILE": True, "WRITE_FILE": False, "SEARCH_REPLACE": False, "SEARCH_SYMBOL": True, "FIND_REFERENCES": True, "AST_QUERY": True, "SURPRISE_DETECTOR": True, "WHY_TOOL": True, "PROOF_TOOL": False, "SIDE_EFFECT_TRACKER": True, "PYTHON_SANDBOX": False, "BATCH_SEARCH_REPLACE": False, "TERMINAL": False, "LIST_FILES": True, "GIT_STATUS": False, "GIT_DIFF": False, "RUN_TESTS": False},
    "analyze_explain": {"READ_FILE": True, "WRITE_FILE": False, "SEARCH_REPLACE": False, "SEARCH_SYMBOL": True, "FIND_REFERENCES": True, "AST_QUERY": True, "SURPRISE_DETECTOR": True, "WHY_TOOL": True, "PROOF_TOOL": False, "SIDE_EFFECT_TRACKER": True, "PYTHON_SANDBOX": False, "BATCH_SEARCH_REPLACE": False, "TERMINAL": False, "LIST_FILES": True, "GIT_STATUS": False, "GIT_DIFF": False, "RUN_TESTS": False},
    "edit":            {"READ_FILE": True, "WRITE_FILE": True, "SEARCH_REPLACE": True, "SEARCH_SYMBOL": True, "FIND_REFERENCES": True, "AST_QUERY": True, "SURPRISE_DETECTOR": True, "WHY_TOOL": True, "PROOF_TOOL": True, "SIDE_EFFECT_TRACKER": True, "PYTHON_SANDBOX": True, "BATCH_SEARCH_REPLACE": True, "TERMINAL": True, "LIST_FILES": True, "GIT_STATUS": True, "GIT_DIFF": True, "RUN_TESTS": True},
    "create":          {"READ_FILE": True, "WRITE_FILE": True, "SEARCH_REPLACE": True, "SEARCH_SYMBOL": True, "FIND_REFERENCES": True, "AST_QUERY": True, "SURPRISE_DETECTOR": True, "WHY_TOOL": True, "PROOF_TOOL": True, "SIDE_EFFECT_TRACKER": True, "PYTHON_SANDBOX": True, "BATCH_SEARCH_REPLACE": True, "TERMINAL": True, "LIST_FILES": True, "GIT_STATUS": True, "GIT_DIFF": True, "RUN_TESTS": True},
    "test_run":        {"READ_FILE": True, "WRITE_FILE": True, "SEARCH_REPLACE": True, "SEARCH_SYMBOL": True, "FIND_REFERENCES": True, "AST_QUERY": True, "SURPRISE_DETECTOR": True, "WHY_TOOL": True, "PROOF_TOOL": True, "SIDE_EFFECT_TRACKER": True, "PYTHON_SANDBOX": True, "BATCH_SEARCH_REPLACE": True, "TERMINAL": True, "LIST_FILES": True, "GIT_STATUS": True, "GIT_DIFF": True, "RUN_TESTS": True},
    "debug_fix":       {"READ_FILE": True, "WRITE_FILE": True, "SEARCH_REPLACE": True, "SEARCH_SYMBOL": True, "FIND_REFERENCES": True, "AST_QUERY": True, "SURPRISE_DETECTOR": True, "WHY_TOOL": True, "PROOF_TOOL": True, "SIDE_EFFECT_TRACKER": True, "PYTHON_SANDBOX": True, "BATCH_SEARCH_REPLACE": True, "TERMINAL": True, "LIST_FILES": True, "GIT_STATUS": True, "GIT_DIFF": True, "RUN_TESTS": True},
}


def is_tool_allowed_for_intent(tool_name: str, intent: str) -> bool:
    """Lookup whether a tool is permitted for the given intent.

    Unknown intents default to permissive (all True) so the system
    degrades gracefully when intent detection is uncertain.
    RUN_COMMAND is treated as an alias for TERMINAL.
    """
    tool_key = str(tool_name or "").strip().upper()
    if tool_key == "RUN_COMMAND":
        tool_key = "TERMINAL"
    intent_key = str(intent or "").strip().lower()
    mapping = INTENT_TOOL_POLICY.get(intent_key)
    if mapping is None:
        return True
    return bool(mapping.get(tool_key, True))