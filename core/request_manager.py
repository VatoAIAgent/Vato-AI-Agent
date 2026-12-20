"""
Request Manager - User intent'ini parse et ve doğru stratejiye yönlendir
Search stratejisi: AST Index → Regex → Vector (fallback)
"""
from typing import Dict, List, Optional, Tuple, Any
from enum import Enum
import re


ROLE_SELECTION_ALIASES = {
    "": "auto",
    "auto": "auto",
    "chat": "chat",
    "builder": "builder",
    "analyze": "analyze_explain",
    "analyse": "analyze_explain",
    "analyze_explain": "analyze_explain",
    "debug": "debug_fix",
    "debug_fix": "debug_fix",
    "repair": "debug_fix",
    "test": "test_run",
    "test_run": "test_run",
    "create": "create",
    "edit": "edit",
}

ROLE_SELECTION_LABELS = {
    "auto": "Auto",
    "chat": "Chat",
    "builder": "Builder",
    "analyze_explain": "Analyze",
    "debug_fix": "Debug/Fix",
    "test_run": "Test/Run",
    "create": "Create",
    "edit": "Edit",
}

MANUAL_ROLE_TO_PRIMARY_INTENT = {
    "chat": "chat",
    "analyze_explain": "analyze_explain",
    "edit": "edit",
    "debug_fix": "debug_fix",
    "test_run": "test_run",
    "create": "create",
    "builder": "create",
}


def normalize_chat_role_selection(value: Any) -> str:
    raw = str(value or "").strip().lower()
    return ROLE_SELECTION_ALIASES.get(raw, "auto")


def get_chat_role_selector_options() -> List[str]:
    return ["Auto", "Chat", "Analyze", "Edit", "Debug/Fix", "Test/Run", "Create"]


def format_chat_role_selection(value: Any) -> str:
    canonical = normalize_chat_role_selection(value)
    return ROLE_SELECTION_LABELS.get(canonical, "Auto")


class PrimaryIntent(Enum):
    CHAT = "chat"
    CREATE = "create"
    EDIT = "edit"
    DEBUG_FIX = "debug_fix"
    TEST_RUN = "test_run"
    ANALYZE_EXPLAIN = "analyze_explain"


class IntentMode(Enum):
    CHAT = "chat"
    BUILDER = "builder"


class SearchStrategy(Enum):
    """Search stratejileri (sırası önemli)"""
    AST_INDEX = 1      # ⚡ Anında (exact match)
    REGEX_SEARCH = 2   # ⚡ Hızlı (pattern match)
    VECTOR_SEARCH = 3  # 🧠 Yavaş ama semantik (opsiyonel)


class RequestIntent:
    """Parsed user intent"""
    def __init__(
        self,
        raw_text: str,
        target: Optional[str] = None,
        action: str = "help",  # "help", "refactor", "debug", "create", vb
        context_level: str = "minimal",  # "minimal", "moderate", "full"
        primary_intent: str = PrimaryIntent.CHAT.value,
        confidence: float = 0.5,
        secondary_intents: Optional[List[str]] = None,
        mode: str = IntentMode.CHAT.value,
        requires_tools: bool = False,
        needs_terminal: bool = False,
        read_only: bool = True,
        from_scratch: bool = False,
        existing_project: bool = True,
        multi_file: bool = False,
        should_plan: bool = False,
        should_validate: bool = False,
        should_modify_files: bool = False,
        should_run_tests: bool = False,
        needs_clarification: bool = False,
        role_selection: str = "auto",
        role_selection_mode: str = "auto",
        resolution_source: str = "auto_detected",
        auto_detected_intent: str = "",
        auto_detected_mode: str = "",
        auto_confidence: float = 0.0,
        carried_intent_from_history: bool = False,
        last_action_type: str = "",
        last_error_state: bool = False,
        recent_user_messages: Optional[List[str]] = None,
    ):
        self.raw_text = raw_text
        self.target = target  # Function/class name
        self.action = action
        self.context_level = context_level
        self.primary_intent = primary_intent
        self.confidence = confidence
        self.secondary_intents = secondary_intents or []
        self.mode = mode
        self.requires_tools = requires_tools
        self.needs_terminal = needs_terminal
        self.read_only = read_only
        self.from_scratch = from_scratch
        self.existing_project = existing_project
        self.multi_file = multi_file
        self.should_plan = should_plan
        self.should_validate = should_validate
        self.should_modify_files = should_modify_files
        self.should_run_tests = should_run_tests
        self.needs_clarification = needs_clarification
        self.role_selection = role_selection
        self.role_selection_mode = role_selection_mode
        self.resolution_source = resolution_source
        self.auto_detected_intent = auto_detected_intent
        self.auto_detected_mode = auto_detected_mode
        self.auto_confidence = auto_confidence
        self.carried_intent_from_history = carried_intent_from_history
        self.last_action_type = last_action_type
        self.last_error_state = last_error_state
        self.recent_user_messages = list(recent_user_messages or [])
    
    def __repr__(self) -> str:
        return (
            f"Intent(primary={self.primary_intent}, action={self.action}, target={self.target}, "
            f"context={self.context_level}, mode={self.mode}, confidence={self.confidence:.2f})"
        )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "raw_text": self.raw_text,
            "target": self.target,
            "action": self.action,
            "context_level": self.context_level,
            "primary_intent": self.primary_intent,
            "confidence": self.confidence,
            "secondary_intents": list(self.secondary_intents),
            "mode": self.mode,
            "requires_tools": self.requires_tools,
            "needs_terminal": self.needs_terminal,
            "read_only": self.read_only,
            "from_scratch": self.from_scratch,
            "existing_project": self.existing_project,
            "multi_file": self.multi_file,
            "should_plan": self.should_plan,
            "should_validate": self.should_validate,
            "should_modify_files": self.should_modify_files,
            "should_run_tests": self.should_run_tests,
            "needs_clarification": self.needs_clarification,
            "role_selection": self.role_selection,
            "role_selection_mode": self.role_selection_mode,
            "resolution_source": self.resolution_source,
            "auto_detected_intent": self.auto_detected_intent,
            "auto_detected_mode": self.auto_detected_mode,
            "auto_confidence": self.auto_confidence,
            "carried_intent_from_history": self.carried_intent_from_history,
            "last_action_type": self.last_action_type,
            "last_error_state": self.last_error_state,
            "recent_user_messages": list(self.recent_user_messages),
        }


def _coerce_intent_state(intent_state: Any) -> Dict[str, Any]:
    if isinstance(intent_state, RequestIntent):
        return intent_state.to_dict()
    if isinstance(intent_state, dict):
        return dict(intent_state)
    return {}


def _coerce_recent_messages(value: Any, limit: int = 3) -> List[str]:
    if not value:
        return []
    items: List[str] = []
    if isinstance(value, (list, tuple)):
        for entry in value:
            text = str(entry or "").strip()
            if text:
                items.append(text)
    elif isinstance(value, str):
        text = value.strip()
        if text:
            items.append(text)
    if limit > 0:
        return items[-limit:]
    return items


def _derive_action_type_from_intent_state(intent_state: Any) -> str:
    state = _coerce_intent_state(intent_state)
    if bool(state.get("needs_terminal")) or bool(state.get("should_run_tests")):
        return "run_commands"
    if bool(state.get("should_modify_files")):
        return "modify_code"
    return "explain_only"


def _dedupe_intents(values: List[str], primary_intent: str) -> List[str]:
    normalized_primary = str(primary_intent or "").strip().lower()
    deduped: List[str] = []
    for value in values:
        candidate = str(value or "").strip().lower()
        if not candidate or candidate == normalized_primary or candidate in deduped:
            continue
        deduped.append(candidate)
    return deduped


def _derive_intent_execution_state(primary_intent: str, base_state: Any = None) -> Dict[str, Any]:
    state = _coerce_intent_state(base_state)
    normalized = str(primary_intent or "chat").strip().lower() or "chat"
    secondary_intents = _dedupe_intents(
        [str(intent or "") for intent in (state.get("secondary_intents") or [])],
        normalized,
    )
    should_run_tests = bool(state.get("should_run_tests")) or normalized == PrimaryIntent.TEST_RUN.value
    should_modify_files = bool(state.get("should_modify_files")) or normalized in {
        PrimaryIntent.CREATE.value,
        PrimaryIntent.EDIT.value,
        PrimaryIntent.DEBUG_FIX.value,
    }
    should_validate = bool(state.get("should_validate")) or normalized in {
        PrimaryIntent.CREATE.value,
        PrimaryIntent.EDIT.value,
        PrimaryIntent.DEBUG_FIX.value,
        PrimaryIntent.ANALYZE_EXPLAIN.value,
    }
    should_plan = bool(state.get("should_plan")) or normalized in {
        PrimaryIntent.CREATE.value,
        PrimaryIntent.DEBUG_FIX.value,
        PrimaryIntent.ANALYZE_EXPLAIN.value,
    }
    needs_terminal = bool(state.get("needs_terminal")) or normalized == PrimaryIntent.TEST_RUN.value
    read_only = normalized in {PrimaryIntent.CHAT.value, PrimaryIntent.ANALYZE_EXPLAIN.value}
    requires_tools = normalized != PrimaryIntent.CHAT.value
    mode = IntentMode.CHAT.value if normalized == PrimaryIntent.CHAT.value else IntentMode.BUILDER.value

    if normalized == PrimaryIntent.TEST_RUN.value and PrimaryIntent.DEBUG_FIX.value in secondary_intents:
        should_modify_files = True

    return {
        "primary_intent": normalized,
        "secondary_intents": secondary_intents,
        "mode": mode,
        "requires_tools": requires_tools,
        "needs_terminal": needs_terminal,
        "read_only": read_only,
        "should_plan": should_plan,
        "should_validate": should_validate,
        "should_modify_files": should_modify_files,
        "should_run_tests": should_run_tests,
    }


def _looks_like_short_followup(text: str) -> bool:
    normalized = str(text or "").strip().lower()
    if not normalized:
        return False
    words = re.findall(r"\S+", normalized)
    if len(normalized) <= 80 or len(words) <= 8:
        return True
    return bool(re.search(
        r"^(devam et|continue|sürdür|simdi|şimdi|bunu|şunu|onu|burayı|orayı|aynı|tekrar|yeniden|hallet|run it|do it|"
        r"weiter|mach weiter|weiterarbeiten|jetzt|gleich|dieselbe|nochmal|erneut|"
        r"continuez|continuer|poursuivre|maintenant|ceci|cela|ici|là|même|encore|refaire)\b",
        normalized,
        re.IGNORECASE,
    ))


def _should_carry_forward_previous_intent(
    user_text: str,
    detected_state: Any,
    previous_intent_state: Any,
) -> bool:
    detected = _coerce_intent_state(detected_state)
    previous = _coerce_intent_state(previous_intent_state)
    previous_primary = str(previous.get("primary_intent") or "").strip().lower()
    if not previous_primary:
        return False
    if str(detected.get("from_scratch") or "").strip().lower() in {"1", "true", "yes"}:
        return False
    if not _looks_like_short_followup(user_text):
        return False

    detected_primary = str(detected.get("primary_intent") or "chat").strip().lower()
    detected_confidence = float(detected.get("confidence") or 0.0)
    # Aynı intent ve yeterince yüksek confidence → yeni detected intent'i kullan (carry forward yapma)
    if detected_primary == previous_primary and detected_confidence >= 0.55:
        return False
    # Farklı bir intent tespit edildi ve confidence yeterince yüksek → yeni intent'i kullan
    if detected_primary != previous_primary and detected_confidence >= 0.50:
        return False
    return True


def _intent_from_state(state: Dict[str, Any]) -> RequestIntent:
    return RequestIntent(
        raw_text=str(state.get("raw_text") or ""),
        target=state.get("target"),
        action=str(state.get("action") or "help"),
        context_level=str(state.get("context_level") or "minimal"),
        primary_intent=str(state.get("primary_intent") or PrimaryIntent.CHAT.value),
        confidence=float(state.get("confidence") or 0.0),
        secondary_intents=list(state.get("secondary_intents") or []),
        mode=str(state.get("mode") or IntentMode.CHAT.value),
        requires_tools=bool(state.get("requires_tools")),
        needs_terminal=bool(state.get("needs_terminal")),
        read_only=bool(state.get("read_only", True)),
        from_scratch=bool(state.get("from_scratch")),
        existing_project=bool(state.get("existing_project", True)),
        multi_file=bool(state.get("multi_file")),
        should_plan=bool(state.get("should_plan")),
        should_validate=bool(state.get("should_validate")),
        should_modify_files=bool(state.get("should_modify_files")),
        should_run_tests=bool(state.get("should_run_tests")),
        needs_clarification=bool(state.get("needs_clarification")),
        role_selection=str(state.get("role_selection") or "auto"),
        role_selection_mode=str(state.get("role_selection_mode") or "auto"),
        resolution_source=str(state.get("resolution_source") or "auto_detected"),
        auto_detected_intent=str(state.get("auto_detected_intent") or ""),
        auto_detected_mode=str(state.get("auto_detected_mode") or ""),
        auto_confidence=float(state.get("auto_confidence") or 0.0),
        carried_intent_from_history=bool(state.get("carried_intent_from_history")),
        last_action_type=str(state.get("last_action_type") or ""),
        last_error_state=bool(state.get("last_error_state")),
        recent_user_messages=list(state.get("recent_user_messages") or []),
    )


def build_intent_policy(intent_state: Any) -> Dict[str, Any]:
    from core.orchestration_policy import INTENT_TOOL_POLICY

    state = _coerce_intent_state(intent_state)
    primary_intent = str(state.get("primary_intent") or "edit").strip().lower()
    confidence = float(state.get("confidence") or 0.5)
    secondary_intents = [
        str(intent or "").strip().lower()
        for intent in (state.get("secondary_intents") or [])
        if str(intent or "").strip()
    ]

    # Pull tool permissions from the declarative matrix; default to permissive
    # for unknown intents so the system degrades gracefully.
    tool_map = INTENT_TOOL_POLICY.get(primary_intent, {})
    policy = {
        "intent": primary_intent,
        "confidence": confidence,
        "secondary_intents": secondary_intents,
        "target": str(state.get("target") or "").strip(),
        "should_plan": bool(state.get("should_plan")),
        "should_validate": bool(state.get("should_validate")),
        "needs_clarification": bool(state.get("needs_clarification")),
        "allow_read": bool(tool_map.get("READ_FILE", True)),
        "allow_write": bool(tool_map.get("WRITE_FILE", True)),
        "allow_search_replace": bool(tool_map.get("SEARCH_REPLACE", True)),
        "allow_batch_search_replace": bool(tool_map.get("BATCH_SEARCH_REPLACE", True)),
        "allow_search_symbol": bool(tool_map.get("SEARCH_SYMBOL", True)),
        "allow_python_sandbox": bool(tool_map.get("PYTHON_SANDBOX", True)),
        "allow_terminal": bool(tool_map.get("TERMINAL", True)),
    }

    return policy


def build_intent_prompt_hints(intent_state: Any) -> str:
    state = _coerce_intent_state(intent_state)
    if not state:
        return ""

    lines = []
    target = str(state.get("target") or "").strip()
    secondary = [str(intent or "").strip().lower() for intent in (state.get("secondary_intents") or []) if str(intent or "").strip()]

    if target:
        lines.append(f"ACTIVE TARGET: {target}")
    if secondary:
        lines.append("SECONDARY INTENTS: " + ", ".join(secondary))
    if state.get("should_plan"):
        lines.append("EXECUTION HINT: Briefly plan the work before making multi-step changes.")
    if state.get("should_validate"):
        lines.append("EXECUTION HINT: Validate edits or results before claiming completion.")
    if str(state.get("primary_intent") or "").strip().lower() == "test_run" and "debug_fix" in secondary:
        lines.append("EXECUTION ORDER: Run or inspect failing tests first, then apply the smallest necessary fix.")
        lines.append("COMPLETION RULE: After any fix, rerun a verification command before claiming completion.")

    return "\n".join(lines)


def build_intent_clarification_message(intent_state: Any) -> str:
    """Deprecated: clarification on low-confidence intent is suppressed.

    The system now proceeds with the best-guess intent automatically.
    This function is kept as a no-op shim for backward compatibility.
    """
    return ""


def command_looks_like_verification(command: str) -> bool:
    command_text = str(command or "").strip().lower()
    if not command_text:
        return False

    verification_patterns = [
        r"\bpytest\b",
        r"\bpython\s+-m\s+pytest\b",
        r"\bpython\s+-m\s+unittest\b",
        r"\bpython\s+-m\s+unittest\s+discover\b",
        r"\bruff\b",
        r"\bpython\s+-m\s+ruff\b",
        r"\bpyright\b",
        r"\bpython\s+-m\s+pyright\b",
        r"\bnpm\s+(run\s+)?test\b",
        r"\byarn\s+test\b",
        r"\bpnpm\s+test\b",
        r"\bgo\s+test\b",
        r"\bcargo\s+test\b",
        r"\bdotnet\s+test\b",
        r"\bmvn\s+test\b",
        r"\bgradle\s+test\b",
        r"\brun_quality_gate\.bat\b",
        r"\brun_evals\.bat\b",
        r"\bverify\b",
    ]
    return any(re.search(pattern, command_text, re.IGNORECASE) for pattern in verification_patterns)


def classify_verification_output(
    command: str,
    text: str,
    tag: str = "output",
    previous_status: str = "",
    exit_code: int | None = None,
    completed: bool = False,
) -> str:
    """Classify a chunk of verification command output.

    The classifier is outcome-first: when the terminal process has completed
    and an exit code is available, the exit code is authoritative. Text pattern
    matching is used only while the process is still running or the exit code is
    unavailable.

    Success patterns that explicitly report zero failures/errors (for example
    ``0 errors``, ``0 failed`` or ``10 passed, 0 failed``) are evaluated
    *before* generic failure patterns, so benign zero-failure summaries are not
    misclassified as failures.
    """
    if not command_looks_like_verification(command):
        return str(previous_status or "").strip().lower()

    line = str(text or "").strip().lower()
    current = str(previous_status or "").strip().lower()

    # Outcome-first: a completed process with a known exit code is authoritative.
    # A non-zero exit code cannot be masked by a success-looking line, and a
    # zero exit code cannot be masked by stray failure-looking text.
    if completed or exit_code is not None:
        if exit_code == 0:
            return "passed"
        if exit_code is not None:
            return "failed"
        # Completed but exit code unavailable -> keep last known state.
        return current or "running"

    if not line:
        return current or "running"

    # Strong success patterns: explicit zero-failure/error reports and
    # well-known tool summary lines. Checked before generic failure patterns.
    strong_success_patterns = [
        r"^ok$",
        r"\ball checks passed\b",
        r"\ball tests passed\b",
        r"\bbuild succeeded\b",
        r"\bsuccess(?:ful)?\b",
        r"\b0\s+errors?\b",
        r"\b0\s+failed\b",
        r"\b0\s+failures?\b",
        r"\d+\s+passed,\s*0\s+failed\b",
        r"\d+\s+passed\s+in\s+",
    ]
    if current != "failed" and any(
        re.search(pattern, line, re.IGNORECASE) for pattern in strong_success_patterns
    ):
        return "passed"

    failure_patterns = [
        r"\bfailed\b",
        r"\bfailures\b",
        r"\berrors?\b",
        r"\btraceback\b",
        r"\bassertionerror\b",
        r"\bexception\b",
        r"\bbuild failed\b",
    ]
    if any(re.search(pattern, line, re.IGNORECASE) for pattern in failure_patterns):
        return "failed"

    # Weak success patterns (e.g. a standalone "passed") do not override a
    # previously observed failure but can promote a running execution to passed.
    weak_success_patterns = [
        r"\bpassed\b",
    ]
    if current != "failed" and any(
        re.search(pattern, line, re.IGNORECASE) for pattern in weak_success_patterns
    ):
        return "passed"

    return current or "running"


def task_text_indicates_verification(task_text: str) -> bool:
    """Return True if a task description denotes a verification/test/check step.

    Verification-class tasks must have a *passing* verification command on the
    current file generation before they can be marked completed. Used by the
    per-task completion gate to block hallucinated 'all green' summaries that
    ignore a failing verification output the user can still see.

    Detection is keyword-based on the lowered task text; the keyword set is
    intentionally narrow so that ordinary edit/create tasks are not affected.
    The standalone word "test" is matched cautiously via word-boundary to
    avoid false positives on words like "fastest" or "context".
    """
    from core.i18n_task_keywords import (
        detect_task_language,
        get_verification_keywords,
        task_text_matches_category,
    )

    text = str(task_text or "").strip().lower()
    if not text:
        return False
    lang = detect_task_language(text)
    if any(keyword in text for keyword in get_verification_keywords(lang)):
        return True
    # Explicit read/verify keywords (check, dogrula, goster, read, show)
    # are also treated as verification-class tasks by the completion gate.
    if task_text_matches_category(text, lang, "read"):
        return True
    # "test" as a standalone word (run tests, write test, test suite, etc.).
    if re.search(r"\btest(?:s|ing|ed|run)?\b", text):
        return True
    return False


def task_text_indicates_signal_output(task_text: str) -> bool:
    """Return True if a task description is a signal-output meta-task.

    These tasks ask the model to produce a *protocol signal* or *summary* as
    their deliverable (e.g. "Output ALL_PROJECTS_ISOLATED_AND_CONSISTENT if
    consistent").  When the actual signal (`<ALL_TASKS_COMPLETED>`) is
    already present in the response, the task is inherently satisfied.

    Detection requires BOTH a signal-verb keyword (output/emit/çıktı/yaz) AND
    an ALL_CAPS protocol token so that ordinary write/edit tasks are not
    caught.
    """
    from core.i18n_task_keywords import detect_task_language, get_signal_output_keywords

    original_text = str(task_text or "").strip()
    if not original_text:
        return False
    text = original_text.lower()
    lang = detect_task_language(text)
    has_signal_verb = any(keyword in text for keyword in get_signal_output_keywords(lang))
    if not has_signal_verb:
        return False
    has_all_caps_signal = bool(re.search(r"\b[A-Z][A-Z0-9_]+[A-Z0-9_]*\b", original_text))
    return has_all_caps_signal


def is_verification_task_completion_blocked(
    task_text: str,
    verification_status: str,
    verification_generation: int,
    file_change_generation: int,
) -> str:
    """Return a blocker reason if a verification-class TASK_COMPLETED must be refused.

    Returns:
        Empty string if the completion is allowed.
        A non-empty human-readable reason if the completion must be refused.

    Block conditions:
      - Task description is verification-class (see
        :func:`task_text_indicates_verification`).
      - A verification command was started for the current file generation
        (``verification_generation >= file_change_generation``).
      - No passing result has been observed yet (status is not ``"passed"``).

    Stale failures (``verification_generation < file_change_generation``) and
    fresh sessions with no verification command queued never block.
    """
    if not task_text_indicates_verification(task_text):
        return ""
    try:
        v_gen = int(verification_generation or 0)
        f_gen = int(file_change_generation or 0)
    except (TypeError, ValueError):
        return ""
    if v_gen < f_gen:
        # Verification result is stale (predates the latest file changes).
        return ""

    status = str(verification_status or "").strip().lower()
    if status == "passed":
        return ""
    if status == "failed":
        return (
            "Verification-class task completion refused: latest verification "
            "command still reports failures. Re-run the verification after the "
            "fix and only mark this task complete when it actually passes."
        )

    # status is "running" or empty: a verification command was started for
    # the current generation but its result has not been observed yet.
    if v_gen == 0 and f_gen == 0:
        # Fresh session, no file changes and no verification command queued.
        return ""
    return (
        "Verification-class task completion refused: a verification/test "
        "command was started for the current code generation but its result "
        "has not been observed yet. Wait for the terminal output to confirm "
        "pass/fail before marking this task complete."
    )


def build_intent_completion_blockers(
    intent_state: Any,
    file_change_generation: int,
    last_validation_generation: int,
    last_verification_generation: int,
    last_verification_status: str = "",
) -> List[str]:
    state = _coerce_intent_state(intent_state)
    if not state:
        return []

    blockers: List[str] = []
    current_generation = max(0, int(file_change_generation or 0))
    validation_generation = max(0, int(last_validation_generation or 0))
    verification_generation = max(0, int(last_verification_generation or 0))
    verification_status = str(last_verification_status or "").strip().lower()
    primary_intent = str(state.get("primary_intent") or "").strip().lower()
    secondary = {
        str(intent or "").strip().lower()
        for intent in (state.get("secondary_intents") or [])
        if str(intent or "").strip()
    }

    # Only require validation checkpoint for intents that genuinely involve
    # post-edit verification (debug_fix, test_run). Pure creation/analysis
    # tasks should not be blocked just because validation hasn't run.
    requires_validation_checkpoint = (
        primary_intent in ("debug_fix", "test_run")
        or "debug_fix" in secondary
        or "test_run" in secondary
    )
    if (
        requires_validation_checkpoint
        and bool(state.get("should_validate"))
        and current_generation > validation_generation
    ):
        blockers.append("Intent policy: latest file changes have not passed a validation checkpoint yet.")

    hybrid_test_fix = (
        (primary_intent == "test_run" and "debug_fix" in secondary)
        or (primary_intent == "debug_fix" and "test_run" in secondary)
    )
    # FIX: If no verification was ever attempted (generation 0 and empty status),
    # don't block completion. The user workflow may not involve any test command.
    no_verification_ever_attempted = (
        verification_generation == 0 and verification_status == ""
    )
    if hybrid_test_fix and not no_verification_ever_attempted and current_generation > verification_generation:
        blockers.append("Intent policy: latest fix has not been re-verified by a test/verification command yet.")
    elif hybrid_test_fix and verification_status == "failed":
        blockers.append("Intent policy: latest verification command still reports failures.")

    return blockers


def should_require_verification_before_edit(intent_state: Any, last_verification_status: str) -> bool:
    # Keep intent classification and verification tracking for analytics,
    # but do not block edits based on role/intent.
    return False


def should_auto_trigger_repair_followup(
    intent_state: Any,
    last_verification_status: str,
    last_verification_generation: int,
    file_change_generation: int,
) -> bool:
    """Return True if failed verification should auto-trigger repair followup."""
    state = _coerce_intent_state(intent_state)
    if not state:
        return False

    primary_intent = str(state.get("primary_intent") or "").strip().lower()
    secondary = {
        str(intent or "").strip().lower()
        for intent in (state.get("secondary_intents") or [])
        if str(intent or "").strip()
    }
    hybrid_test_fix = (primary_intent == "test_run" and "debug_fix" in secondary) or (
        primary_intent == "debug_fix" and "test_run" in secondary
    )

    verification_status = str(last_verification_status or "").strip().lower()
    if verification_status != "failed":
        return False

    # Only trigger if verification was after latest file changes
    v_gen = int(last_verification_generation or 0)
    f_gen = int(file_change_generation or 0)
    if v_gen < f_gen:
        return False  # verification outdated, not from latest changes

    return hybrid_test_fix


def should_block_continuation_on_passed_verification(
    intent_state: Any,
    last_verification_status: str,
    last_verification_generation: int,
    file_change_generation: int,
) -> bool:
    """Return True if passed verification should block unnecessary continuation."""
    state = _coerce_intent_state(intent_state)
    if not state:
        return False

    primary_intent = str(state.get("primary_intent") or "").strip().lower()
    secondary = {
        str(intent or "").strip().lower()
        for intent in (state.get("secondary_intents") or [])
        if str(intent or "").strip()
    }
    hybrid_test_fix = (primary_intent == "test_run" and "debug_fix" in secondary) or (
        primary_intent == "debug_fix" and "test_run" in secondary
    )

    verification_status = str(last_verification_status or "").strip().lower()
    if verification_status != "passed":
        return False

    # Only block if verification was after latest file changes
    v_gen = int(last_verification_generation or 0)
    f_gen = int(file_change_generation or 0)
    if v_gen < f_gen:
        return False  # verification outdated

    return hybrid_test_fix


def build_adaptive_intent_hint(intent_state: Any, violation_tracker: Any = None) -> str:
    """Deprecated: adaptive intent hints based on violation tracking are suppressed.

    The system now proceeds with the best-guess intent automatically.
    Kept as a no-op shim for backward compatibility.
    """
    return ""


class RequestManager:
    """
    User request'ini parse et ve akıllı şekilde işle
    Intent extraction + Search strategy selection
    """
    
    def __init__(self):
        from core.i18n_task_keywords import INTENT_KEYWORDS

        # Build intent patterns from i18n registry + keep legacy EN+TR regexes
        # for backward compatibility with existing scoring logic.
        _i18n_intent_patterns: dict[str, list[str]] = {}
        for _lang, _intents in INTENT_KEYWORDS.items():
            for _intent_name, _keywords in _intents.items():
                if _keywords:
                    _kw_pattern = "|".join(re.escape(kw) for kw in _keywords)
                    _i18n_intent_patterns.setdefault(_intent_name, []).append(_kw_pattern)

        def _merge_patterns(base_patterns: list[str], intent_name: str) -> list[str]:
            merged = list(base_patterns)
            _i18n_patts = _i18n_intent_patterns.get(intent_name, [])
            for _ip in _i18n_patts:
                # i18n keywords are injected as a broad word-boundary fallback
                merged.append(r"\b(" + _ip + r")\b")
            return merged

        # Intent patterns (action -> regex)
        self.action_patterns = {
            "refactor": [
                r"refactor|improve|optimize|clean|rewrite|simplify|"
                r"refactor|optimieren|bereinigen|refactor|optimiser|nettoyer",
            ],
            "debug": [
                r"debug|error|bug|fix|why|problem|issue|"
                r"debuggen|fehler|beheben|warum|probleme|"
                r"deboguer|erreur|corriger|pourquoi|probleme",
            ],
            "create": [
                r"create|write|implement|new function|new class|"
                r"erstellen|schreiben|implementieren|neue funktion|neue klasse|"
                r"creer|ecrire|implementer|nouvelle fonction|nouvelle classe",
            ],
            "explain": [
                r"explain|what|how|what does|what is|describe|"
                r"erklaren|was|wie|was macht|beschreiben|"
                r"expliquer|quoi|comment|que fait|decrire",
            ],
            "test": [
                r"test|unit test|pytest|write.*test|"
                r"testen|unit test|pytest|"
                r"tester|unit test|pytest",
            ],
            "help": [
                r"help|suggestion|idea|what should|"
                r"hilfe|vorschlag|idee|was sollte|"
                r"aide|suggestion|idee|que devrais",
            ]
        }
        self.intent_patterns = {
            PrimaryIntent.CHAT: _merge_patterns([
                r"\b(sence|fikir|planlayalım|brainstorm|sohbet)\b",
                r"\b(hangisi daha iyi|ne önerirsin|ne dersin|tavsiye)\b",
                r"\b(karşılaştır|fark(ı)? nedir|hangisini seçmeliyim)\b",
            ], "intent_chat"),
            PrimaryIntent.CREATE: _merge_patterns([
                r"\b(oluştur|create|build|generate|implement|scaffold)\b",
                r"\b(yap|yaz|oluştur|kur|geliştir|hazırla|tasarla|kodla)\w*\s+(bir\s+)?(uygulama|app|site|website|api|backend|frontend|script|bot|oyun|tool|servis|modül)\b",
                r"\b(uygulama|app|site|website|api|backend|frontend|script|bot|oyun|tool|servis|modül)\b.*\b(yap(ar)?\s*mısın|yapabilir\s+misin|yazar\s+mısın|yazabilir\s+misin|oluştur(ur)?\s+musun)\b",
                r"\b(benim\s+için)\b.*\b(yap|oluştur|yaz|geliştir|kur)\w*\b",
                r"\b(başla(yalım)?|başlat|start a|start building)\b",
                r"\b(proje kur|setup|set up|spin up|bootstrap|create a new|start a new)\b",
            ], "intent_create"),
            PrimaryIntent.EDIT: _merge_patterns([
                r"\b(ekle|güncelle|düzenle|değiştir|refactor|cleanup|optimize|iyileştir|kaldır|sil|taşı|rename|yeniden adlandır)\w*\b",
                r"\b(ekler|günceller|düzenler|değiştirir|iyileştirir|optimize eder|kaldırır|siler|taşır)\s+mısın\b",
                r"\b(ekle|güncelle|düzenle|değiştir|iyileştir|optimize|refactor)\w*\s+(bir\s+)?(özellik|feature|buton|menü|ayar|config|endpoint|api|fonksiyon|class|ui|arayüz|sayfa|tema|css|style)\b",
            ], "intent_edit"),
            PrimaryIntent.DEBUG_FIX: _merge_patterns([
                r"\b(düzelt|fix|debug|çöz)\w*\b",
                r"\b(hata|bug|issue|exception|traceback|stack trace|crash|çök|don|timeout)\w*\b",
                r"\b(hata veriyor|çalışmıyor|açılmıyor|bozuldu|kırıldı|patlıyor)\b",
            ], "intent_debug"),
            PrimaryIntent.TEST_RUN: _merge_patterns([
                r"\b(test et|testleri çalıştır|çalıştır|run|pytest|unittest|verify)\b",
                r"\b(build al|build et|derle|compile|paketle|package|release)\b",
                r"\b(run_quality_gate\.bat|run_evals\.bat)\b",
                r"\b(smoke\s+test|unit\s+test|integration\s+test|testler|test\s+yap)\b",
            ], "intent_test"),
            PrimaryIntent.ANALYZE_EXPLAIN: _merge_patterns([
                r"\b(incele|inceleyip|analiz et|analiz|review|değerlendir|raporla|rapor|detaylı rapor|kapsamlı rapor)\w*\b",
                r"\b(anlat|açıkla|ne yapıyor|nasıl çalışıyor|how does|explain|analyze)\b",
                r"\b(neden|sebebi)\b",
                r"\b(kodlarımı|kodumu|projemi|dosyaları)\b",
            ], "intent_analyze"),
        }

    def _extract_query_flags(self, text_lower: str, has_project: bool) -> dict[str, bool]:
        from core.i18n_task_keywords import detect_task_language, INTENT_KEYWORDS

        lang = detect_task_language(text_lower)
        intent_kw = INTENT_KEYWORDS.get(lang, INTENT_KEYWORDS["en"])

        # from-scratch: look for explicit create-intent keywords + known EN phrases
        from_scratch = bool(re.search(
            r"\b(from scratch|brand new|empty project|new app|new project|start a new)\b|"
            r"\b(sıfırdan|baştan|yeniden)\b|\b(yeni|brand new)\s+(bir\s+)?(proje|uygulama|app|project)\b|"
            r"\b(sıfırdan|baştan)\s+(başla|başlayalım|oluştur|kur|yap)\b|"
            r"\b(von grund auf|neue app|neues projekt|leer projekt)\b|"
            r"\b(de zero|nouveau projet|nouvelle app|projet vide)\b",
            text_lower,
        ))
        multi_file = bool(re.search(
            r"multi[ -]?file|çok dosyalı|birden fazla dosya|pages|sayfalar|json|api|backend|frontend|"
            r"mehrere dateien|plusieurs fichiers",
            text_lower,
        ))

        # Language-aware test/build detection
        _test_kw = intent_kw.get("intent_test", ())
        _test_pattern = r"\b(" + "|".join(re.escape(kw) for kw in _test_kw) + r")\b" if _test_kw else r"(?!x)x"
        should_run_tests = bool(
            re.search(_test_pattern, text_lower, re.IGNORECASE)
            or re.search(r"run_quality_gate\.bat|run_evals\.bat", text_lower)
        )

        # Language-aware modify/create detection
        _edit_kw = intent_kw.get("intent_edit", ())
        _create_kw = intent_kw.get("intent_create", ())
        _modify_pattern = r"\b(" + "|".join(re.escape(kw) for kw in (*_edit_kw, *_create_kw)) + r")\b" if (_edit_kw or _create_kw) else r"(?!x)x"
        mentions_modify = bool(re.search(_modify_pattern, text_lower, re.IGNORECASE))

        theme_mode_extension = (
            has_project
            and mentions_modify
            and bool(re.search(r"ek bir mod|bir mod daha|yeni mod|another mode|new mode|çöl|desert|neuer modus|nouveau mode", text_lower))
            and bool(re.search(r"tema|theme|gece|gündüz|night|day|dark|light|mode|modu|modus|mode", text_lower))
        )
        multi_file = multi_file or theme_mode_extension

        # Language-aware persist / save detection
        asks_persist_output = bool(re.search(
            r"kaydet|dosyaya yaz|dosyaya kaydet|md dosya|markdown dosya|txt(\'|')?ye kaydet|txt dosya|oluştur ve kaydet|"
            r"save as|save to file|write to file|speichern|datei schreiben|sauvegarder|ecrire dans fichier",
            text_lower,
        ))

        # Language-aware explanation detection
        _analyze_kw = intent_kw.get("intent_analyze", ())
        _explain_pattern = r"\b(" + "|".join(re.escape(kw) for kw in _analyze_kw) + r")\b" if _analyze_kw else r"(?!x)x"
        asks_explanation = bool(re.search(_explain_pattern, text_lower, re.IGNORECASE))

        asks_review = bool(re.search(
            r"inceleyip|incele|review|kodlarımı|kodumu|projemi|repo|codebase|geliştirebilirim|"
            r"dosya(ları|yı)\s+(gör|incele|oku|analiz|açıkla)|uberprufen|bewerten|examiner|evaluer",
            text_lower,
        ))
        asks_file_visibility = bool(re.search(
            r"dosyaları göremiyor|dosyaları gör|kodları gör|projeyi gör|dosya sistem|"
            r"dateien anzeigen|voir les fichiers",
            text_lower,
        ))
        ambiguous_pointer = bool(re.search(
            r"\b(bunu|şunu|burayı|orayı|şuna|buna|hallet|bak|das|dies|dieses|ça|cela)\b",
            text_lower,
        ))
        return {
            "from_scratch": from_scratch,
            "multi_file": multi_file,
            "should_run_tests": should_run_tests,
            "mentions_modify": mentions_modify,
            "asks_persist_output": asks_persist_output,
            "asks_explanation": asks_explanation,
            "asks_review": asks_review,
            "asks_file_visibility": asks_file_visibility,
            "ambiguous_pointer": ambiguous_pointer,
        }

    def _is_creation_heavy(self, text_lower: str) -> tuple[bool, int]:
        """Detect prompts whose main activity is creating many files/projects.

        Returns (is_heavy, unique_file_path_count).  A prompt is considered
        creation-heavy when it mentions many concrete files and repeatedly uses
        creation verbs.  Such prompts should stay in the create/edit family even
        if they also contain test/error keywords for verification or safety rules.
        """
        file_path_candidates = re.findall(
            r"\b[\w/\\]+\.(?:json|py|js|ts|php|go|rs|java|cs|txt|md|yaml|yml|xml|csv|html|css)\b",
            text_lower,
        )
        create_verbs = re.findall(
            r"\b(oluştur|create|build|generate|implement|yaz|kur|geliştir|hazırla|tasarla|kodla|scaffold|yap|make)\b",
            text_lower,
        )
        unique_files = len(set(file_path_candidates))
        return (unique_files >= 4 and len(create_verbs) >= 2), unique_files

    def _apply_intent_scoring(
        self,
        scores: dict,
        flags: dict[str, bool],
        text_lower: str,
        has_project: bool,
        target: Optional[str],
        has_error_signal: bool,
    ) -> None:
        from_scratch = flags["from_scratch"]
        multi_file = flags["multi_file"]
        should_run_tests = flags["should_run_tests"]
        mentions_modify = flags["mentions_modify"]
        asks_persist_output = flags["asks_persist_output"]
        asks_explanation = flags["asks_explanation"]
        asks_review = flags["asks_review"]
        asks_file_visibility = flags["asks_file_visibility"]

        if from_scratch:
            scores[PrimaryIntent.CREATE] += 2.5
        if has_project and not from_scratch:
            scores[PrimaryIntent.CREATE] -= 0.3
        if multi_file:
            scores[PrimaryIntent.CREATE] += 1.0
            scores[PrimaryIntent.EDIT] += 0.4
        if should_run_tests:
            scores[PrimaryIntent.TEST_RUN] += 1.5
        from core.i18n_task_keywords import detect_task_language, INTENT_KEYWORDS
        _score_lang = detect_task_language(text_lower)
        _score_kw = INTENT_KEYWORDS.get(_score_lang, INTENT_KEYWORDS["en"])

        # Explicit slash-command override: prevent previous-intent carry-forward
        # and force the correct intent for directive-style short commands.
        _slash_overrides = [
            (r"^/(?:debug|fix|bug)\b", PrimaryIntent.DEBUG_FIX),
            (r"^/(?:test|run|eval)\b", PrimaryIntent.TEST_RUN),
            (r"^/(?:analyze|explain|review|inspect)\b", PrimaryIntent.ANALYZE_EXPLAIN),
            (r"^/chat\b", PrimaryIntent.CHAT),
            (r"^/(?:create|new|init)\b", PrimaryIntent.CREATE),
            (r"^/(?:edit|refactor|modify)\b", PrimaryIntent.EDIT),
        ]
        for _pat, _intent in _slash_overrides:
            if re.search(_pat, text_lower, re.IGNORECASE):
                scores[_intent] += 10.0
                flags["from_scratch"] = True
                break

        explicit_test_request = bool(re.search(
            r"\btestler\b|\btest\s+yap\b|\bsmoke\s+test\b|\bunit\s+test\b|\bintegration\s+test\b|"
            r"\btest\s+oluştur\b|\btest\s+yaz\b|\btest\s+çalıştır\b|run_quality_gate\.bat|run_evals\.bat",
            text_lower,
        ))
        # Fallback: language-aware test keywords
        _test_kw = _score_kw.get("intent_test", ())
        if _test_kw and not explicit_test_request:
            _test_pat = r"\b(" + "|".join(re.escape(kw) for kw in _test_kw) + r")\b"
            explicit_test_request = bool(re.search(_test_pat, text_lower, re.IGNORECASE))
        if explicit_test_request:
            scores[PrimaryIntent.TEST_RUN] += 2.0
            scores[PrimaryIntent.ANALYZE_EXPLAIN] -= 2.0
        if asks_explanation and not mentions_modify:
            scores[PrimaryIntent.ANALYZE_EXPLAIN] += 1.5
            scores[PrimaryIntent.CHAT] += 0.5
        if asks_review:
            scores[PrimaryIntent.ANALYZE_EXPLAIN] += 2.0
        if asks_file_visibility:
            scores[PrimaryIntent.ANALYZE_EXPLAIN] += 2.0
            scores[PrimaryIntent.CHAT] -= 0.5
        if asks_persist_output:
            scores[PrimaryIntent.CREATE] += 1.8
            scores[PrimaryIntent.EDIT] += 1.2 if has_project else 0.4
            scores[PrimaryIntent.ANALYZE_EXPLAIN] -= 0.6

        create_object_signal = bool(re.search(
            r"\b(uygulama|app|site|sitesi|website|web\s+sitesi|api|backend|frontend|script|bot|oyun|tool|servis|modül|sunucu|server)\b",
            text_lower,
        ))
        _create_kw = _score_kw.get("intent_create", ())
        _create_pat = r"\b(" + "|".join(re.escape(kw) for kw in _create_kw) + r")\b" if _create_kw else r"(?!x)x"
        create_verb_signal = bool(re.search(
            r"\b(yap|yaz|oluştur|kur|geliştir|hazırla|tasarla|kodla)\w*\b|\b(build|create|generate|make|implement|scaffold)\b",
            text_lower,
        )) or bool(re.search(_create_pat, text_lower, re.IGNORECASE))
        code_context_signal = (
            bool(re.search(r"\.(py|js|ts|tsx|jsx|php|go|rs|java|cs)\b", text_lower))
            or bool(re.search(r"\b(gui|arayüz|ui|kütüphane|kutuphane|library|framework|dependency|bağımlılık|bagimlilik|package|paket)\b", text_lower))
            or bool(re.search(r"\b(python|javascript|typescript|node(\.js)?|php|java|dotnet|c#|rust|go|ruby)\b", text_lower))
            or bool(re.search(r"\b\\w*tkinter\\w*\\b|\\bpyqt\\w*\\b|\\bpyside\\w*\\b|\\bqt\\b", text_lower))
        )
        if (not has_project or from_scratch) and create_object_signal and create_verb_signal:
            scores[PrimaryIntent.CREATE] += 1.0
        if create_verb_signal and code_context_signal:
            scores[PrimaryIntent.CREATE] += 1.2
            scores[PrimaryIntent.CHAT] -= 0.3

        edit_object_signal = bool(re.search(
            r"\b(özellik|feature|buton|menü|ayar|config|endpoint|api|fonksiyon|class|ui|arayüz|sayfa|tema|css|style)\b",
            text_lower,
        ))
        _edit_kw = _score_kw.get("intent_edit", ())
        _edit_pat = r"\b(" + "|".join(re.escape(kw) for kw in _edit_kw) + r")\b" if _edit_kw else r"(?!x)x"
        edit_verb_signal = bool(re.search(
            r"\b(ekle|güncelle|düzenle|değiştir|refactor|cleanup|optimize|iyileştir|kaldır|sil|taşı|rename|yeniden adlandır)\w*\b",
            text_lower,
        )) or bool(re.search(_edit_pat, text_lower, re.IGNORECASE))
        if has_project and not from_scratch and edit_verb_signal:
            scores[PrimaryIntent.EDIT] += 0.8
        if has_project and not from_scratch and edit_object_signal and edit_verb_signal:
            scores[PrimaryIntent.EDIT] += 0.4

        _debug_kw = _score_kw.get("intent_debug", ())
        _debug_pat = r"\b(" + "|".join(re.escape(kw) for kw in _debug_kw) + r")\b" if _debug_kw else r"(?!x)x"
        debug_signal = bool(re.search(
            r"\b(hata|bug|issue|exception|traceback|crash|çök|don|timeout)\w*\b|\b(hata veriyor|çalışmıyor|açılmıyor|bozuldu|kırıldı|patlıyor)\b",
            text_lower,
        )) or bool(re.search(_debug_pat, text_lower, re.IGNORECASE))
        if debug_signal:
            scores[PrimaryIntent.DEBUG_FIX] += 0.8

        creation_heavy, creation_file_count = self._is_creation_heavy(text_lower)
        if creation_heavy and multi_file:
            # A prompt that lists many concrete files and uses creation verbs is
            # effectively a from-scratch build request, even if the user did not
            # literally say "from scratch". Treat it as such so that create intent
            # wins over edit and the required-files finalize gate does not block.
            flags["from_scratch"] = True
            from_scratch = True

        if creation_heavy:
            # Creation-heavy prompts may still contain verification/test/error words;
            # rebalance so the dominant activity (building files) wins the primary intent.
            scores[PrimaryIntent.CREATE] += 2.5
            scores[PrimaryIntent.EDIT] += 1.5
            if debug_signal or should_run_tests:
                scores[PrimaryIntent.DEBUG_FIX] -= 1.5
                scores[PrimaryIntent.TEST_RUN] -= 2.0
            if creation_file_count >= 10:
                scores[PrimaryIntent.CREATE] += 0.5

        if mentions_modify and has_project and not from_scratch:
            scores[PrimaryIntent.EDIT] += 0.8
        if mentions_modify and from_scratch:
            scores[PrimaryIntent.CREATE] += 2.0
            scores[PrimaryIntent.ANALYZE_EXPLAIN] -= 1.5
            scores[PrimaryIntent.CHAT] -= 0.5
        fix_signal = bool(re.search(r"\b(düzelt|fix|bug|hata|issue|çalışmıyor)\b", text_lower))
        if should_run_tests and (has_error_signal or fix_signal):
            scores[PrimaryIntent.TEST_RUN] += 1.0
            scores[PrimaryIntent.DEBUG_FIX] += 1.2
        if target and has_project and mentions_modify and not from_scratch:
            scores[PrimaryIntent.EDIT] += 1.1
        if target and has_error_signal:
            scores[PrimaryIntent.DEBUG_FIX] += 0.8

    def classify_intent(
        self,
        user_text: str,
        project_files: Optional[List[str]] = None,
        *,
        previous_intent_state: Any = None,
        recent_user_messages: Any = None,
    ) -> RequestIntent:
        text = str(user_text or "").strip()
        text_lower = text.lower()
        project_files = project_files or []
        has_project = bool(project_files)
        previous_state = _coerce_intent_state(previous_intent_state)
        previous_primary = str(previous_state.get("primary_intent") or "").strip().lower()
        previous_error_state = bool(previous_state.get("last_error_state")) or bool(previous_state.get("error_state"))
        recent_messages = _coerce_recent_messages(recent_user_messages or previous_state.get("recent_user_messages"))
        recent_context_blob = "\n".join(recent_messages).strip().lower()

        scores = {intent: 0.0 for intent in PrimaryIntent}
        for intent, patterns in self.intent_patterns.items():
            for pattern in patterns:
                if re.search(pattern, text_lower, re.IGNORECASE):
                    scores[intent] += 1.0

        _error_signal_pattern = (
            r"traceback|exception|stack trace|invalid command name|error:\s|warning:\s|crash|"
            r"çöktü|çöküyor|çökmekte|dondu|donuyor|donmakta|timeout aldı|timeout\s+yaptı|hata veriyor|"
            r"çalışmıyor|açılmıyor|bozuldu|kırıldı|patlıyor"
        )
        has_error_signal = (
            previous_error_state
            or bool(re.search(_error_signal_pattern, text_lower))
            or bool(re.search(_error_signal_pattern, recent_context_blob))
        )
        if has_error_signal:
            scores[PrimaryIntent.DEBUG_FIX] += 2.0
            scores[PrimaryIntent.ANALYZE_EXPLAIN] += 0.5

        flags = self._extract_query_flags(text_lower, has_project)
        target = self._extract_target_from_prompt(text, project_files)
        short_followup = _looks_like_short_followup(text)

        self._apply_intent_scoring(scores, flags, text_lower, has_project, target, has_error_signal)

        if short_followup and (flags["ambiguous_pointer"] or len(text) <= 40) and previous_primary:
            previous_action_type = str(
                previous_state.get("last_action_type") or _derive_action_type_from_intent_state(previous_state)
            ).strip()
            previous_enum = next(
                (intent for intent in PrimaryIntent if intent.value == previous_primary),
                None,
            )
            if has_error_signal:
                scores[PrimaryIntent.DEBUG_FIX] += 1.4
                scores[PrimaryIntent.ANALYZE_EXPLAIN] -= 0.4
                scores[PrimaryIntent.CHAT] -= 0.2
            elif previous_action_type == "run_commands":
                scores[PrimaryIntent.TEST_RUN] += 0.8
            elif previous_enum is not None:
                scores[previous_enum] += 0.6

        if project_files:
            try:
                from core.project_context_provider import build_project_context_snapshot, compute_context_boost
                ctx = build_project_context_snapshot(list(project_files))
                boosts = compute_context_boost(text, ctx)
                for intent in PrimaryIntent:
                    if intent.value in boosts:
                        scores[intent] += boosts[intent.value]
            except Exception:
                pass
        best_intent = max(scores, key=lambda intent: scores[intent])
        best_score = scores[best_intent]
        ordered = sorted(scores.items(), key=lambda item: item[1], reverse=True)
        secondary = [intent.value for intent, score in ordered[1:3] if score > 0]
        confidence = min(0.98, 0.35 + (best_score * 0.18)) if best_score > 0 else 0.4

        if best_score <= 0:
            best_intent = PrimaryIntent.CHAT
            confidence = 0.45

        mode = IntentMode.CHAT.value if best_intent == PrimaryIntent.CHAT else IntentMode.BUILDER.value
        needs_terminal = best_intent == PrimaryIntent.TEST_RUN
        read_only = best_intent in {PrimaryIntent.CHAT, PrimaryIntent.ANALYZE_EXPLAIN}
        should_modify_files = best_intent in {PrimaryIntent.CREATE, PrimaryIntent.EDIT, PrimaryIntent.DEBUG_FIX}
        requires_tools = best_intent != PrimaryIntent.CHAT
        should_plan = best_intent in {PrimaryIntent.CREATE, PrimaryIntent.DEBUG_FIX} or flags["multi_file"]
        should_validate = best_intent in {PrimaryIntent.CREATE, PrimaryIntent.EDIT, PrimaryIntent.DEBUG_FIX}

        force_builder_mode = best_intent == PrimaryIntent.CHAT and (
            flags["mentions_modify"] or flags["asks_persist_output"] or flags["should_run_tests"]
        )
        if force_builder_mode:
            # Keep primary intent as detected, but avoid chat-system prompt constraints
            # for actionable requests that should be allowed to use tools.
            mode = IntentMode.BUILDER.value
            requires_tools = True
            read_only = False
            if flags["mentions_modify"] or flags["asks_persist_output"]:
                should_modify_files = True
                should_validate = True
            if flags["should_run_tests"]:
                needs_terminal = True

        # Clarification on low-confidence intent is suppressed. The system
        # proceeds with the best-guess intent automatically.
        needs_clarification = False

        return RequestIntent(
            raw_text=text,
            target=target,
            action=self._map_primary_intent_to_action(best_intent),
            context_level=self._determine_context_level(text, best_intent.value),
            primary_intent=best_intent.value,
            confidence=confidence,
            secondary_intents=secondary,
            mode=mode,
            requires_tools=requires_tools,
            needs_terminal=needs_terminal,
            read_only=read_only,
            from_scratch=flags["from_scratch"],
            existing_project=has_project,
            multi_file=flags["multi_file"],
            should_plan=should_plan,
            should_validate=should_validate,
            should_modify_files=should_modify_files,
            should_run_tests=flags["should_run_tests"],
            needs_clarification=needs_clarification,
            last_action_type=(
                "run_commands"
                if (needs_terminal or flags["should_run_tests"])
                else "modify_code" if should_modify_files else "explain_only"
            ),
            last_error_state=bool(has_error_signal),
            recent_user_messages=_coerce_recent_messages([*recent_messages, text], limit=3),
        )

    def resolve_chat_turn_intent(
        self,
        user_text: str,
        project_files: Optional[List[str]] = None,
        role_selection: Any = "auto",
        previous_intent_state: Any = None,
    ) -> RequestIntent:
        previous_state = _coerce_intent_state(previous_intent_state)
        detected_intent = self.classify_intent(
            user_text,
            project_files,
            previous_intent_state=previous_state,
            recent_user_messages=previous_state.get("recent_user_messages"),
        )
        detected_state = detected_intent.to_dict()
        normalized_selection = normalize_chat_role_selection(role_selection)

        resolved_primary = str(detected_state.get("primary_intent") or PrimaryIntent.CHAT.value).strip().lower()
        resolution_source = "auto_detected"
        carried_intent_from_history = False

        if normalized_selection in MANUAL_ROLE_TO_PRIMARY_INTENT:
            resolved_primary = MANUAL_ROLE_TO_PRIMARY_INTENT[normalized_selection]
            resolution_source = "manual_role"
        elif normalized_selection == "builder":
            resolution_source = "manual_builder_mode"
        elif _should_carry_forward_previous_intent(user_text, detected_state, previous_state):
            carried_primary = str(previous_state.get("primary_intent") or "").strip().lower()
            if carried_primary:
                resolved_primary = carried_primary
                resolution_source = "thread_followup"
                carried_intent_from_history = True

        merged_secondary = list(detected_state.get("secondary_intents") or [])
        if resolved_primary != str(detected_state.get("primary_intent") or "").strip().lower():
            merged_secondary.append(str(detected_state.get("primary_intent") or "").strip().lower())
        merged_secondary.extend(previous_state.get("secondary_intents") or [])
        merged_secondary = _dedupe_intents(merged_secondary, resolved_primary)

        resolved_state = dict(detected_state)
        resolved_state.update(_derive_intent_execution_state(resolved_primary, {**detected_state, "secondary_intents": merged_secondary}))
        resolved_state["secondary_intents"] = merged_secondary
        resolved_state["role_selection"] = normalized_selection
        resolved_state["role_selection_mode"] = "manual" if normalized_selection not in {"", "auto"} else "auto"
        resolved_state["resolution_source"] = resolution_source
        resolved_state["auto_detected_intent"] = str(detected_state.get("primary_intent") or "")
        resolved_state["auto_detected_mode"] = str(detected_state.get("mode") or "")
        resolved_state["auto_confidence"] = float(detected_state.get("confidence") or 0.0)
        resolved_state["carried_intent_from_history"] = carried_intent_from_history
        resolved_state["last_action_type"] = _derive_action_type_from_intent_state(resolved_state)

        if normalized_selection == "builder":
            resolved_state["mode"] = IntentMode.BUILDER.value
            resolved_state["requires_tools"] = True
            resolved_state["read_only"] = False

        if resolved_state["role_selection_mode"] == "manual" and normalized_selection != "builder":
            resolved_state["needs_clarification"] = False
            resolved_state["confidence"] = max(float(resolved_state.get("confidence") or 0.0), 0.91)

        if not resolved_state.get("target") and previous_state.get("target") and (
            carried_intent_from_history or _looks_like_short_followup(user_text)
        ):
            resolved_state["target"] = previous_state.get("target")

        return _intent_from_state(resolved_state)

    def _extract_target_from_prompt(self, text: str, project_files: Optional[List[str]] = None) -> Optional[str]:
        project_files = project_files or []
        normalized_files = []
        for path in project_files:
            normalized = str(path or "").replace("\\", "/").lstrip("/")
            if normalized:
                normalized_files.append((normalized, path))

        explicit_match = re.search(r"\b[\w./\\-]+\.(?:py|js|ts|tsx|jsx|html|css|json|md|txt|yml|yaml)\b", text, re.IGNORECASE)
        if explicit_match:
            candidate = explicit_match.group(0).replace("\\", "/").lstrip("/")
            exact = [original for normalized, original in normalized_files if normalized.lower() == candidate.lower()]
            if exact:
                return exact[0]
            basename = candidate.rsplit("/", 1)[-1].lower()
            basename_matches = [original for normalized, original in normalized_files if normalized.lower().endswith(f"/{basename}") or normalized.lower() == basename]
            if basename_matches:
                return basename_matches[0]
            return candidate

        for normalized, original in sorted(normalized_files, key=lambda item: len(item[0]), reverse=True):
            basename = normalized.rsplit("/", 1)[-1]
            if basename and re.search(rf"(?<![\w./-]){re.escape(basename)}(?![\w./-])", text, re.IGNORECASE):
                return original

        match = re.search(r'["\']([a-zA-Z_][a-zA-Z0-9_.-]*)["\']', text)
        if match:
            return match.group(1)

        words = re.findall(r'\b[a-zA-Z_][a-zA-Z0-9_]*\b', text)
        for word in words:
            if "_" in word or any(char.isupper() for char in word):
                return word

        return None

    def _map_primary_intent_to_action(self, intent: PrimaryIntent) -> str:
        mapping = {
            PrimaryIntent.CHAT: "help",
            PrimaryIntent.CREATE: "create",
            PrimaryIntent.EDIT: "refactor",
            PrimaryIntent.DEBUG_FIX: "debug",
            PrimaryIntent.TEST_RUN: "test",
            PrimaryIntent.ANALYZE_EXPLAIN: "explain",
        }
        return mapping.get(intent, "help")
    
    def parse_request(
        self,
        user_text: str,
        available_symbols: Dict[str, Any]
    ) -> RequestIntent:
        """
        User request'ini parse et
        
        Args:
            user_text: User mesajı ("login fonksiyonunu düzelt")
            available_symbols: Dosyada olan symbol'ler
        
        Returns:
            RequestIntent
        """
        # 1. Action'u tespit et
        action = self._detect_action(user_text)
        
        # 2. Target (function/class ismini) çıkar
        target = self._extract_target(user_text, available_symbols)
        
        # 3. Context level'i belirle
        context_level = self._determine_context_level(user_text, action)
        
        return RequestIntent(
            raw_text=user_text,
            target=target,
            action=action,
            context_level=context_level,
            primary_intent=self._legacy_action_to_primary_intent(action),
            mode=IntentMode.CHAT.value if action in {"help", "explain"} else IntentMode.BUILDER.value,
            requires_tools=action not in {"help"},
            read_only=action in {"help", "explain"},
            should_modify_files=action in {"refactor", "debug", "create"},
            should_validate=action in {"refactor", "debug", "create"},
            should_run_tests=action == "test",
        )

    def _legacy_action_to_primary_intent(self, action: str) -> str:
        mapping = {
            "help": PrimaryIntent.CHAT.value,
            "explain": PrimaryIntent.ANALYZE_EXPLAIN.value,
            "create": PrimaryIntent.CREATE.value,
            "debug": PrimaryIntent.DEBUG_FIX.value,
            "test": PrimaryIntent.TEST_RUN.value,
            "refactor": PrimaryIntent.EDIT.value,
        }
        return mapping.get(action, PrimaryIntent.CHAT.value)
    
    def _detect_action(self, text: str) -> str:
        """User mesajından action'u tespit et"""
        text_lower = text.lower()
        
        for action, patterns in self.action_patterns.items():
            for pattern in patterns:
                if re.search(pattern, text_lower):
                    return action
        
        return "help"  # Default
    
    def _extract_target(
        self, text: str, available_symbols: Dict[str, Any]
    ) -> Optional[str]:
        """
        Target symbol ismini çıkar
        Örn: "login_user fonksiyonunu düzelt" -> "login_user"
        """
        # Strategy 1: Exact word matching (available symbols'e karşı)
        for symbol_name in available_symbols.keys():
            # Case-insensitive search
            if re.search(rf"\b{symbol_name}\b", text, re.IGNORECASE):
                return symbol_name
        
        # Strategy 2: Quoted text ara
        match = re.search(r'["\']([a-zA-Z_][a-zA-Z0-9_]*)["\']', text)
        if match:
            return match.group(1)
        
        # Strategy 3: İlk word'ü try et (sadece valid identifier ise)
        words = re.findall(r'\b[a-zA-Z_][a-zA-Z0-9_]*\b', text)
        if words:
            first_word = words[0]
            # Check if looks like function name (snake_case or camelCase)
            if "_" in first_word or any(c.isupper() for c in first_word):
                return first_word
        
        return None
    
    def _determine_context_level(self, text: str, action: str) -> str:
        """
        Kontekst seviyesini belirle
        minimal: Sadece hedef kod
        moderate: Hedef + imports + bağlantılı kod
        full: Tüm dosya (ender durumlar)
        """
        text_lower = text.lower()
        
        # Full context gerektiren keywords
        full_keywords = [
            "whole file", "entire file", "entire function", "all context",
            "with full context", "show everything"
        ]
        
        for keyword in full_keywords:
            if keyword in text_lower:
                return "full"
        
        # Moderate context gerektiren keywords
        moderate_keywords = [
            "related", "connected", "interface", "integration",
            "interaction", "how it works"
        ]
        
        for keyword in moderate_keywords:
            if keyword in text_lower:
                return "moderate"
        
        return "minimal"  # Default
    
    def select_search_strategy(
        self,
        intent: RequestIntent,
        target_exists_in_ast: bool = False
    ) -> List[SearchStrategy]:
        """
        Intent'e göre search stratejisini seç
        
        Returns:
            Strategy'lerin sıralı listesi (ilkinden başla)
        """
        strategies = []
        
        # Her zaman AST'den başla (eğer exists ise)
        if target_exists_in_ast:
            strategies.append(SearchStrategy.AST_INDEX)
        
        # Regex fallback
        strategies.append(SearchStrategy.REGEX_SEARCH)
        
        # Vector search (opsiyonel, expensive, semantic araştırma gerek ise)
        if intent.action in ["explain", "help"] and not intent.target:
            # Eğer target yok ve açıklamaya ihtiyaç varsa, vector search kullan
            strategies.append(SearchStrategy.VECTOR_SEARCH)
        
        return strategies
    
    def validate_request(self, intent: RequestIntent) -> Tuple[bool, str]:
        """
        Request'in geçerli olup olmadığını kontrol et
        
        Returns:
            (is_valid, message)
        """
        if not intent.raw_text.strip():
            return False, "Boş request"
        
        if len(intent.raw_text) > 1000:
            return False, "Request çok uzun (max 1000 char)"
        
        # Minimum uzunluk kontrolü
        if len(intent.raw_text) < 3:
            return False, "Request çok kısa"
        
        return True, "OK"

class SearchResult:
    """Search sonucu"""
    def __init__(
        self,
        found: bool,
        symbol: Optional[Dict] = None,
        strategy_used: Optional[SearchStrategy] = None,
        confidence: float = 1.0,
        alternatives: Optional[List[Dict]] = None
    ):
        self.found = found
        self.symbol = symbol
        self.strategy_used = strategy_used
        self.confidence = confidence
        self.alternatives = alternatives or []

class RequestEngine:
    """Complete request processing engine"""
    
    def __init__(self, indexer, cache_manager, context_builder):
        self.request_manager = RequestManager()
        self.indexer = indexer
        self.cache_manager = cache_manager
        self.context_builder = context_builder
    
    def process_request(
        self,
        file_path: str,
        file_content: str,
        user_message: str
    ) -> Dict[str, Any]:
        """
        User request'ini end-to-end işle
        
        Returns:
            {
                "intent": RequestIntent,
                "search_result": SearchResult,
                "context": ContextChunk or None,
                "error": str or None
            }
        """
        try:
            # 1. Index'i load et (cache'den varsa)
            import hashlib
            file_hash = hashlib.md5(file_content.encode()).hexdigest()
            cached_index = self.cache_manager.get_index(file_path, file_hash)
            
            if cached_index:
                # Cache hit
                symbols = self._rebuild_symbols_from_index(cached_index)
            else:
                # Cache miss - parse et
                file_index = self.indexer.index_file(file_path, file_content)
                self.cache_manager.save_index(file_index)
                # Convert CodeSymbol objects to dicts
                all_symbols = file_index.get_all_symbols()
                symbols = {name: symbol.to_dict() for name, symbol in all_symbols.items()}
            
            # 2. Intent'i parse et
            intent = self.request_manager.parse_request(user_message, symbols)
            
            # 3. Request'i validate et
            is_valid, message = self.request_manager.validate_request(intent)
            if not is_valid:
                return {"error": message, "intent": intent}
            
            # 4. Search strategy'isi seç
            strategies = self.request_manager.select_search_strategy(
                intent,
                target_exists_in_ast=intent.target in symbols
            )
            
            # 5. Search stratejilerine göre ara
            search_result = self._execute_search(
                intent, strategies, symbols, file_path, file_content
            )
            
            # 6. Context oluştur (eğer bulunduysa)
            context = None
            if search_result.found and search_result.symbol:
                index = self.indexer.indices.get(file_path)
                context = self.context_builder.build_context(
                    file_content,
                    search_result.symbol,
                    index.imports if index else [],
                    symbols,
                    intent.raw_text
                )
            
            return {
                "intent": intent,
                "search_result": search_result,
                "context": context,
                "error": None
            }
            
        except Exception as e:
            return {
                "error": str(e),
                "intent": None
            }
    
    def _execute_search(
        self,
        intent: RequestIntent,
        strategies: List[SearchStrategy],
        symbols: Dict,
        file_path: str,
        file_content: str
    ) -> SearchResult:
        """Search strategy'lere göre ara"""
        
        for strategy in strategies:
            if strategy == SearchStrategy.AST_INDEX and intent.target:
                result = self.indexer.find_symbol(file_path, intent.target)
                if result:
                    return SearchResult(
                        found=True,
                        symbol=result.to_dict(),
                        strategy_used=strategy,
                        confidence=1.0
                    )
            
            elif strategy == SearchStrategy.REGEX_SEARCH and intent.target:
                pattern = f".*{intent.target}.*"
                results = self.indexer.search_by_pattern(file_path, pattern)
                if results:
                    return SearchResult(
                        found=True,
                        symbol=results[0].to_dict(),
                        strategy_used=strategy,
                        confidence=0.8,
                        alternatives=[r.to_dict() for r in results[1:]]
                    )
        
        # Bulunamadı
        return SearchResult(found=False)
    
    def _rebuild_symbols_from_index(self, index: Dict) -> Dict:
        """Cache'den yüklenen index'i symbol dict'ine çevir"""
        symbols = {}
        for func_name, func_info in index.get("functions", {}).items():
            symbols[func_name] = func_info
        for class_name, class_info in index.get("classes", {}).items():
            symbols[class_name] = class_info
        for async_func_name, async_func_info in index.get("async_functions", {}).items():
            symbols[async_func_name] = async_func_info
        return symbols

# Global instance
_request_engine = None

def get_request_engine(indexer, cache_manager, context_builder) -> RequestEngine:
    """Get or create global request engine"""
    global _request_engine
    if _request_engine is None:
        _request_engine = RequestEngine(indexer, cache_manager, context_builder)
    return _request_engine
