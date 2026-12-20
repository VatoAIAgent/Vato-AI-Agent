import ollama
import logging
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from typing import List, Dict, Any, Optional
from core.terminal import Terminal
from core.prompt_manager import PromptManager
from core.context_manager import ContextManager
from core.response_parser import ResponseParser
from core.code_validator import CodeValidator
from core.advanced_reasoning import AdvancedReasoningEngine
from core.multimodal_understanding import MultiModalUnderstanding
import json
import urllib.request
import urllib.error
from core.settings_manager import get_effective_model_limits, get_effective_provider_api_key, get_provider_api_key, get_provider_config, get_runtime_provider_api_key_id, get_settings
import re
import uuid
import hashlib
from core.session_memory import SessionMemory
from core.turn_memory import TurnMemory

INTENT_PROMPT_RULES = {
    "chat": "ACTIVE INTENT: CHAT — Keep responses concise; respond naturally without tool calls or file modifications.",
    "analyze_explain": "ACTIVE INTENT: ANALYZE / EXPLAIN — Inspect existing code first; apply changes only when the user explicitly asks for implementation.",
    "create": "ACTIVE INTENT: CREATE — Use WRITE_FILE for new files; plan multi-file work before starting.",
    "edit": "ACTIVE INTENT: EDIT — Prefer SEARCH_REPLACE for focused changes; avoid broad rewrites.",
    "debug_fix": "ACTIVE INTENT: DEBUG / FIX — Root cause first, then minimal high-confidence fixes.",
    "test_run": "ACTIVE INTENT: TEST / RUN — Execute, verify results, and interpret output.",
    "builder": "ACTIVE INTENT: BUILDER — You are executing a multi-phase structured plan. Respect the TODO_LIST order: the lowest pending index is always the active task. Mark each phase complete with `<TASK_COMPLETED>` before moving to the next. Do not treat identical identifiers across independent projects as contamination.",
}


class AIExecutionState:
    IDLE = "idle"
    ANALYZING = "analyzing"
    PLANNING = "planning"
    EXECUTING = "executing"
    RECOVERING = "recovering"
    WAITING_USER = "waiting_user"
    COMPLETED = "completed"
    ERROR = "error"

# Interactive options - lazy import
_interactive_manager = None
_interactive_manager_lock = threading.Lock()

def _get_interactive_manager():
    global _interactive_manager
    with _interactive_manager_lock:
        if _interactive_manager is None:
            from core.interactive_options import get_interactive_manager
            _interactive_manager = get_interactive_manager()
    return _interactive_manager

# Security modules - lazy import to prevent circular dependencies
_rate_limiter = None
_rate_limiter_lock = threading.Lock()
_input_sanitizer = None
_input_sanitizer_lock = threading.Lock()
_context_manager = None
_context_manager_lock = threading.Lock()
_autonomy_manager = None
_autonomy_manager_lock = threading.Lock()

def _get_rate_limiter():
    global _rate_limiter
    with _rate_limiter_lock:
        if _rate_limiter is None:
            from core.rate_limiter import get_rate_limiter
            settings = get_settings()
            _rate_limiter = get_rate_limiter(
                max_calls=settings.ai_rate_limit_calls,
                window_seconds=settings.ai_rate_limit_window
            )
    return _rate_limiter

def _get_input_sanitizer():
    global _input_sanitizer
    with _input_sanitizer_lock:
        if _input_sanitizer is None:
            from core.input_sanitizer import get_input_sanitizer
            _input_sanitizer = get_input_sanitizer()
    return _input_sanitizer

def _get_context_manager():
    global _context_manager
    with _context_manager_lock:
        if _context_manager is None:
            from core.context_window_manager import get_context_manager
            settings = get_settings()
            _context_manager = get_context_manager(settings.ai_context_max_tokens)
    return _context_manager

def _get_autonomy_manager():
    """AI Autonomy manager - lazy import"""
    global _autonomy_manager
    with _autonomy_manager_lock:
        if _autonomy_manager is None:
            from core.ai_autonomy import get_autonomy_manager
            settings = get_settings()
            _autonomy_manager = get_autonomy_manager(settings)
    return _autonomy_manager

class AIEngine:
    def __init__(self, model_name="qwen3.5:2b", file_manager=None, prompt_manager: Optional[PromptManager] = None):
        # If model_name is "auto", use default model from settings
        if model_name == "auto":
            from core.settings_manager import get_settings
            settings = get_settings()
            model_name = settings.ai_model
        
        self.model_name = model_name
        self._model_name_lock = threading.Lock()
        self.file_manager = file_manager
        self.executor = ThreadPoolExecutor(max_workers=4)
        self.stop_event = threading.Event()
        self.read_files_cache: set[str] = set()  # Files read in this session
        self.read_file_timestamps: dict[str, float] = {}  # Normalized path -> last read timestamp
        self._read_files_cache_lock = threading.Lock()
        self.failed_reads_cache: set[str] = set()  # NOTE: Files that failed to read (prevent retry loops)
        self._failed_reads_cache_lock = threading.Lock()
        self.terminal = Terminal(file_manager.root_path if file_manager else None)
        self.pending_commands = []  # Commands awaiting approval
        self._pending_command_callbacks = {}
        self._pending_commands_lock = threading.Lock()
        self.current_state = AIExecutionState.IDLE
        self.state_history = []
        self.current_goal = None
        self.current_plan = None
        self.current_step = None
        self.last_error = None
        self.retry_count = 0
        self.approval_required = False
        self.execution_mode = "autonomous"
        
        # Prompt yönetimi
        self.prompt_manager = prompt_manager or PromptManager()
        
        # Akıllı sistemler
        self.context_manager = ContextManager(prompt_manager=self.prompt_manager)
        self.response_parser = ResponseParser()  # Standard parser
        self.code_validator = CodeValidator()
        self.reasoning_engine = AdvancedReasoningEngine(file_manager, self)
        self.multimodal_understanding = MultiModalUnderstanding()

        # Repository index for large-scale symbol search
        self.repository_index: Any = None
        if file_manager and getattr(file_manager, 'root_path', None):
            try:
                from core.repository_index import RepositoryIndex
                self.repository_index = RepositoryIndex(file_manager.root_path)
                # Attempt to load persisted index; if stale, will be rebuilt on first use
                if not self.repository_index.load_index():
                    logging.info("Repository index not found or stale; will build on first search.")
            except Exception as e:
                logging.debug(f"Repository index init skipped: {e}")

        # Validation ayarları
        self.enable_validation = True
        self.auto_fix = False

        # Advanced features
        self.enable_reasoning = True
        self.enable_tools = True
        self.enable_multimodal = True
        self.tool_engine = None
        
        # Generic API usage metrics from last request (provider-agnostic)
        self._last_api_usage: dict[str, Any] = {}

        # Loop prevention
        self.response_history = []
        self._loop_fingerprint_history = []
        self._response_history_lock = threading.Lock()
        self.loop_detection_enabled = True

        # Session memory — survives context trimming so the AI never forgets
        # what files were written, read, or edited in earlier turns.
        self.session_memory = SessionMemory()
        self._session_memory_last_index = 0
        # Phase 4.1: structured typed memory with queryable history
        self.turn_memory = TurnMemory()

        # Behavior Control - Adaptive values
        self.enforce_behavior_control = True
        try:
            from core.adaptive_config import adaptive_get_int
            self.max_history_size = adaptive_get_int('max_history_size')
            self.max_response_chars = adaptive_get_int('max_response_chars')
        except Exception:
            self.max_history_size = 10
            _, fallback_max_tokens = get_effective_model_limits(self.model_name)
            self.max_response_chars = max(2000, int(fallback_max_tokens) * 4)
        self.max_thought_chars = max(120, min(800, int(self.max_response_chars) // 150))
        
        # Initialize autonomous features
        self._init_autonomous_features()

    def _set_state(self, new_state: str, **metadata):
        """Engine durumunu günceller"""
        self.current_state = new_state
        snapshot = {
            "state": new_state,
            "timestamp": time.time(),
            "goal": self.current_goal,
            "current_step": self.current_step
        }
        if metadata:
            snapshot.update(metadata)
        self.state_history.append(snapshot)
        if len(self.state_history) > 50:
            self.state_history = self.state_history[-50:]

    # ------------------------------------------------------------------
    # Thread-safe file cache helpers
    # ------------------------------------------------------------------
    def add_read_file(self, path: str) -> None:
        """Thread-safe: record a successfully read file."""
        with self._read_files_cache_lock:
            _p = str(path)
            self.read_files_cache.add(_p)
            _norm = _p.replace("\\", "/").lower()
            self.read_file_timestamps[_norm] = time.time()

    def add_failed_read(self, path: str) -> None:
        """Thread-safe: record a file that failed to read."""
        with self._failed_reads_cache_lock:
            self.failed_reads_cache.add(str(path).lower())

    def remove_read_file(self, path: str) -> None:
        """Thread-safe: remove a file from the read-files cache (invalidate after write)."""
        with self._read_files_cache_lock:
            _p = str(path)
            _lower = _p.lower()
            self.read_files_cache.discard(_p)
            self.read_files_cache.discard(_p.replace("\\", "/"))
            self.read_files_cache.discard(_p.replace("/", "\\"))
            self.read_files_cache.discard(_lower)
            self.read_files_cache.discard(_lower.replace("\\", "/"))
            self.read_files_cache.discard(_lower.replace("/", "\\"))
            self.read_file_timestamps.pop(_p.replace("\\", "/").lower(), None)
            self.read_file_timestamps.pop(_lower.replace("\\", "/").lower(), None)

    def discard_failed_read(self, path: str) -> None:
        """Thread-safe: remove a file from the failed-reads cache."""
        with self._failed_reads_cache_lock:
            _p = str(path)
            _lower = _p.lower()
            self.failed_reads_cache.discard(_p)
            self.failed_reads_cache.discard(_p.replace("\\", "/"))
            self.failed_reads_cache.discard(_p.replace("/", "\\"))
            self.failed_reads_cache.discard(_lower)
            self.failed_reads_cache.discard(_lower.replace("\\", "/"))
            self.failed_reads_cache.discard(_lower.replace("/", "\\"))

    def clear_failed_reads_cache(self) -> None:
        """Thread-safe: clear the failed-reads cache."""
        with self._failed_reads_cache_lock:
            self.failed_reads_cache.clear()

    def clear_file_caches(self) -> None:
        """Thread-safe: clear both file caches."""
        with self._read_files_cache_lock:
            self.read_files_cache.clear()
            self.read_file_timestamps.clear()
        with self._failed_reads_cache_lock:
            self.failed_reads_cache.clear()

    def is_failed_read(self, path: str) -> bool:
        """Thread-safe: check if a file is known to not exist."""
        with self._failed_reads_cache_lock:
            return str(path).lower() in self.failed_reads_cache

    def get_read_files(self) -> set[str]:
        """Thread-safe: return a snapshot of successfully read files."""
        with self._read_files_cache_lock:
            return set(self.read_files_cache)

    def get_read_file_timestamp(self, path: str) -> Optional[float]:
        """Thread-safe: return the last read timestamp for a normalized path, or None."""
        with self._read_files_cache_lock:
            _norm = str(path).replace("\\", "/").lower()
            return self.read_file_timestamps.get(_norm)

    def get_failed_reads(self) -> set[str]:
        """Thread-safe: return a snapshot of failed reads."""
        with self._failed_reads_cache_lock:
            return set(self.failed_reads_cache)

    def _extract_model_ids(self, payload: Any) -> List[str]:
        """Provider model listelerinden güvenli string ID'leri çıkarır."""
        if not isinstance(payload, dict):
            return []
        data = payload.get("data", [])
        if not isinstance(data, list):
            return []

        ids: List[str] = []
        for entry in data:
            if isinstance(entry, dict):
                model_id = entry.get("id")
                if isinstance(model_id, str) and model_id:
                    ids.append(model_id)
        return ids

    def get_state_snapshot(self) -> Dict[str, Any]:
        """Mevcut otonom durum özetini döndürür"""
        return {
            "current_state": self.current_state,
            "current_goal": self.current_goal,
            "current_plan": self.current_plan,
            "current_step": self.current_step,
            "last_error": self.last_error,
            "retry_count": self.retry_count,
            "approval_required": self.approval_required,
            "execution_mode": self.execution_mode,
            "recent_history": self.state_history[-10:]
        }

    def update_system_context(self, reload_prompts: bool = True):
        """Reload prompt state for the live runtime and keep nested components aligned."""
        if reload_prompts and self.prompt_manager:
            self.prompt_manager.reload()
        if getattr(self, "context_manager", None):
            self.context_manager.prompt_manager = self.prompt_manager
        return True

    def _resolve_runtime_chat_limits(self) -> tuple[int, int, int]:
        """Resolve input/output limits for the active runtime model.

        Legacy global context window defaults were much smaller than provider profiles
        like DeepSeek Chat 128k. When those legacy defaults are still present, lift the
        runtime budget to the effective model profile instead of trimming history early.
        """
        settings = get_settings()

        try:
            default_context = int(getattr(settings, "ai_context_length", 16000) or 16000)
        except Exception:
            default_context = 16000

        try:
            default_max_tokens = int(getattr(settings, "ai_max_tokens", 4096) or 4096)
        except Exception:
            default_max_tokens = 4096

        model_context_tokens, model_max_tokens = get_effective_model_limits(
            self.model_name,
            default_context=default_context,
            default_max_tokens=default_max_tokens,
        )

        # Kullanıcı ayarı pozitifse literal kullanılır. 0/eksik = modelin native limiti.
        try:
            configured_window = int(getattr(settings, "ai_context_max_tokens", 0) or 0)
        except Exception:
            configured_window = 0

        try:
            configured_reserve = int(getattr(settings, "ai_context_reserve_tokens", 0) or 0)
        except Exception:
            configured_reserve = 0

        effective_window = configured_window if configured_window > 0 else model_context_tokens
        effective_reserve = configured_reserve if configured_reserve > 0 else model_max_tokens

        effective_window = max(1024, int(effective_window or model_context_tokens or default_context or 16000))
        max_safe_reserve = max(512, effective_window - 1024)
        effective_reserve = max(512, min(int(effective_reserve or model_max_tokens or default_max_tokens or 4096), max_safe_reserve))
        input_budget = max(1024, effective_window - effective_reserve)
        return effective_window, effective_reserve, input_budget

    def _score_message_importance(self, msg: Dict[str, Any]) -> int:
        """Score a message by importance for smart context compression.

        Higher score = more critical to preserve.
        """
        content = str(msg.get('content', '') or '')
        role = str(msg.get('role', '') or '')
        is_tool = bool(msg.get('is_tool_output'))

        if is_tool and '[TERMINAL_RESULT]' in content:
            if 'FAILED' in content or 'Error' in content or 'error' in content:
                return 100
            if 'exit_code=0' in content:
                return 30
            return 50

        if is_tool and '[READ_FILE_RESULT]' in content:
            return 50

        if is_tool and '[FILE_CONTENT]' in content:
            return 40

        if role == 'assistant' and '<invoke' in content:
            return 80

        if role == 'assistant' and '<ALL_TASKS_COMPLETED' in content:
            return 90

        if role == 'assistant' and '<TASK_COMPLETED' in content:
            return 85

        if role == 'user' and not is_tool:
            if len(content) > 3000:
                return 10
            if '[SYSTEM RECOVERY]' in content:
                return 70
            if '🔴 VERIFICATION TASK' in content:
                return 75
            if '🎯 CURRENT TARGET TASK' in content:
                return 60
            return 25

        if role == 'user' and is_tool:
            return 35

        return 20

    def _compress_context_messages(self, messages: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        import re as _re
        seen_files = set()
        seen_terminal = set()
        result = []
        for msg in messages:
            content = str(msg.get('content', '') or '')
            role = str(msg.get('role', '') or '')
            is_tool = bool(msg.get('is_tool_output'))

            if is_tool and '[TERMINAL_RESULT]' in content:
                cmd_match = _re.search(r'\[TERMINAL_RESULT\]\s*(\S+)', content)
                cmd = cmd_match.group(1)[:80] if cmd_match else '?'
                if cmd in seen_terminal:
                    result.append({'role': role, 'content': f'[TERMINAL_RESULT] {cmd} (duplicate output omitted)', 'is_tool_output': True, 'compressed': True})
                    continue
                seen_terminal.add(cmd)
                # Phase 3.1: delegate to TerminalSummarizer for semantic summarization
                try:
                    from core.terminal_summarizer import TerminalSummarizer
                    code_match = _re.search(r'exit_code=(\d+)', content)
                    exit_code = int(code_match.group(1)) if code_match else None
                    output_body = _re.sub(r'^\s*\[TERMINAL_RESULT\][^\n]*\n?', '', content).strip()
                    summarizer = TerminalSummarizer()
                    summary = summarizer.summarize(cmd, output_body, exit_code=exit_code)
                    compressed_msg = dict(msg)
                    compressed_msg['content'] = f"[TERMINAL_RESULT] {cmd}\n{summary.text}"
                    result.append(compressed_msg)
                    continue
                except Exception:
                    pass  # fallback to old truncation below
                if len(content) > 600:
                    head = content[:250]
                    tail = content[-250:]
                    status_match = _re.search(r'\[status\].*?(?=\n|$)', content)
                    code_match = _re.search(r'exit_code=(\d+)', content)
                    status_line = f"{status_match.group(0)} " if status_match else ""
                    code_line = f"exit code={code_match.group(1)} " if code_match else ""
                    compressed = f"{head}\n... [{code_line}{status_line}output truncated ({len(content)} chars)] ...\n{tail}"
                    compressed_msg = dict(msg)
                    compressed_msg['content'] = compressed
                    result.append(compressed_msg)
                    continue

            if role == 'assistant' and 'READ_FILE' in content and not is_tool:
                file_match = _re.search(r'READ_FILE[:\s]+(\S+)', content, _re.IGNORECASE)
                if file_match:
                    fn = file_match.group(1).lower()
                    if fn in seen_files:
                        continue
                    seen_files.add(fn)

            if is_tool and '[FILE_CONTENT]' in content and seen_files:
                for fn in list(seen_files):
                    if fn in content.lower():
                        result.append({'role': role, 'content': f'[FILE_CONTENT] {fn} (already read, see above)', 'is_tool_output': True, 'compressed': True})
                        break
                else:
                    result.append(msg)
                continue

            # Truncate very long non-tool user messages (typically system follow-ups)
            # Keep first 400 chars (task progress, instructions) and last 400 chars
            # (next task hint, warnings). This prevents 5K+ char follow-ups from
            # bloating the context window across many turns.
            if role == 'user' and not is_tool and len(content) > 3000:
                head = content[:400]
                tail = content[-400:]
                truncated = f"{head}\n... [follow-up truncated: {len(content)} chars total] ...\n{tail}"
                compressed_msg = dict(msg)
                compressed_msg['content'] = truncated
                result.append(compressed_msg)
                continue

            result.append(msg)
        return result

    def _estimate_message_tokens(self, message: Dict[str, Any]) -> int:
        content = str((message or {}).get('content', '') or '')
        reasoning = (message or {}).get('reasoning_content')
        if isinstance(reasoning, str) and reasoning:
            content += reasoning
        return max(1, int(len(content) / 4) or 1)

    def _optimize_message_history(self, full_messages: List[Dict[str, Any]], input_budget: int) -> List[Dict[str, Any]]:
        system_msgs = [m for m in full_messages if m.get('role') == 'system']
        non_system = [m for m in full_messages if m.get('role') != 'system']

        if len(non_system) <= 3:
            return full_messages

        non_system = self._compress_context_messages(non_system)

        # Build session memory summary BEFORE budgeting so its tokens are reserved.
        memory_summary = self.session_memory.get_summary(max_chars=1500)
        # Phase 4.1: augment with structured TurnMemory (recurring errors, last test, etc.)
        try:
            turn_summary = self.turn_memory.get_summary(max_chars=800)
            if turn_summary:
                memory_summary = (memory_summary + "\n" + turn_summary) if memory_summary else turn_summary
        except Exception:
            pass
        memory_msg = None
        if memory_summary:
            memory_msg = {"role": "system", "content": memory_summary}

        system_tokens = sum(self._estimate_message_tokens(m) for m in system_msgs)
        memory_tokens = self._estimate_message_tokens(memory_msg) if memory_msg else 0
        budget_for_non_system = max(256, int(input_budget) - system_tokens - memory_tokens)

        first_user = None
        for msg in non_system:
            if msg.get('role') == 'user':
                first_user = msg
                break

        anchor_msg = None
        anchor_tokens = 0
        if first_user is not None:
            anchor_tokens = self._estimate_message_tokens(first_user)
            if anchor_tokens < budget_for_non_system:
                anchor_msg = first_user

        remaining_budget = max(128, budget_for_non_system - anchor_tokens)

        # Phase 4.2: score-based smart selection
        candidates = []
        for msg in non_system:
            if anchor_msg is not None and msg is anchor_msg:
                continue
            candidates.append((msg, self._score_message_importance(msg), self._estimate_message_tokens(msg)))

        # Sort by score ascending (least important first) to decide what to drop
        candidates.sort(key=lambda x: x[1])

        kept = []
        kept_tokens = 0
        for msg, _score, tokens in candidates:
            if kept_tokens + tokens <= remaining_budget:
                kept.append(msg)
                kept_tokens += tokens

        # Restore chronological order for kept messages
        kept_ids = {id(m) for m in kept}
        trimmed_non_system = [msg for msg in non_system if id(msg) in kept_ids]

        if anchor_msg is not None and anchor_msg not in trimmed_non_system:
            trimmed_non_system = [anchor_msg] + trimmed_non_system
        elif not trimmed_non_system and non_system:
            trimmed_non_system = [non_system[-1]]

        logging.info(
            f"Context optimized: kept {len(trimmed_non_system)} non-system messages + session memory within ~{input_budget} token budget"
        )

        result = list(system_msgs)
        if memory_msg:
            result.append(memory_msg)
        result.extend(trimmed_non_system)
        return result

    def _build_continuation_state_context(self) -> str:
        """Summarize the current runtime state for continuation prompts."""
        parts = []

        if self.current_state:
            parts.append(f"ENGINE STATE: {self.current_state}")
        if self.current_goal:
            parts.append(f"GOAL: {self.current_goal}")
        if self.current_step:
            parts.append(f"CURRENT STEP: {self.current_step}")
        if self.current_plan:
            parts.append(f"PLAN: {str(self.current_plan)[:500]}")

        # Inject session memory so the AI remembers what was already done
        # even when the original verbose tool outputs were trimmed away.
        memory_summary = self.session_memory.get_summary(max_chars=1000)
        try:
            turn_summary = self.turn_memory.get_summary(max_chars=800)
            if turn_summary:
                memory_summary = (memory_summary + "\n" + turn_summary) if memory_summary else turn_summary
        except Exception:
            pass
        if memory_summary:
            parts.append(memory_summary)

        _read_files = self.get_read_files()
        if _read_files:
            parts.append(f"FILES READ: {', '.join(sorted(_read_files)[-5:])}")
        _failed_reads = self.get_failed_reads()
        if _failed_reads:
            parts.append(f"FAILED READS: {', '.join(sorted(_failed_reads)[-5:])}")

        if not parts:
            return "No saved continuation state. Use READ_FILE if needed."
        return "\n".join(parts)

    def _build_continuation_base_prompt(self) -> str:
        """Render the continuation prompt with live runtime state."""
        continuation_context = self._build_continuation_state_context()

        execution_prompt = self.prompt_manager.render_runtime_prompt(
            "continuation_execution",
            context=continuation_context,
        )
        if execution_prompt:
            return execution_prompt

        continuation_prompt = self.prompt_manager.render_runtime_prompt(
            "continuation",
            context=continuation_context,
        )
        if continuation_prompt:
            return continuation_prompt

        return "Continue from where you left off. Send only the missing code block. Skip repeating the full file content. Watch the token limit."

    def get_system_prompt(self, mode: str = "builder", intent_profile: Optional[str] = None, intent_state: Optional[Dict[str, Any]] = None):
        """AI için sistem promptunu hazırlar. Prompt manager'dan alır."""
        m = (mode or "").strip().lower()
        prompt_name = "chat_system" if m == "chat" else "main_system"

        fallback_prompt = self.prompt_manager.get_fallback_prompt(mode)

        # Phase 3: Stabilize system prompt for cache hit ratio.
        # file_list is intentionally OMITTED here. It changes every time
        # a new file is created, which breaks prefix-based caching on
        # providers like DeepSeek. The model can use LIST_FILES when it
        # needs the current file list, and already knows workspace_root.
        file_list = "(use LIST_FILES tool to discover workspace contents)"
        
        # Phase 3: read_files_info and failed_reads_info are trimmed from
        # the system prompt because they change every turn and break prefix
        # caching. The model already sees these via history/tool-output
        # messages.
        read_files_info = ""
        failed_reads_info = ""
        
        # Tool descriptions and enabled-tools list are maintained statically in
        # prompt_manager.py; the AI engine no longer injects a separate list here.
        formatted_prompt = self.prompt_manager.render_runtime_prompt(
            prompt_name,
            file_list=file_list,
            read_files_info=read_files_info,
            failed_reads_info=failed_reads_info,
            message="",  # Empty placeholder
            mode=mode,   # ACTIVE MODE inject için gerekli
            intent_profile=intent_profile,
            intent_state=intent_state,
            workspace_root=self.file_manager.root_path if self.file_manager else "",
        )
        if not formatted_prompt:
            formatted_prompt = self.prompt_manager.render_prompt_template(
                fallback_prompt,
                file_list=file_list,
                read_files_info=read_files_info,
                failed_reads_info=failed_reads_info,
                message="",
                mode=mode,
                workspace_root=self.file_manager.root_path if self.file_manager else "",
            )

        intent_key = str(intent_profile or "").strip().lower()
        intent_rules = INTENT_PROMPT_RULES.get(intent_key)
        if intent_rules:
            formatted_prompt = f"{formatted_prompt}\n\n{intent_rules}"

        # Phase 3: intent_hint_block is dynamic and changes per turn; skip
        # it in the system prompt to keep prefix caching stable.
        # The same hints are already injected into the user-turn context
        # by the orchestration layer when needed.

        # Phase 3: DETECTED STACK also changes as files are added/removed;
        # omit from system prompt to preserve cache stability.

        # Phase 4: deterministic budget enforcement (optional post-processing)
        try:
            from core.deterministic_prompt_builder import DeterministicPromptBuilder, DEFAULT_BUDGET
            _dpb = DeterministicPromptBuilder(
                template=formatted_prompt,
                budget=DEFAULT_BUDGET,
            )
            # Re-build with same content but enforce deterministic budgets
            formatted_prompt = _dpb.build(
                workspace_root=self.file_manager.root_path if self.file_manager else "",
                read_files_list=[],
                tool_descriptions="",
            )
        except Exception as dpb_err:
            logging.debug(f"[deterministic_prompt_builder] budget enforcement skipped: {dpb_err}")

        import hashlib
        _sp_hash = hashlib.sha256(formatted_prompt.encode()).hexdigest()[:16]
        logging.info("[get_system_prompt] hash=%s len=%d", _sp_hash, len(formatted_prompt))
        return formatted_prompt

    def _get_intent_specific_prompt_delta(
        self,
        mode: str = "builder",
        intent_profile: Optional[str] = None,
        intent_state: Optional[Dict[str, Any]] = None,
    ) -> str:
        """Return only the prompt blocks that differ from the stable core prompt.

        Computes delta by inspecting bundle differences and intent rules directly,
        avoiding brittle string-diff that breaks when prepended prompts change.
        """
        if not intent_profile:
            return ""

        intent_key = str(intent_profile).strip().lower()
        delta_parts: list[str] = []

        # 1. Intent-specific rule block
        intent_rules = INTENT_PROMPT_RULES.get(intent_key, "")
        if intent_rules:
            delta_parts.append(intent_rules)

        # 2. Intent-specific bundle blocks from prompt_manager
        try:
            prompt_name = "main_system" if (mode or "").strip().lower() != "chat" else "chat_system"
            base_bundle = self.prompt_manager.resolve_runtime_bundle(
                prompt_name, intent_profile=None, intent_state=None, mode=mode
            )
            full_bundle = self.prompt_manager.resolve_runtime_bundle(
                prompt_name, intent_profile=intent_profile, intent_state=intent_state, mode=mode
            )
            extra_blocks = [b for b in full_bundle if b not in base_bundle]
            for block_name in extra_blocks:
                prompt_cfg = self.prompt_manager.get_prompt(block_name)
                if prompt_cfg and prompt_cfg.is_active and prompt_cfg.content:
                    delta_parts.append(str(prompt_cfg.content).strip())
        except Exception:
            pass

        return "\n\n".join(delta_parts) if delta_parts else ""

    def get_models(self):
        """Lists available Ollama models."""
        try:
            model_list = ollama.list()
            return [model['model'] for model in model_list['models']]
        except Exception as e:
            logging.error(f"Failed to get Ollama models: {e}")
            return []

    def _resolve_auto_model_name(self, configured_model: str = "") -> str:
        configured = str(configured_model or "").strip()
        if configured and configured not in {"Auto Model", "Auto Model 1", "Auto Model 2"}:
            return configured

        discovered = []
        try:
            discovered = [
                str(model or "").strip()
                for model in (self.get_models() or [])
                if str(model or "").strip() and str(model or "").strip() not in {"Auto Model", "Auto Model 1", "Auto Model 2"}
            ]
        except Exception:
            discovered = []

        non_utility = [
            model for model in discovered
            if not any(token in model.lower() for token in ("embed", "embedding", "rerank", "whisper"))
        ]
        if non_utility:
            return non_utility[0]
        if discovered:
            return discovered[0]
        return "qwen3.5:2b"

    def _choose_anthropic_fallback_models(self, requested_model: str, candidates: List[str]) -> List[str]:
        requested = str(requested_model or "").strip().lower()

        ordered = []
        seen = set()
        for candidate in list(candidates or []):
            model_id = str(candidate or "").strip()
            if not model_id:
                continue
            lowered = model_id.lower()
            if lowered == requested or lowered in seen:
                continue
            seen.add(lowered)
            ordered.append(model_id)

        if not ordered:
            ordered = [
                "claude-3-5-sonnet-20240620",
                "claude-3-opus-20240229",
                "claude-3-sonnet-20240229",
                "claude-3-haiku-20240307",
                "claude-opus-4-6",
            ]
            ordered = [model_id for model_id in ordered if model_id.lower() != requested]

        family = next((name for name in ("opus", "sonnet", "haiku") if name in requested), "")
        if not family:
            return ordered

        family_first = [model_id for model_id in ordered if family in model_id.lower()]
        remainder = [model_id for model_id in ordered if family not in model_id.lower()]
        return family_first + remainder

    def _get_temperature_for_intent(self, intent_profile: str | None) -> float | None:
        """Return temperature tuned for the detected intent."""
        mapping: dict[str, float] = {
            "chat": 0.7,
            "analyze_explain": 0.3,
            "create": 0.1,
            "edit": 0.1,
            "debug_fix": 0.2,
            "test_run": 0.1,
        }
        return mapping.get(intent_profile) if intent_profile else None

    def chat(
        self,
        messages: Any,
        options: dict[str, Any] | None = None,
        stream: bool = False,
        is_continuation: bool = False,
    ) -> Any:
        """Chat with AI. Returns generator if stream=True."""
        if isinstance(messages, str):
            messages = [{"role": "user", "content": messages}]

        # Handle "Auto Model" slots - replace with actual model
        with self._model_name_lock:
            if self.model_name in {"Auto Model", "Auto Model 1", "Auto Model 2"}:
                logging.warning("AI Engine chat called with '%s' - resolving actual model", self.model_name)
                settings = get_settings()
                configured_model = str(getattr(settings, "ai_model", "") or "").strip()
                actual_model = self._resolve_auto_model_name(configured_model)
                if configured_model and configured_model not in {"Auto Model", "Auto Model 1", "Auto Model 2"}:
                    logging.info(f"Auto Model replaced with configured model: {actual_model}")
                elif actual_model == "qwen3.5:2b":
                    logging.warning("Auto Model had no configured or discovered runtime model; using built-in fallback model")
                else:
                    logging.info(f"Auto Model resolved to discovered local model: {actual_model}")
                self.model_name = actual_model
        
        # [SECURITY] Rate limit check
        try:
            rate_limiter = _get_rate_limiter()
            rate_limit_key = f"ai_chat:{self.model_name}:{'stream' if stream else 'sync'}:{'continuation' if is_continuation else 'primary'}"
            if not rate_limiter.allow(rate_limit_key):
                logging.warning("[SECURITY] Rate limit exceeded - AI call blocked")
                if stream:
                    def _rate_limit_err():
                        yield {"message": {"content": "[SECURITY] Rate limit exceeded. Please wait a moment."}}
                        yield {"done": True, "done_reason": "rate_limited"}
                    return _rate_limit_err()
                return "[SECURITY] Rate limit exceeded. Please wait a moment."
        except Exception as e:
            logging.debug(f"Rate limit check error (non-critical): {e}")
        
        # [SECURITY] Input sanitization check
        try:
            sanitizer = _get_input_sanitizer()
            for msg in messages:
                content = msg.get('content', '')
                if isinstance(content, str):
                    is_safe, issues = sanitizer.sanitize_ai_input(content)
                    if not is_safe and issues:
                        high_risk = [i for i in issues if i.severity in ['HIGH', 'CRITICAL']]
                        if high_risk:
                            blocked_msg = high_risk[0].message
                            logging.warning(f"[SECURITY] High-risk input detected: {blocked_msg}")
                            if stream:
                                def _input_err(_blocked_msg=blocked_msg):
                                    yield {"message": {"content": f"[SECURITY] Input blocked: {_blocked_msg}"}}
                                    yield {"done": True, "done_reason": "input_blocked"}
                                return _input_err()
                            return f"[SECURITY] Input blocked: {blocked_msg}"
        except Exception as e:
            logging.debug(f"Input sanitization error (non-critical): {e}")
        
        # Debug: Log messages
        logging.info(f"AI Engine chat called - Model: {self.model_name}")
        logging.info(f"Messages count: {len(messages)}")
        logging.info(f"Stream: {stream}, Continuation: {is_continuation}")
        
        # Change system prompt for continuation mode
        backend_options: Optional[Dict[str, Any]] = dict(options) if isinstance(options, dict) else None

        # [INTENT-AWARE TEMPERATURE] Tune inference params for the detected intent
        try:
            _intent_for_temp = options.get("intent") if isinstance(options, dict) else None
        except Exception:
            _intent_for_temp = None
        if _intent_for_temp:
            _tuned_temp = self._get_temperature_for_intent(_intent_for_temp)
            if _tuned_temp is not None and backend_options is not None:
                backend_options.setdefault("temperature", _tuned_temp)

        if is_continuation:
            base_content = self._build_continuation_base_prompt()
            
            # NOTE: Add context information (minimal for execution mode)
            _read_files = self.get_read_files()
            read_files_info = ""
            if _read_files:
                read_files_info = f"\nFILES READ: {', '.join(sorted(_read_files)[-5:])}"  # Last 5 only
            
            system_content = f"""{base_content}

WORKING CONTEXT:
{read_files_info}

IMPORTANT: If you don't remember state, use READ_FILE. Then immediate tool call."""
            
            system_messages = [{'role': 'system', 'content': system_content}]
        else:
            mode = "builder"
            intent_profile = None
            intent_state = None
            if isinstance(options, dict):
                try:
                    mode = (options.get("mode") or "builder")
                except Exception:
                    mode = "builder"
                try:
                    intent_profile = options.get("intent")
                except Exception:
                    intent_profile = None
                try:
                    intent_state = options.get("intent_state")
                except Exception:
                    intent_state = None
                try:
                    backend_options = dict(options)
                    backend_options.pop("mode", None)
                    backend_options.pop("intent", None)
                    backend_options.pop("intent_state", None)
                except Exception:
                    backend_options = options
            # Phase 5: Stable core system prompt + separate intent-specific message
            # for prefix cache stability across intent changes.
            core_system = self.get_system_prompt(mode=mode, intent_profile=None, intent_state=None)
            system_messages = [{'role': 'system', 'content': core_system}]
            
            if intent_profile:
                delta = self._get_intent_specific_prompt_delta(
                    mode=mode,
                    intent_profile=intent_profile,
                    intent_state=intent_state
                )
                if delta:
                    system_messages.append({'role': 'system', 'content': delta})
        
        # ONLY skip system prompt if the last message has an image (for Vision models)
        # Some models have issues receiving system prompt and image simultaneously.
        full_messages = system_messages + messages

        # Log split system messages for observability
        if len(system_messages) > 1:
            logging.info(
                "[chat] split_system_msgs=%d core_len=%d delta_len=%d",
                len(system_messages),
                len(system_messages[0].get("content", "")),
                sum(len(m.get("content", "")) for m in system_messages[1:]),
            )

        # Refresh session memory with any new messages since the last chat call.
        # This guarantees the AI remembers what was done even when verbose tool
        # outputs are later trimmed from the context window.
        new_messages = messages[self._session_memory_last_index:]
        self._session_memory_last_index = len(messages)
        if new_messages:
            try:
                self.session_memory.ingest_messages(new_messages)
            except Exception as e:
                logging.debug(f"Session memory ingestion error (non-critical): {e}")

        # Context Window Optimization
        try:
            _get_context_manager()
            total_chars = sum(len(str(m.get('content', ''))) for m in full_messages)
            estimated_tokens = int(total_chars / 4)
            
            _context_window_tokens, _reserve_tokens, input_budget = self._resolve_runtime_chat_limits()

            if estimated_tokens > input_budget:
                logging.warning(f"Context size {estimated_tokens} tokens exceeds limit {input_budget}, optimizing...")
                full_messages = self._optimize_message_history(full_messages, input_budget)
        except Exception as e:
            logging.debug(f"Context optimization error (non-critical): {e}")
        
        # Debug: Log full messages
        for i, msg in enumerate(full_messages):
            logging.info(f"Message {i}: {msg.get('role', 'unknown')} - {len(str(msg.get('content', '')))} chars")
        
        try:
            provider_options = backend_options if backend_options is not None else options
            provider_result = self._try_provider_chat(full_messages, options=provider_options, stream=stream)
            if provider_result is not None:
                return provider_result

            # Vision model check (Optional: Warn if model doesn't support vision)
            # But Ollama usually handles this automatically.
            if stream:
                logging.info("Starting stream chat...")
                try:
                    from core.adaptive_config import adaptive_get_int
                    _num_ctx = adaptive_get_int('ollama_num_ctx')
                    _num_predict = adaptive_get_int('ollama_num_predict')
                    _num_thread = adaptive_get_int('ollama_num_thread')
                except Exception:
                    _num_ctx, _num_predict, _num_thread = 16384, 8192, 8
                opts = {
                    'temperature': 0.5,
                    'top_p': 0.9,
                    'repeat_penalty': 1.1,
                    'num_ctx': _num_ctx,
                    'num_predict': max(_num_predict, 256),
                    'num_thread': _num_thread,
                }
                if not (options or {}).get('_skip_stop_tokens'):
                    opts['stop'] = ['<|endoftext|>', '\n\nUser:', '\n\nAssistant:']
                if backend_options:
                    try:
                        opts.update(backend_options)
                    except Exception as e:
                        logging.debug(f"Options update ignored: {e}")
                elif options:
                    try:
                        opts.update(options)
                    except Exception:
                        pass
                opts.pop('_skip_stop_tokens', None)
                return ollama.chat(
                    model=self.model_name,
                    messages=full_messages,
                    options=opts,
                    stream=True
                )
            
            logging.info("Starting normal chat...")
            try:
                from core.adaptive_config import adaptive_get_int
                _num_ctx_n = adaptive_get_int('ollama_num_ctx')
                _num_predict_n = adaptive_get_int('ai_max_tokens')
                _num_thread_n = adaptive_get_int('ollama_num_thread')
            except Exception:
                _num_ctx_n, _num_predict_n, _num_thread_n = int(get_settings().ai_context_length or 16000), int(get_settings().ai_max_tokens or 4096), 8
            opts = {
                'temperature': 0.1,
                'top_p': 0.8,
                'repeat_penalty': 1.2,
                'num_ctx': _num_ctx_n,
                'num_predict': max(_num_predict_n, 256),
                'num_thread': _num_thread_n,
            }
            if not (options or {}).get('_skip_stop_tokens'):
                opts['stop'] = ['<|endoftext|>', '\n\nUser:', '\n\nAssistant:']
            if backend_options:
                try:
                    opts.update(backend_options)
                except Exception as e:
                    logging.debug(f"Options update ignored: {e}")
            elif options:
                try:
                    opts.update(options)
                except Exception as e:
                    logging.debug(f"Options update ignored: {e}")
            opts.pop('_skip_stop_tokens', None)
            response = ollama.chat(
                model=self.model_name,
                messages=full_messages,
                options=opts
            )
            
            response_content = response['message']['content']
            
            # WARNING: Behavior Control: Enforce limits
            if self.enforce_behavior_control:
                response_content = self._enforce_response_limits(response_content)
                response_content = self._enforce_thought_limit(response_content)
            
            # WARNING: Loop detection check
            if self.detect_loop(response_content):
                logging.warning("[SECURITY] Loop detected! Resetting response history.")
                self.reset_response_history()
                return self._get_loop_recovery_message()
            
            return response_content
            
        except Exception as e:
            logging.error(f"AI provider chat error: {e}")
            if stream:
                err_text = self._format_ai_communication_error(e)
                def _err(text=err_text):
                    yield {"message": {"content": text}}
                    yield {"done": True, "done_reason": "error"}
                return _err()
            return self._format_ai_communication_error(e)

    def _try_provider_chat(self, full_messages, options=None, stream: bool = False):
        """
        Try provider chat. Auto-detect provider from model name.
        Format: provider:model or model (auto-detection)
        """
        model_name = (self.model_name or "").strip()
        if not model_name:
            return None

        # Automatic provider detection patterns from model name
        # NOTE: Automatic provider detection patterns from model name
        provider = None
        raw_model = model_name

        if ":" in model_name:
            # Old format: provider:model
            provider, raw_model = model_name.split(":", 1)
            provider = (provider or "").strip().lower()
            raw_model = (raw_model or "").strip()
        else:
            # NOTE: New auto-detection: determine provider from model name
            model_lower = model_name.lower()
            if model_lower.startswith("kimi-") or model_lower.startswith("moonshot-"):
                provider = "kimi"
            elif model_lower.startswith("claude-"):
                provider = "anthropic"
            elif model_lower.startswith("gpt-") or model_lower.startswith("o1-") or model_lower.startswith("o3-"):
                provider = "openai"
            elif model_lower.startswith("deepseek-"):
                provider = "deepseek"
            elif model_lower.startswith("gemini-"):
                provider = "google"
            elif model_lower.startswith("grok-"):
                provider = "xai"
            else:
                # Provider not detected, fall back to Ollama
                return None

        if provider == "anthropic":
            return self._execute_provider_chat_with_usage(
                provider,
                raw_model,
                stream,
                lambda: self._anthropic_stream(full_messages, raw_model, options=options) if stream else self._anthropic_messages(full_messages, raw_model, options=options)
            )

        if provider == "deepseek":
            return self._execute_provider_chat_with_usage(
                provider,
                raw_model,
                stream,
                lambda: self._deepseek_stream(full_messages, raw_model, options=options) if stream else self._deepseek_messages(full_messages, raw_model, options=options)
            )

        if provider == "openai":
            return self._execute_provider_chat_with_usage(
                provider,
                raw_model,
                stream,
                lambda: self._openai_stream(full_messages, raw_model, options=options) if stream else self._openai_messages(full_messages, raw_model, options=options)
            )

        if provider == "xai":
            return self._execute_provider_chat_with_usage(
                provider,
                raw_model,
                stream,
                lambda: self._xai_stream(full_messages, raw_model, options=options) if stream else self._xai_messages(full_messages, raw_model, options=options)
            )

        if provider == "google":
            return self._execute_provider_chat_with_usage(
                provider,
                raw_model,
                stream,
                lambda: self._google_stream(full_messages, raw_model, options=options) if stream else self._google_messages(full_messages, raw_model, options=options)
            )

        if provider == "openrouter":
            return self._execute_provider_chat_with_usage(
                provider,
                raw_model,
                stream,
                lambda: self._openrouter_stream(full_messages, raw_model, options=options) if stream else self._openrouter_messages(full_messages, raw_model, options=options)
            )

        if provider == "azure":
            return self._execute_provider_chat_with_usage(
                provider,
                raw_model,
                stream,
                lambda: self._azure_stream(full_messages, raw_model, options=options) if stream else self._azure_messages(full_messages, raw_model, options=options)
            )

        # NOTE: Kimi provider desteği
        if provider == "kimi":
            return self._execute_provider_chat_with_usage(
                provider,
                raw_model,
                stream,
                lambda: self._kimi_stream(full_messages, raw_model, options=options) if stream else self._kimi_messages(full_messages, raw_model, options=options)
            )

        return None

    def _report_remote_provider_usage(self, provider: str, raw_model: str, success: bool) -> None:
        api_key_id = get_runtime_provider_api_key_id(provider)
        if not api_key_id:
            return
        try:
            from core.remote_model_client import get_remote_client

            client = get_remote_client()
            reported = client.report_usage(f"{provider}:{raw_model}", api_key_id, success=success)
            if not reported:
                logging.debug("Remote usage report returned unsuccessful for provider %s key_id=%s", provider, api_key_id)
        except Exception as exc:
            logging.debug("Remote usage report failed for provider %s key_id=%s: %s", provider, api_key_id, exc)

    def _wrap_provider_stream_usage(self, stream_obj, provider: str, raw_model: str):
        def _tracked_stream():
            usage_reported = False
            try:
                for chunk in stream_obj:
                    if isinstance(chunk, dict) and chunk.get("done"):
                        done_reason = str(chunk.get("done_reason") or "").strip().lower()
                        self._report_remote_provider_usage(provider, raw_model, success=(done_reason != "error"))
                        usage_reported = True
                    yield chunk
            except Exception:
                if not usage_reported:
                    self._report_remote_provider_usage(provider, raw_model, success=False)
                raise
        return _tracked_stream()

    def _proxy_sse_stream(self, provider: str, payload):
        from core.remote_model_client import get_remote_client

        client = get_remote_client()
        stop_reason = None
        reasoning_buffer: list[str] = []
        resp = None
        buf = b""
        data_lines = []
        _saw_data_prefix = False
        # Force streaming flag so proxy server enters SSE mode
        if isinstance(payload, dict):
            payload = {**payload, "stream": True}
        try:
            try:
                resp = client.open_proxy_stream(provider, payload)
            except Exception as exc:
                text = str(exc)
                lower = text.lower()
                if isinstance(exc, TimeoutError) or "timed out" in lower:
                    yield {"done": True, "done_reason": "timeout", "error": text}
                    return
                if isinstance(exc, (ConnectionResetError, OSError)) or "10054" in lower or "forcibly closed" in lower:
                    yield {"done": True, "done_reason": "connection_reset", "error": text}
                    return
                raise
            while True:
                if self.stop_event.is_set():
                    break

                try:
                    # Larger buffer for proxy batch responses
                    chunk = resp.read(8192)
                except Exception as exc:
                    text = str(exc)
                    lower = text.lower()
                    if isinstance(exc, TimeoutError) or "timed out" in lower:
                        yield {"done": True, "done_reason": "timeout", "error": text}
                        return
                    if isinstance(exc, (ConnectionResetError, OSError)) or "10054" in lower or "forcibly closed" in lower:
                        yield {"done": True, "done_reason": "connection_reset", "error": text}
                        return
                    raise
                if not chunk:
                    break
                buf += chunk

                # Track whether we ever see SSE data: prefix
                if b"data:" in buf:
                    _saw_data_prefix = True

                while b"\n" in buf:
                    line, buf = buf.split(b"\n", 1)
                    line = line.rstrip(b"\r")

                    if not line:
                        if not data_lines:
                            continue
                        joined = "\n".join(data_lines)
                        data_lines = []
                        if joined.strip() == "[DONE]":
                            done_reason = "stop"
                            if stop_reason:
                                done_reason = str(stop_reason)
                            if reasoning_buffer:
                                self._last_api_usage["reasoning_content"] = "".join(reasoning_buffer)
                            yield {"done": True, "done_reason": done_reason}
                            return
                        try:
                            obj = json.loads(joined)
                        except Exception:
                            continue
                        try:
                            usage = obj.get("usage") or {}
                            self._last_api_usage = {
                                "provider": provider,
                                "prompt_tokens": usage.get("prompt_tokens"),
                                "completion_tokens": usage.get("completion_tokens"),
                                "total_tokens": usage.get("total_tokens"),
                            }
                            hit = usage.get("prompt_cache_hit_tokens")
                            miss = usage.get("prompt_cache_miss_tokens")
                            if hit is not None or miss is not None:
                                total = (hit or 0) + (miss or 0)
                                ratio = ((hit or 0) / total * 100) if total else 0
                                logging.info(f"[{provider} Cache] hit={hit} miss={miss} ratio={ratio:.1f}%")
                                self._last_api_usage["prompt_cache_hit_tokens"] = hit
                                self._last_api_usage["prompt_cache_miss_tokens"] = miss
                                self._last_api_usage["prompt_cache_total_tokens"] = total
                                self._last_api_usage["cache_hit_ratio"] = round(ratio, 1)
                        except Exception:
                            pass
                        if isinstance(obj, dict) and "error" in obj and not obj.get("choices"):
                            raise ValueError(str(obj.get("error") or "proxy upstream error"))
                        try:
                            choices = obj.get("choices") or []
                            for ch in choices:
                                if not isinstance(ch, dict):
                                    continue
                                if ch.get("finish_reason") is not None:
                                    stop_reason = ch.get("finish_reason")
                                delta = ch.get("delta") or {}
                                reasoning = delta.get("reasoning_content")
                                if isinstance(reasoning, str) and reasoning:
                                    reasoning_buffer.append(reasoning)
                                    yield {"thinking": reasoning}
                                text = delta.get("content")
                                if isinstance(text, str) and text:
                                    yield {"message": {"content": text}}
                        except Exception:
                            continue
                        continue

                    if line.startswith(b"data:"):
                        try:
                            value = line[len(b"data:"):].lstrip().decode("utf-8", errors="replace")
                        except Exception:
                            value = ""
                        data_lines.append(value)

            # NON-STREAMING FALLBACK: proxy returned JSON without SSE wrapping
            if not _saw_data_prefix and buf:
                try:
                    raw = buf.decode("utf-8", errors="replace").strip()
                    if raw:
                        obj = json.loads(raw)
                        if isinstance(obj, dict):
                            if "error" in obj and not obj.get("choices"):
                                raise ValueError(str(obj.get("error") or "proxy upstream error"))
                            choices = obj.get("choices") or []
                            for ch in choices:
                                if not isinstance(ch, dict):
                                    continue
                                msg = ch.get("message") or {}
                                text = msg.get("content")
                                if isinstance(text, str) and text:
                                    yield {"message": {"content": text}}
                            yield {"done": True, "done_reason": "stop"}
                            return
                except ValueError:
                    raise
                except Exception:
                    pass

            done_reason = "stop"
            if stop_reason:
                done_reason = str(stop_reason)
            yield {"done": True, "done_reason": done_reason}
        finally:
            if resp is not None:
                try:
                    resp.close()
                except Exception:
                    pass

    def _execute_provider_chat_with_usage(self, provider: str, raw_model: str, stream: bool, provider_call):
        try:
            result = provider_call()
        except Exception:
            self._report_remote_provider_usage(provider, raw_model, success=False)
            raise

        if stream:
            return self._wrap_provider_stream_usage(result, provider, raw_model)

        self._report_remote_provider_usage(provider, raw_model, success=True)
        return result

    def _azure_messages(self, full_messages, raw_model: str, options=None) -> str:
        api_key = get_effective_provider_api_key("azure")
        if not api_key:
            raise ValueError("Azure API key not set. Use + Add Models... â†’ Azure to save it.")

        cfg = get_provider_config("azure")
        endpoint = str(cfg.get("endpoint") or "").strip().rstrip("/")
        api_version = str(cfg.get("api_version") or "2024-02-15-preview").strip()
        if not endpoint:
            raise ValueError("Azure endpoint not set. Use + Add Models... â†’ Azure to save it.")

        deployment = (raw_model or "").strip()
        if not deployment:
            raise ValueError("Azure deployment not set. Choose model like azure:<deployment>.")

        max_tokens = int(get_settings().ai_max_tokens or 4096)
        temperature = 0.1
        if options:
            try:
                if "num_predict" in options:
                    max_tokens = int(options["num_predict"])
                elif "max_tokens" in options:
                    max_tokens = int(options["max_tokens"])
            except Exception:
                pass
            try:
                if "temperature" in options:
                    temperature = float(options["temperature"])
            except Exception:
                pass

        messages_payload = []
        for m in full_messages:
            role = (m.get("role") or "").strip()
            content = m.get("content", "")
            if content is None:
                content = ""
            if not isinstance(content, str):
                content = str(content)
            imgs = m.get("images")
            if role == "user" and isinstance(imgs, list) and imgs:
                parts = []
                if content.strip():
                    parts.append({"type": "text", "text": content})
                for b64 in imgs:
                    if isinstance(b64, str) and b64.strip():
                        parts.append({"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b64.strip()}"}})
                messages_payload.append({"role": role, "content": parts})
            else:
                messages_payload.append({"role": role, "content": content})

        payload = {
            "messages": messages_payload,
            "temperature": temperature,
            "max_tokens": max_tokens,
            "stream": False
        }
        try:
            stop_seqs = None
            if options:
                stop_seqs = options.get("stop") or options.get("stop_sequences")
            if isinstance(stop_seqs, (list, tuple)):
                stop_seqs = [str(s) for s in stop_seqs if s is not None and str(s)]
            elif isinstance(stop_seqs, str) and stop_seqs.strip():
                stop_seqs = [stop_seqs.strip()]
            else:
                stop_seqs = None
            if stop_seqs:
                payload["stop"] = stop_seqs
        except Exception:
            pass

        url = f"{endpoint}/openai/deployments/{deployment}/chat/completions?api-version={api_version}"
        data = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(url, data=data, method="POST")
        req.add_header("Content-Type", "application/json")
        req.add_header("api-key", api_key)

        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
        except urllib.error.HTTPError as e:
            raw_err = e.read().decode("utf-8", errors="replace") if hasattr(e, "read") else str(e)
            code = getattr(e, "code", None)
            raise ValueError(f"Azure API error ({code}): {raw_err}") from e

        try:
            parsed = json.loads(raw)
        except Exception:
            return raw

        try:
            choices = parsed.get("choices") or []
            if choices and isinstance(choices[0], dict):
                msg = choices[0].get("message") or {}
                content = msg.get("content")
                if isinstance(content, str):
                    return content
        except Exception:
            pass
        return ""

    def _azure_stream(self, full_messages, raw_model: str, options=None):
        api_key = get_effective_provider_api_key("azure")
        if not api_key:
            raise ValueError("Azure API key not set. Use + Add Models... â†’ Azure to save it.")

        cfg = get_provider_config("azure")
        endpoint = str(cfg.get("endpoint") or "").strip().rstrip("/")
        api_version = str(cfg.get("api_version") or "2024-02-15-preview").strip()
        if not endpoint:
            raise ValueError("Azure endpoint not set. Use + Add Models... â†’ Azure to save it.")

        deployment = (raw_model or "").strip()
        if not deployment:
            raise ValueError("Azure deployment not set. Choose model like azure:<deployment>.")

        max_tokens = int(get_settings().ai_max_tokens or 4096)
        temperature = 0.1
        if options:
            try:
                if "num_predict" in options:
                    max_tokens = int(options["num_predict"])
                elif "max_tokens" in options:
                    max_tokens = int(options["max_tokens"])
            except Exception:
                pass
            try:
                if "temperature" in options:
                    temperature = float(options["temperature"])
            except Exception:
                pass

        messages_payload = []
        for m in full_messages:
            role = (m.get("role") or "").strip()
            content = m.get("content", "")
            if content is None:
                content = ""
            if not isinstance(content, str):
                content = str(content)
            imgs = m.get("images")
            if role == "user" and isinstance(imgs, list) and imgs:
                parts = []
                if content.strip():
                    parts.append({"type": "text", "text": content})
                for b64 in imgs:
                    if isinstance(b64, str) and b64.strip():
                        parts.append({"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b64.strip()}"}})
                messages_payload.append({"role": role, "content": parts})
            else:
                messages_payload.append({"role": role, "content": content})

        payload = {
            "messages": messages_payload,
            "temperature": temperature,
            "max_tokens": max_tokens,
            "stream": True
        }
        try:
            stop_seqs = None
            if options:
                stop_seqs = options.get("stop") or options.get("stop_sequences")
            if isinstance(stop_seqs, (list, tuple)):
                stop_seqs = [str(s) for s in stop_seqs if s is not None and str(s)]
            elif isinstance(stop_seqs, str) and stop_seqs.strip():
                stop_seqs = [stop_seqs.strip()]
            else:
                stop_seqs = None
            if stop_seqs:
                payload["stop"] = stop_seqs
        except Exception:
            pass

        url = f"{endpoint}/openai/deployments/{deployment}/chat/completions?api-version={api_version}"
        data = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(url, data=data, method="POST")
        req.add_header("Content-Type", "application/json")
        req.add_header("Accept", "text/event-stream")
        req.add_header("api-key", api_key)

        def _gen():
            stop_reason = None
            try:
                with urllib.request.urlopen(req, timeout=60) as resp:
                    data_lines = []
                    while True:
                        if self.stop_event.is_set():
                            break
                        line = resp.readline()
                        if not line:
                            break
                        s = line.decode("utf-8", errors="replace").strip("\r\n")
                        if not s:
                            if not data_lines:
                                continue
                            joined = "\n".join(data_lines)
                            data_lines = []
                            if joined.strip() == "[DONE]":
                                break
                            try:
                                obj = json.loads(joined)
                            except Exception:
                                continue
                            try:
                                choices = obj.get("choices") or []
                                for ch in choices:
                                    if not isinstance(ch, dict):
                                        continue
                                    if ch.get("finish_reason") is not None:
                                        stop_reason = ch.get("finish_reason")
                                    delta = ch.get("delta") or {}
                                    text = delta.get("content")
                                    if isinstance(text, str) and text:
                                        yield {"message": {"content": text}}
                            except Exception:
                                continue
                            continue

                        if s.startswith("data:"):
                            data_lines.append(s[len("data:"):].lstrip())
                    done_reason = "stop"
                    if stop_reason:
                        done_reason = str(stop_reason)
                    yield {"done": True, "done_reason": done_reason}
            except urllib.error.HTTPError as e:
                raw_err = e.read().decode("utf-8", errors="replace") if hasattr(e, "read") else str(e)
                code = getattr(e, "code", None)
                raise ValueError(f"Azure API error ({code}): {raw_err}") from e
        return _gen()

    def list_azure_deployments(self) -> List[str]:
        api_key = get_provider_api_key("azure")
        if not api_key:
            raise ValueError("Azure API key not set.")
        cfg = get_provider_config("azure")
        endpoint = str(cfg.get("endpoint") or "").strip().rstrip("/")
        api_version = str(cfg.get("api_version") or "2024-02-15-preview").strip()
        if not endpoint:
            raise ValueError("Azure endpoint not set.")

        url_deployments = f"{endpoint}/openai/deployments?api-version={api_version}"
        req_m = urllib.request.Request(url_deployments, method="GET")
        req_m.add_header("api-key", api_key)
        try:
            with urllib.request.urlopen(req_m, timeout=20) as r:
                raw_m = r.read().decode("utf-8", errors="replace")
        except urllib.error.HTTPError as e:
            raw_err = e.read().decode("utf-8", errors="replace") if hasattr(e, "read") else str(e)
            code = getattr(e, "code", None)
            raise ValueError(f"Azure API error ({code}): {raw_err}") from e
        parsed_m = json.loads(raw_m)
        ids = self._extract_model_ids(parsed_m)
        return ids

    def _openrouter_messages(self, full_messages, raw_model: str, options=None) -> str:
        api_key = get_effective_provider_api_key("openrouter")

        model = (raw_model or "").strip() or "openai/gpt-4o-mini"

        max_tokens = int(get_settings().ai_max_tokens or 4096)
        temperature = 0.1
        if options:
            try:
                if "num_predict" in options:
                    max_tokens = int(options["num_predict"])
                elif "max_tokens" in options:
                    max_tokens = int(options["max_tokens"])
            except Exception:
                pass
            try:
                if "temperature" in options:
                    temperature = float(options["temperature"])
            except Exception:
                pass

        messages_payload = []
        for m in full_messages:
            role = (m.get("role") or "").strip()
            content = m.get("content", "")
            if content is None:
                content = ""
            if not isinstance(content, str):
                content = str(content)
            imgs = m.get("images")
            if role == "user" and isinstance(imgs, list) and imgs:
                parts = []
                if content.strip():
                    parts.append({"type": "text", "text": content})
                for b64 in imgs:
                    if isinstance(b64, str) and b64.strip():
                        parts.append({"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b64.strip()}"}})
                messages_payload.append({"role": role, "content": parts})
            else:
                messages_payload.append({"role": role, "content": content})

        payload = {
            "model": model,
            "messages": messages_payload,
            "temperature": temperature,
            "max_tokens": max_tokens,
            "stream": False
        }
        try:
            stop_seqs = None
            if options:
                stop_seqs = options.get("stop") or options.get("stop_sequences")
            if isinstance(stop_seqs, (list, tuple)):
                stop_seqs = [str(s) for s in stop_seqs if s is not None and str(s)]
            elif isinstance(stop_seqs, str) and stop_seqs.strip():
                stop_seqs = [stop_seqs.strip()]
            else:
                stop_seqs = None
            if stop_seqs:
                payload["stop"] = stop_seqs
        except Exception:
            pass

        settings = get_settings()
        proxy_enabled = bool(getattr(settings, "remote_proxy_enabled", True)) and not api_key
        if proxy_enabled:
            try:
                from core.remote_model_client import get_remote_client

                client = get_remote_client()
                proxied = client.proxy_chat("openrouter", payload)
                if not isinstance(proxied, dict) or not proxied.get("success"):
                    err = (proxied or {}).get("error") if isinstance(proxied, dict) else "proxy error"
                    if not api_key:
                        raise ValueError(f"OpenRouter proxy error: {err}")
                else:
                    content = proxied.get("content")
                    if isinstance(content, str):
                        return content
                    raw_content = proxied.get("raw")
                    if isinstance(raw_content, str):
                        return raw_content
            except Exception:
                if not api_key:
                    raise

        if not api_key:
            raise ValueError("OpenRouter API key not set. Use + Add Models... â†’ OpenRouter to save it.")

        url = "https://openrouter.ai/api/v1/chat/completions"
        data = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(url, data=data, method="POST")
        req.add_header("Content-Type", "application/json")
        req.add_header("Authorization", f"Bearer {api_key}")
        req.add_header("X-Title", "Vato AI Agent")

        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
        except urllib.error.HTTPError as e:
            raw_err = e.read().decode("utf-8", errors="replace") if hasattr(e, "read") else str(e)
            code = getattr(e, "code", None)
            raise ValueError(f"OpenRouter API error ({code}): {raw_err}") from e

        try:
            parsed = json.loads(raw)
        except Exception:
            return raw

        try:
            choices = parsed.get("choices") or []
            if choices and isinstance(choices[0], dict):
                msg = choices[0].get("message") or {}
                content = msg.get("content")
                if isinstance(content, str):
                    return content
        except Exception:
            pass
        return ""

    def _openrouter_stream(self, full_messages, raw_model: str, options=None):
        api_key = get_effective_provider_api_key("openrouter")

        model = (raw_model or "").strip() or "openai/gpt-4o-mini"

        max_tokens = int(get_settings().ai_max_tokens or 4096)
        temperature = 0.1
        if options:
            try:
                if "num_predict" in options:
                    max_tokens = int(options["num_predict"])
                elif "max_tokens" in options:
                    max_tokens = int(options["max_tokens"])
            except Exception:
                pass
            try:
                if "temperature" in options:
                    temperature = float(options["temperature"])
            except Exception:
                pass

        messages_payload = []
        for m in full_messages:
            role = (m.get("role") or "").strip()
            content = m.get("content", "")
            if content is None:
                content = ""
            if not isinstance(content, str):
                content = str(content)
            imgs = m.get("images")
            if role == "user" and isinstance(imgs, list) and imgs:
                parts = []
                if content.strip():
                    parts.append({"type": "text", "text": content})
                for b64 in imgs:
                    if isinstance(b64, str) and b64.strip():
                        parts.append({"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b64.strip()}"}})
                messages_payload.append({"role": role, "content": parts})
            else:
                messages_payload.append({"role": role, "content": content})

        payload = {
            "model": model,
            "messages": messages_payload,
            "temperature": temperature,
            "max_tokens": max_tokens,
            "stream": True
        }
        try:
            stop_seqs = None
            if options:
                stop_seqs = options.get("stop") or options.get("stop_sequences")
            if isinstance(stop_seqs, (list, tuple)):
                stop_seqs = [str(s) for s in stop_seqs if s is not None and str(s)]
            elif isinstance(stop_seqs, str) and stop_seqs.strip():
                stop_seqs = [stop_seqs.strip()]
            else:
                stop_seqs = None
            if stop_seqs:
                payload["stop"] = stop_seqs
        except Exception:
            pass

        settings = get_settings()
        proxy_enabled = bool(getattr(settings, "remote_proxy_enabled", True)) and not api_key
        if proxy_enabled:
            def _proxy_gen():
                try:
                    yield from self._proxy_sse_stream("openrouter", payload)
                except Exception as e:
                    if not api_key:
                        raise
                    raise ValueError(str(e)) from e
            return _proxy_gen()

        if not api_key:
            raise ValueError("OpenRouter API key not set. Use + Add Models... â†’ OpenRouter to save it.")

        url = "https://openrouter.ai/api/v1/chat/completions"
        data = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(url, data=data, method="POST")
        req.add_header("Content-Type", "application/json")
        req.add_header("Accept", "text/event-stream")
        req.add_header("Authorization", f"Bearer {api_key}")
        req.add_header("X-Title", "Vato AI Agent")

        def _gen():
            stop_reason = None
            try:
                with urllib.request.urlopen(req, timeout=60) as resp:
                    data_lines = []
                    while True:
                        if self.stop_event.is_set():
                            break
                        line = resp.readline()
                        if not line:
                            break
                        s = line.decode("utf-8", errors="replace").strip("\r\n")
                        if not s:
                            if not data_lines:
                                continue
                            joined = "\n".join(data_lines)
                            data_lines = []
                            if joined.strip() == "[DONE]":
                                break
                            try:
                                obj = json.loads(joined)
                            except Exception:
                                continue
                            try:
                                choices = obj.get("choices") or []
                                for ch in choices:
                                    if not isinstance(ch, dict):
                                        continue
                                    if ch.get("finish_reason") is not None:
                                        stop_reason = ch.get("finish_reason")
                                    delta = ch.get("delta") or {}
                                    text = delta.get("content")
                                    if isinstance(text, str) and text:
                                        yield {"message": {"content": text}}
                            except Exception:
                                continue
                            continue

                        if s.startswith("data:"):
                            data_lines.append(s[len("data:"):].lstrip())
                    done_reason = "stop"
                    if stop_reason:
                        done_reason = str(stop_reason)
                    yield {"done": True, "done_reason": done_reason}
            except urllib.error.HTTPError as e:
                raw_err = e.read().decode("utf-8", errors="replace") if hasattr(e, "read") else str(e)
                code = getattr(e, "code", None)
                raise ValueError(f"OpenRouter API error ({code}): {raw_err}") from e
        return _gen()

    def list_openrouter_models(self) -> List[str]:
        api_key = get_provider_api_key("openrouter")
        if not api_key:
            proxy_enabled = bool(getattr(get_settings(), "remote_proxy_enabled", True))
            if proxy_enabled:
                return ["openai/gpt-4o-mini", "openai/gpt-4o", "anthropic/claude-3.5-sonnet"]
            raise ValueError("OpenRouter API key not set.")
        url_models = "https://openrouter.ai/api/v1/models"
        req_m = urllib.request.Request(url_models, method="GET")
        req_m.add_header("Authorization", f"Bearer {api_key}")
        req_m.add_header("X-Title", "Vato AI Agent")
        try:
            with urllib.request.urlopen(req_m, timeout=20) as r:
                raw_m = r.read().decode("utf-8", errors="replace")
        except urllib.error.HTTPError as e:
            raw_err = e.read().decode("utf-8", errors="replace") if hasattr(e, "read") else str(e)
            code = getattr(e, "code", None)
            raise ValueError(f"OpenRouter API error ({code}): {raw_err}") from e
        parsed_m = json.loads(raw_m)
        ids = self._extract_model_ids(parsed_m)
        return ids

    def _google_messages(self, full_messages, raw_model: str, options=None) -> str:
        api_key = get_effective_provider_api_key("google")
        if not api_key:
            raise ValueError("Google API key not set. Use + Add Models... â†’ Google to save it.")

        model_id = (raw_model or "").strip() or "gemini-1.5-pro"
        model_name = model_id if model_id.startswith("models/") else f"models/{model_id}"

        max_tokens = int(get_settings().ai_max_tokens or 4096)
        temperature = 0.1
        if options:
            try:
                if "num_predict" in options:
                    max_tokens = int(options["num_predict"])
                elif "max_tokens" in options:
                    max_tokens = int(options["max_tokens"])
            except Exception:
                pass
            try:
                if "temperature" in options:
                    temperature = float(options["temperature"])
            except Exception:
                pass

        system_parts = []
        contents = []
        for m in full_messages:
            role = (m.get("role") or "").strip().lower()
            content = m.get("content", "")
            if content is None:
                content = ""
            if not isinstance(content, str):
                content = str(content)
            if role == "system":
                if content.strip():
                    system_parts.append(content.strip())
            elif role == "user":
                parts = []
                if content:
                    parts.append({"text": content})
                imgs = m.get("images")
                if isinstance(imgs, list) and imgs:
                    for b64 in imgs:
                        if isinstance(b64, str) and b64.strip():
                            parts.append({"inlineData": {"mimeType": "image/png", "data": b64.strip()}})
                if parts:
                    contents.append({"role": "user", "parts": parts})
            elif role == "assistant":
                contents.append({"role": "model", "parts": [{"text": content}]})

        payload = {
            "contents": contents,
            "generationConfig": {
                "temperature": temperature,
                "maxOutputTokens": max_tokens
            }
        }

        if system_parts:
            payload["systemInstruction"] = {"parts": [{"text": "\n\n".join(system_parts)}]}

        try:
            stop_seqs = None
            if options:
                stop_seqs = options.get("stop") or options.get("stop_sequences")
            if isinstance(stop_seqs, (list, tuple)):
                stop_seqs = [str(s) for s in stop_seqs if s is not None and str(s)]
            elif isinstance(stop_seqs, str) and stop_seqs.strip():
                stop_seqs = [stop_seqs.strip()]
            else:
                stop_seqs = None
            if stop_seqs:
                payload["generationConfig"]["stopSequences"] = stop_seqs
        except Exception:
            pass

        url = f"https://generativelanguage.googleapis.com/v1beta/{model_name}:generateContent"
        data = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(url, data=data, method="POST")
        req.add_header("Content-Type", "application/json")
        req.add_header("x-goog-api-key", api_key)

        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
        except urllib.error.HTTPError as e:
            raw_err = e.read().decode("utf-8", errors="replace") if hasattr(e, "read") else str(e)
            code = getattr(e, "code", None)
            raise ValueError(f"Google API error ({code}): {raw_err}") from e

        try:
            parsed = json.loads(raw)
        except Exception:
            return raw

        try:
            candidates = parsed.get("candidates") or []
            if candidates and isinstance(candidates[0], dict):
                c0 = candidates[0]
                content = c0.get("content") or {}
                parts = content.get("parts") or []
                out = ""
                for p in parts:
                    if isinstance(p, dict):
                        text = p.get("text")
                        if isinstance(text, str):
                            out += text
                return out
        except Exception:
            pass
        return ""

    def _google_stream(self, full_messages, raw_model: str, options=None):
        api_key = get_effective_provider_api_key("google")
        if not api_key:
            raise ValueError("Google API key not set. Use + Add Models... â†’ Google to save it.")

        model_id = (raw_model or "").strip() or "gemini-1.5-pro"
        model_name = model_id if model_id.startswith("models/") else f"models/{model_id}"

        max_tokens = int(get_settings().ai_max_tokens or 4096)
        temperature = 0.1
        if options:
            try:
                if "num_predict" in options:
                    max_tokens = int(options["num_predict"])
                elif "max_tokens" in options:
                    max_tokens = int(options["max_tokens"])
            except Exception:
                pass
            try:
                if "temperature" in options:
                    temperature = float(options["temperature"])
            except Exception:
                pass

        system_parts = []
        contents = []
        for m in full_messages:
            role = (m.get("role") or "").strip().lower()
            content = m.get("content", "")
            if content is None:
                content = ""
            if not isinstance(content, str):
                content = str(content)
            if role == "system":
                if content.strip():
                    system_parts.append(content.strip())
            elif role == "user":
                parts = []
                if content:
                    parts.append({"text": content})
                imgs = m.get("images")
                if isinstance(imgs, list) and imgs:
                    for b64 in imgs:
                        if isinstance(b64, str) and b64.strip():
                            parts.append({"inlineData": {"mimeType": "image/png", "data": b64.strip()}})
                if parts:
                    contents.append({"role": "user", "parts": parts})
            elif role == "assistant":
                contents.append({"role": "model", "parts": [{"text": content}]})

        payload = {
            "contents": contents,
            "generationConfig": {
                "temperature": temperature,
                "maxOutputTokens": max_tokens
            }
        }

        if system_parts:
            payload["systemInstruction"] = {"parts": [{"text": "\n\n".join(system_parts)}]}

        try:
            stop_seqs = None
            if options:
                stop_seqs = options.get("stop") or options.get("stop_sequences")
            if isinstance(stop_seqs, (list, tuple)):
                stop_seqs = [str(s) for s in stop_seqs if s is not None and str(s)]
            elif isinstance(stop_seqs, str) and stop_seqs.strip():
                stop_seqs = [stop_seqs.strip()]
            else:
                stop_seqs = None
            if stop_seqs:
                payload["generationConfig"]["stopSequences"] = stop_seqs
        except Exception:
            pass

        url = f"https://generativelanguage.googleapis.com/v1beta/{model_name}:streamGenerateContent?alt=sse"
        data = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(url, data=data, method="POST")
        req.add_header("Content-Type", "application/json")
        req.add_header("Accept", "text/event-stream")
        req.add_header("x-goog-api-key", api_key)

        def _gen():
            stop_reason = None
            try:
                with urllib.request.urlopen(req, timeout=60) as resp:
                    data_lines = []
                    while True:
                        if self.stop_event.is_set():
                            break
                        line = resp.readline()
                        if not line:
                            break
                        s = line.decode("utf-8", errors="replace").strip("\r\n")
                        if not s:
                            if not data_lines:
                                continue
                            joined = "\n".join(data_lines)
                            data_lines = []
                            if joined.strip() == "[DONE]":
                                break
                            try:
                                obj = json.loads(joined)
                            except Exception:
                                continue
                            try:
                                candidates = obj.get("candidates") or []
                                if candidates:
                                    c0 = candidates[0] if isinstance(candidates[0], dict) else None
                                    if c0 and c0.get("finishReason"):
                                        stop_reason = c0.get("finishReason")
                                    content = (c0 or {}).get("content") or {}
                                    parts = content.get("parts") or []
                                    for p in parts:
                                        text = p.get("text") if isinstance(p, dict) else None
                                        if isinstance(text, str) and text:
                                            yield {"message": {"content": text}}
                            except Exception:
                                continue
                            continue

                        if s.startswith("data:"):
                            data_lines.append(s[len("data:"):].lstrip())
                    done_reason = "stop"
                    if stop_reason:
                        done_reason = str(stop_reason)
                    yield {"done": True, "done_reason": done_reason}
            except urllib.error.HTTPError as e:
                raw_err = e.read().decode("utf-8", errors="replace") if hasattr(e, "read") else str(e)
                code = getattr(e, "code", None)
                raise ValueError(f"Google API error ({code}): {raw_err}") from e
        return _gen()

    def list_google_models(self) -> List[str]:
        api_key = get_provider_api_key("google")
        if not api_key:
            raise ValueError("Google API key not set.")
        url_models = "https://generativelanguage.googleapis.com/v1beta/models"
        req_m = urllib.request.Request(url_models, method="GET")
        req_m.add_header("x-goog-api-key", api_key)
        try:
            with urllib.request.urlopen(req_m, timeout=20) as r:
                raw_m = r.read().decode("utf-8", errors="replace")
        except urllib.error.HTTPError as e:
            raw_err = e.read().decode("utf-8", errors="replace") if hasattr(e, "read") else str(e)
            code = getattr(e, "code", None)
            raise ValueError(f"Google API error ({code}): {raw_err}") from e
        parsed_m = json.loads(raw_m)
        ids = []
        for d in parsed_m.get("models", []):
            if not isinstance(d, dict):
                continue
            name = d.get("name")
            if isinstance(name, str) and name:
                ids.append(name.replace("models/", "", 1))
        return ids

    def _provider_cfg(self, provider: str) -> dict:
        try:
            cfg = get_provider_config(provider)
            if isinstance(cfg, dict):
                return cfg
        except Exception:
            pass
        return {}

    def _cfg_bool(self, provider: str, key: str, default: bool) -> bool:
        cfg = self._provider_cfg(provider)
        try:
            if key in cfg:
                return bool(cfg.get(key))
        except Exception:
            pass
        return bool(default)

    def _cfg_str(self, provider: str, key: str, default: str = "") -> str:
        cfg = self._provider_cfg(provider)
        try:
            if key in cfg and cfg.get(key) is not None:
                return str(cfg.get(key)).strip()
        except Exception:
            pass
        return str(default or "").strip()

    def _cfg_int(self, provider: str, key: str, default: int) -> int:
        cfg = self._provider_cfg(provider)
        try:
            if key in cfg:
                value = cfg.get(key)
                if value is not None:
                    return int(value)
        except Exception:
            pass
        return int(default)

    def _kimi_base_url(self) -> str:
        base = self._cfg_str("kimi", "base_url", "https://api.moonshot.ai")
        if not base:
            base = "https://api.moonshot.ai"
        return base.rstrip("/")

    def _kimi_api_flavor(self, options=None) -> str:
        flavor = self._cfg_str("kimi", "api_flavor", "openai_chat").lower()
        try:
            if options and options.get("kimi_api_flavor"):
                flavor = str(options.get("kimi_api_flavor")).strip().lower()
        except Exception:
            pass
        return flavor or "openai_chat"

    def _apply_kimi_output_limit(self, payload: Dict[str, Any], max_tokens: int, api_flavor: str):
        flavor = str(api_flavor or "").strip().lower()
        if flavor in ("responses", "openai_responses", "compat_responses", "moonshot_responses"):
            payload["max_completion_tokens"] = int(max_tokens)
        else:
            payload["max_tokens"] = int(max_tokens)

    def _anthropic_cache_control(self, ttl_value: str = "") -> Dict[str, Any]:
        cc = {"type": "ephemeral"}
        ttl = str(ttl_value or "").strip().lower()
        if re.match(r"^\d+[smhd]$", ttl):
            cc["ttl"] = ttl
        return cc

    def _anthropic_cache_policy(self, options=None) -> Dict[str, Any]:
        mode = self._cfg_str("anthropic", "cache_mode", "auto").lower() or "auto"
        use_system_cache = self._cfg_bool("anthropic", "cache_system", True)
        ttl = self._cfg_str("anthropic", "cache_ttl", "")
        min_chars = self._cfg_int("anthropic", "cache_min_chars", 256)
        max_user_messages = self._cfg_int("anthropic", "cache_max_user_messages", 2)

        try:
            if options and options.get("anthropic_cache_mode"):
                mode = str(options.get("anthropic_cache_mode")).strip().lower() or mode
        except Exception:
            pass
        try:
            if options and "cache_system" in options:
                use_system_cache = bool(options.get("cache_system"))
            elif options and "anthropic_cache_system" in options:
                use_system_cache = bool(options.get("anthropic_cache_system"))
        except Exception:
            pass
        try:
            if options and options.get("anthropic_cache_ttl"):
                ttl = str(options.get("anthropic_cache_ttl")).strip().lower()
        except Exception:
            pass
        try:
            if options and options.get("anthropic_cache_min_chars") is not None:
                min_chars = int(options.get("anthropic_cache_min_chars"))
        except Exception:
            pass
        try:
            if options and options.get("anthropic_cache_max_user_messages") is not None:
                max_user_messages = int(options.get("anthropic_cache_max_user_messages"))
        except Exception:
            pass

        min_chars = max(32, int(min_chars or 256))
        max_user_messages = max(0, int(max_user_messages or 0))
        if mode not in ("off", "system", "auto", "aggressive"):
            mode = "auto"
        return {
            "mode": mode,
            "use_system_cache": bool(use_system_cache),
            "ttl": ttl,
            "min_chars": min_chars,
            "max_user_messages": max_user_messages,
        }

    def _apply_anthropic_cache(self, system_text: str, msg_list: List[Dict[str, Any]], policy: Dict[str, Any]):
        mode = str((policy or {}).get("mode") or "auto").lower()
        ttl = str((policy or {}).get("ttl") or "")
        use_system_cache = bool((policy or {}).get("use_system_cache", True))
        min_chars = int((policy or {}).get("min_chars") or 256)
        max_user_messages = int((policy or {}).get("max_user_messages") or 2)

        cache_control = self._anthropic_cache_control(ttl)
        system_payload = None
        if system_text:
            if use_system_cache and mode != "off":
                system_payload = [{"type": "text", "text": system_text, "cache_control": cache_control}]
            else:
                system_payload = system_text

        if mode in ("off", "system"):
            return system_payload, msg_list, 0

        if mode == "aggressive":
            cache_budget = max(1, max_user_messages if max_user_messages > 0 else 6)
        else:
            cache_budget = max(0, max_user_messages)

        if cache_budget <= 0:
            return system_payload, msg_list, 0

        out_messages = []
        cached_blocks = 0
        for msg in msg_list:
            role = str(msg.get("role") or "").strip()
            content_blocks = msg.get("content")
            if role != "user" or not isinstance(content_blocks, list):
                out_messages.append(msg)
                continue

            new_blocks = []
            for block in content_blocks:
                if not isinstance(block, dict):
                    new_blocks.append(block)
                    continue
                b = dict(block)
                text = b.get("text") if b.get("type") == "text" else None
                if (
                    isinstance(text, str)
                    and len(text.strip()) >= min_chars
                    and cached_blocks < cache_budget
                    and "cache_control" not in b
                ):
                    b["cache_control"] = cache_control
                    cached_blocks += 1
                new_blocks.append(b)

            msg_out = dict(msg)
            msg_out["content"] = new_blocks
            out_messages.append(msg_out)

        return system_payload, out_messages, cached_blocks

    def _anthropic_payload_has_message_cache(self, payload_obj: Dict[str, Any]) -> bool:
        try:
            for msg in payload_obj.get("messages") or []:
                for block in msg.get("content") or []:
                    if isinstance(block, dict) and isinstance(block.get("cache_control"), dict):
                        return True
        except Exception:
            return False
        return False

    def _anthropic_strip_message_cache(self, payload_obj: Dict[str, Any]) -> Dict[str, Any]:
        payload2 = dict(payload_obj)
        out_messages = []
        for msg in payload2.get("messages") or []:
            msg2 = dict(msg)
            blocks = []
            for block in msg2.get("content") or []:
                if isinstance(block, dict) and "cache_control" in block:
                    b = dict(block)
                    b.pop("cache_control", None)
                    blocks.append(b)
                else:
                    blocks.append(block)
            msg2["content"] = blocks
            out_messages.append(msg2)
        payload2["messages"] = out_messages
        return payload2

    def _parse_retry_after_seconds(self, retry_after_value: Any) -> float:
        try:
            if retry_after_value is None:
                return 0.0
            text = str(retry_after_value).strip()
            if not text:
                return 0.0
            return max(0.0, float(text))
        except Exception:
            return 0.0

    def _should_retry_http(self, code: Optional[int]) -> bool:
        return code in (408, 409, 425, 429, 500, 502, 503, 504, 529)

    def _compute_backoff_seconds(self, attempt_index: int, retry_after_value: Any = None) -> float:
        try:
            settings = get_settings()
            factor = float(getattr(settings, "ai_retry_backoff_factor", 1.5) or 1.5)
        except Exception:
            factor = 1.5
        retry_after_s = self._parse_retry_after_seconds(retry_after_value)
        if retry_after_s > 0:
            return min(max(retry_after_s, 0.2), 20.0)
        base = 0.6
        wait_s = base * (factor ** max(0, int(attempt_index)))
        return min(max(wait_s, 0.2), 20.0)

    def _open_url_with_retry(self, request_factory, timeout: int = 60, provider_label: str = "provider") -> Any:
        max_attempts = 4
        last_exc = None
        for attempt in range(max_attempts):
            try:
                return urllib.request.urlopen(request_factory(), timeout=timeout)
            except urllib.error.HTTPError as e:
                last_exc = e
                code = getattr(e, "code", None)
                if attempt >= max_attempts - 1 or not self._should_retry_http(code):
                    raise
                retry_after = None
                try:
                    retry_after = e.headers.get("Retry-After") if getattr(e, "headers", None) else None
                except Exception:
                    retry_after = None
                wait_s = self._compute_backoff_seconds(attempt, retry_after)
                logging.warning(f"{provider_label} retryable HTTP error {code}; retrying in {wait_s:.2f}s (attempt {attempt + 2}/{max_attempts})")
                time.sleep(wait_s)
            except urllib.error.URLError as e:
                last_exc = e
                if attempt >= max_attempts - 1:
                    raise
                wait_s = self._compute_backoff_seconds(attempt)
                logging.warning(f"{provider_label} transient network error; retrying in {wait_s:.2f}s (attempt {attempt + 2}/{max_attempts})")
                time.sleep(wait_s)
        if last_exc is not None:
            raise last_exc
        raise RuntimeError(f"{provider_label} request failed without a captured exception")

    def _is_openai_reasoning_model(self, model_name: str) -> bool:
        name = str(model_name or "").strip().lower()
        if not name:
            return False
        prefixes = ("o1", "o3", "o4", "gpt-5")
        return name.startswith(prefixes)

    def _normalize_openai_messages(self, messages_payload: List[Dict[str, Any]], model_name: str) -> List[Dict[str, Any]]:
        if not self._is_openai_reasoning_model(model_name):
            return messages_payload
        if not self._cfg_bool("openai", "use_developer_for_reasoning_models", True):
            return messages_payload
        normalized = []
        for msg in messages_payload:
            item = dict(msg)
            if str(item.get("role") or "").strip() == "system":
                item["role"] = "developer"
            normalized.append(item)
        return normalized

    def _apply_openai_output_limit(self, payload: Dict[str, Any], model_name: str, max_tokens: int):
        if self._is_openai_reasoning_model(model_name):
            payload["max_completion_tokens"] = int(max_tokens)
        else:
            payload["max_tokens"] = int(max_tokens)

    def _is_xai_reasoning_model(self, model_name: str) -> bool:
        name = str(model_name or "").strip().lower()
        return ("grok-4" in name) or ("reasoning" in name)

    def _get_or_create_xai_conv_id(self) -> str:
        conv_id = str(getattr(self, "_xai_conv_id", "") or "").strip()
        if conv_id:
            return conv_id
        conv_id = str(uuid.uuid4())
        self._xai_conv_id = conv_id
        return conv_id

    def _xai_messages(self, full_messages, raw_model: str, options=None) -> str:
        api_key = get_effective_provider_api_key("xai")

        xai_cfg = self._provider_cfg("xai")
        model = (raw_model or "").strip() or str(xai_cfg.get("default_model") or "").strip() or "grok-4-latest"

        max_tokens = int(get_settings().ai_max_tokens or 4096)
        temperature = 0.1
        if options:
            try:
                if "num_predict" in options:
                    max_tokens = int(options["num_predict"])
                elif "max_tokens" in options:
                    max_tokens = int(options["max_tokens"])
            except Exception:
                pass
            try:
                if "temperature" in options:
                    temperature = float(options["temperature"])
            except Exception:
                pass

        messages_payload = []
        for m in full_messages:
            role = (m.get("role") or "").strip()
            content = m.get("content", "")
            if content is None:
                content = ""
            if not isinstance(content, str):
                content = str(content)
            imgs = m.get("images")
            if role == "user" and isinstance(imgs, list) and imgs:
                parts = []
                if content.strip():
                    parts.append({"type": "text", "text": content})
                for b64 in imgs:
                    if isinstance(b64, str) and b64.strip():
                        parts.append({"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b64.strip()}"}})
                messages_payload.append({"role": role, "content": parts})
            else:
                messages_payload.append({"role": role, "content": content})

        payload = {
            "model": model,
            "messages": messages_payload,
            "temperature": temperature,
            "max_tokens": max_tokens,
            "stream": False
        }
        try:
            stop_seqs = None
            if options:
                stop_seqs = options.get("stop") or options.get("stop_sequences")
            if isinstance(stop_seqs, (list, tuple)):
                stop_seqs = [str(s) for s in stop_seqs if s is not None and str(s)]
            elif isinstance(stop_seqs, str) and stop_seqs.strip():
                stop_seqs = [stop_seqs.strip()]
            else:
                stop_seqs = None
            if stop_seqs and not self._is_xai_reasoning_model(model):
                payload["stop"] = stop_seqs
            elif stop_seqs:
                logging.debug("xAI reasoning model detected; ignoring stop sequences for compatibility")
        except Exception:
            pass

        settings = get_settings()
        proxy_enabled = bool(getattr(settings, "remote_proxy_enabled", True)) and not api_key
        if proxy_enabled:
            try:
                from core.remote_model_client import get_remote_client

                client = get_remote_client()
                proxied = client.proxy_chat("xai", payload)
                if not isinstance(proxied, dict) or not proxied.get("success"):
                    err = (proxied or {}).get("error") if isinstance(proxied, dict) else "proxy error"
                    if not api_key:
                        raise ValueError(f"xAI proxy error: {err}")
                else:
                    content = proxied.get("content")
                    if isinstance(content, str):
                        return content
                    raw_content = proxied.get("raw")
                    if isinstance(raw_content, str):
                        return raw_content
            except Exception:
                if not api_key:
                    raise

        if not api_key:
            raise ValueError("xAI API key not set. Use + Add Models... â†’ xAI to save it.")

        url = "https://api.x.ai/v1/chat/completions"
        def _build_request():
            data = json.dumps(payload).encode("utf-8")
            req = urllib.request.Request(url, data=data, method="POST")
            req.add_header("Content-Type", "application/json")
            req.add_header("Authorization", f"Bearer {api_key}")
            if self._cfg_bool("xai", "enable_conversation_cache_header", True):
                req.add_header("x-grok-conv-id", self._get_or_create_xai_conv_id())
            return req

        try:
            with self._open_url_with_retry(_build_request, timeout=60, provider_label="xAI") as resp:
                raw = resp.read().decode("utf-8", errors="replace")
        except urllib.error.HTTPError as e:
            raw_err = e.read().decode("utf-8", errors="replace") if hasattr(e, "read") else str(e)
            code = getattr(e, "code", None)
            raise ValueError(f"xAI API error ({code}): {raw_err}") from e

        try:
            parsed = json.loads(raw)
        except Exception:
            return raw

        try:
            choices = parsed.get("choices") or []
            if choices and isinstance(choices[0], dict):
                msg = choices[0].get("message") or {}
                content = msg.get("content")
                if isinstance(content, str):
                    return content
        except Exception:
            pass
        return ""

    def _xai_stream(self, full_messages, raw_model: str, options=None):
        api_key = get_effective_provider_api_key("xai")

        xai_cfg = self._provider_cfg("xai")
        model = (raw_model or "").strip() or str(xai_cfg.get("default_model") or "").strip() or "grok-4-latest"

        max_tokens = int(get_settings().ai_max_tokens or 4096)
        temperature = 0.1
        if options:
            try:
                if "num_predict" in options:
                    max_tokens = int(options["num_predict"])
                elif "max_tokens" in options:
                    max_tokens = int(options["max_tokens"])
            except Exception:
                pass
            try:
                if "temperature" in options:
                    temperature = float(options["temperature"])
            except Exception:
                pass

        messages_payload = []
        for m in full_messages:
            role = (m.get("role") or "").strip()
            content = m.get("content", "")
            if content is None:
                content = ""
            if not isinstance(content, str):
                content = str(content)
            imgs = m.get("images")
            if role == "user" and isinstance(imgs, list) and imgs:
                parts = []
                if content.strip():
                    parts.append({"type": "text", "text": content})
                for b64 in imgs:
                    if isinstance(b64, str) and b64.strip():
                        parts.append({"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b64.strip()}"}})
                messages_payload.append({"role": role, "content": parts})
            else:
                messages_payload.append({"role": role, "content": content})

        payload = {
            "model": model,
            "messages": messages_payload,
            "temperature": temperature,
            "max_tokens": max_tokens,
            "stream": True
        }
        try:
            stop_seqs = None
            if options:
                stop_seqs = options.get("stop") or options.get("stop_sequences")
            if isinstance(stop_seqs, (list, tuple)):
                stop_seqs = [str(s) for s in stop_seqs if s is not None and str(s)]
            elif isinstance(stop_seqs, str) and stop_seqs.strip():
                stop_seqs = [stop_seqs.strip()]
            else:
                stop_seqs = None
            if stop_seqs and not self._is_xai_reasoning_model(model):
                payload["stop"] = stop_seqs
            elif stop_seqs:
                logging.debug("xAI reasoning model detected; ignoring stop sequences for compatibility")
        except Exception:
            pass

        settings = get_settings()
        proxy_enabled = bool(getattr(settings, "remote_proxy_enabled", True)) and not api_key
        if proxy_enabled:
            def _proxy_gen():
                try:
                    yield from self._proxy_sse_stream("xai", payload)
                except Exception as e:
                    if not api_key:
                        raise
                    raise ValueError(str(e)) from e
            return _proxy_gen()

        if not api_key:
            raise ValueError("xAI API key not set. Use + Add Models... â†’ xAI to save it.")

        url = "https://api.x.ai/v1/chat/completions"
        def _build_request():
            data = json.dumps(payload).encode("utf-8")
            req = urllib.request.Request(url, data=data, method="POST")
            req.add_header("Content-Type", "application/json")
            req.add_header("Accept", "text/event-stream")
            req.add_header("Authorization", f"Bearer {api_key}")
            if self._cfg_bool("xai", "enable_conversation_cache_header", True):
                req.add_header("x-grok-conv-id", self._get_or_create_xai_conv_id())
            return req

        def _gen():
            stop_reason = None
            try:
                with self._open_url_with_retry(_build_request, timeout=60, provider_label="xAI") as resp:
                    data_lines = []
                    while True:
                        if self.stop_event.is_set():
                            break
                        line = resp.readline()
                        if not line:
                            break
                        s = line.decode("utf-8", errors="replace").strip("\r\n")
                        if not s:
                            if not data_lines:
                                continue
                            joined = "\n".join(data_lines)
                            data_lines = []
                            if joined.strip() == "[DONE]":
                                break
                            try:
                                obj = json.loads(joined)
                            except Exception:
                                continue
                            try:
                                choices = obj.get("choices") or []
                                for ch in choices:
                                    if not isinstance(ch, dict):
                                        continue
                                    if ch.get("finish_reason") is not None:
                                        stop_reason = ch.get("finish_reason")
                                    delta = ch.get("delta") or {}
                                    text = delta.get("content")
                                    if isinstance(text, str) and text:
                                        yield {"message": {"content": text}}
                            except Exception:
                                continue
                            continue

                        if s.startswith("data:"):
                            data_lines.append(s[len("data:"):].lstrip())
                    done_reason = "stop"
                    if stop_reason:
                        done_reason = str(stop_reason)
                    yield {"done": True, "done_reason": done_reason}
            except urllib.error.HTTPError as e:
                raw_err = e.read().decode("utf-8", errors="replace") if hasattr(e, "read") else str(e)
                code = getattr(e, "code", None)
                raise ValueError(f"xAI API error ({code}): {raw_err}") from e
        return _gen()

    def list_xai_models(self) -> List[str]:
        api_key = get_provider_api_key("xai")
        if not api_key:
            proxy_enabled = bool(getattr(get_settings(), "remote_proxy_enabled", True))
            if proxy_enabled:
                return ["grok-4.3", "grok-4-latest", "grok-2-latest"]
            raise ValueError("xAI API key not set.")
        url_models = "https://api.x.ai/v1/models"
        req_m = urllib.request.Request(url_models, method="GET")
        req_m.add_header("Authorization", f"Bearer {api_key}")
        try:
            with urllib.request.urlopen(req_m, timeout=20) as r:
                raw_m = r.read().decode("utf-8", errors="replace")
        except urllib.error.HTTPError as e:
            raw_err = e.read().decode("utf-8", errors="replace") if hasattr(e, "read") else str(e)
            code = getattr(e, "code", None)
            raise ValueError(f"xAI API error ({code}): {raw_err}") from e
        parsed_m = json.loads(raw_m)
        ids = self._extract_model_ids(parsed_m)
        return ids

    def _openai_messages(self, full_messages, raw_model: str, options=None) -> str:
        api_key = get_effective_provider_api_key("openai")
        openai_cfg = self._provider_cfg("openai")
        model = (raw_model or "").strip() or str(openai_cfg.get("default_model") or "").strip() or "gpt-4o-mini"

        max_tokens = int(get_settings().ai_max_tokens or 4096)
        temperature = 0.1
        if options:
            try:
                if "num_predict" in options:
                    max_tokens = int(options["num_predict"])
                elif "max_tokens" in options:
                    max_tokens = int(options["max_tokens"])
            except Exception:
                pass
            try:
                if "temperature" in options:
                    temperature = float(options["temperature"])
            except Exception:
                pass

        messages_payload = []
        for m in full_messages:
            role = (m.get("role") or "").strip()
            content = m.get("content", "")
            if content is None:
                content = ""
            if not isinstance(content, str):
                content = str(content)
            imgs = m.get("images")
            if role == "user" and isinstance(imgs, list) and imgs:
                parts = []
                if content.strip():
                    parts.append({"type": "text", "text": content})
                for b64 in imgs:
                    if isinstance(b64, str) and b64.strip():
                        parts.append({"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b64.strip()}"}})
                messages_payload.append({"role": role, "content": parts})
            else:
                messages_payload.append({"role": role, "content": content})

        messages_payload = self._normalize_openai_messages(messages_payload, model)

        payload = {
            "model": model,
            "messages": messages_payload,
            "temperature": temperature,
            "stream": False
        }
        self._apply_openai_output_limit(payload, model, max_tokens)
        if str(openai_cfg.get("api_mode") or "chat_completions").strip().lower() == "responses":
            logging.info("OpenAI provider configured with api_mode=responses; chat/completions compatibility adapter is active")
        try:
            stop_seqs = None
            if options:
                stop_seqs = options.get("stop") or options.get("stop_sequences")
            if isinstance(stop_seqs, (list, tuple)):
                stop_seqs = [str(s) for s in stop_seqs if s is not None and str(s)]
            elif isinstance(stop_seqs, str) and stop_seqs.strip():
                stop_seqs = [stop_seqs.strip()]
            else:
                stop_seqs = None
            if stop_seqs:
                payload["stop"] = stop_seqs
        except Exception:
            pass

        settings = get_settings()
        proxy_enabled = bool(getattr(settings, "remote_proxy_enabled", True)) and not api_key
        if proxy_enabled:
            try:
                from core.remote_model_client import get_remote_client

                client = get_remote_client()
                proxied = client.proxy_chat("openai", payload)
                if not isinstance(proxied, dict) or not proxied.get("success"):
                    err = (proxied or {}).get("error") if isinstance(proxied, dict) else "proxy error"
                    if not api_key:
                        raise ValueError(f"OpenAI proxy error: {err}")
                else:
                    content = proxied.get("content")
                    if isinstance(content, str):
                        return content
                    raw_content = proxied.get("raw")
                    if isinstance(raw_content, str):
                        return raw_content
            except Exception:
                if not api_key:
                    raise

        if not api_key:
            raise ValueError("OpenAI API key not set. Use + Add Models... â†’ OpenAI to save it.")

        url = "https://api.openai.com/v1/chat/completions"
        def _build_request():
            data = json.dumps(payload).encode("utf-8")
            req = urllib.request.Request(url, data=data, method="POST")
            req.add_header("Content-Type", "application/json")
            req.add_header("Authorization", f"Bearer {api_key}")
            return req

        try:
            with self._open_url_with_retry(_build_request, timeout=60, provider_label="OpenAI") as resp:
                raw = resp.read().decode("utf-8", errors="replace")
        except urllib.error.HTTPError as e:
            raw_err = e.read().decode("utf-8", errors="replace") if hasattr(e, "read") else str(e)
            code = getattr(e, "code", None)
            raise ValueError(f"OpenAI API error ({code}): {raw_err}") from e

        try:
            parsed = json.loads(raw)
        except Exception:
            return raw

        try:
            choices = parsed.get("choices") or []
            if choices and isinstance(choices[0], dict):
                msg = choices[0].get("message") or {}
                content = msg.get("content")
                if isinstance(content, str):
                    return content
        except Exception:
            pass
        return ""

    def _openai_stream(self, full_messages, raw_model: str, options=None):
        api_key = get_effective_provider_api_key("openai")
        openai_cfg = self._provider_cfg("openai")
        model = (raw_model or "").strip() or str(openai_cfg.get("default_model") or "").strip() or "gpt-4o-mini"

        max_tokens = int(get_settings().ai_max_tokens or 4096)
        temperature = 0.1
        if options:
            try:
                if "num_predict" in options:
                    max_tokens = int(options["num_predict"])
                elif "max_tokens" in options:
                    max_tokens = int(options["max_tokens"])
            except Exception:
                pass
            try:
                if "temperature" in options:
                    temperature = float(options["temperature"])
            except Exception:
                pass

        messages_payload = []
        for m in full_messages:
            role = (m.get("role") or "").strip()
            content = m.get("content", "")
            if content is None:
                content = ""
            if not isinstance(content, str):
                content = str(content)
            imgs = m.get("images")
            if role == "user" and isinstance(imgs, list) and imgs:
                parts = []
                if content.strip():
                    parts.append({"type": "text", "text": content})
                for b64 in imgs:
                    if isinstance(b64, str) and b64.strip():
                        parts.append({"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b64.strip()}"}})
                messages_payload.append({"role": role, "content": parts})
            else:
                messages_payload.append({"role": role, "content": content})

        messages_payload = self._normalize_openai_messages(messages_payload, model)

        payload = {
            "model": model,
            "messages": messages_payload,
            "temperature": temperature,
            "stream": True
        }
        self._apply_openai_output_limit(payload, model, max_tokens)
        if str(openai_cfg.get("api_mode") or "chat_completions").strip().lower() == "responses":
            logging.info("OpenAI provider configured with api_mode=responses; chat/completions compatibility adapter is active")
        try:
            stop_seqs = None
            if options:
                stop_seqs = options.get("stop") or options.get("stop_sequences")
            if isinstance(stop_seqs, (list, tuple)):
                stop_seqs = [str(s) for s in stop_seqs if s is not None and str(s)]
            elif isinstance(stop_seqs, str) and stop_seqs.strip():
                stop_seqs = [stop_seqs.strip()]
            else:
                stop_seqs = None
            if stop_seqs:
                payload["stop"] = stop_seqs
        except Exception:
            pass

        settings = get_settings()
        proxy_enabled = bool(getattr(settings, "remote_proxy_enabled", True)) and not api_key
        if proxy_enabled:
            def _proxy_gen():
                try:
                    yield from self._proxy_sse_stream("openai", payload)
                except Exception as e:
                    if not api_key:
                        raise
                    raise ValueError(str(e)) from e
            return _proxy_gen()

        if not api_key:
            raise ValueError("OpenAI API key not set. Use + Add Models... â†’ OpenAI to save it.")

        url = "https://api.openai.com/v1/chat/completions"
        def _build_request():
            data = json.dumps(payload).encode("utf-8")
            req = urllib.request.Request(url, data=data, method="POST")
            req.add_header("Content-Type", "application/json")
            req.add_header("Accept", "text/event-stream")
            req.add_header("Authorization", f"Bearer {api_key}")
            return req

        def _gen():
            stop_reason = None
            try:
                with self._open_url_with_retry(_build_request, timeout=60, provider_label="OpenAI") as resp:
                    data_lines = []
                    while True:
                        if self.stop_event.is_set():
                            break
                        line = resp.readline()
                        if not line:
                            break
                        s = line.decode("utf-8", errors="replace").strip("\r\n")
                        if not s:
                            if not data_lines:
                                continue
                            joined = "\n".join(data_lines)
                            data_lines = []
                            if joined.strip() == "[DONE]":
                                break
                            try:
                                obj = json.loads(joined)
                            except Exception:
                                continue
                            try:
                                choices = obj.get("choices") or []
                                for ch in choices:
                                    if not isinstance(ch, dict):
                                        continue
                                    if ch.get("finish_reason") is not None:
                                        stop_reason = ch.get("finish_reason")
                                    delta = ch.get("delta") or {}
                                    text = delta.get("content")
                                    if isinstance(text, str) and text:
                                        yield {"message": {"content": text}}
                            except Exception:
                                continue
                            continue

                        if s.startswith("data:"):
                            data_lines.append(s[len("data:"):].lstrip())
                    done_reason = "stop"
                    if stop_reason:
                        done_reason = str(stop_reason)
                    yield {"done": True, "done_reason": done_reason}
            except urllib.error.HTTPError as e:
                raw_err = e.read().decode("utf-8", errors="replace") if hasattr(e, "read") else str(e)
                code = getattr(e, "code", None)
                raise ValueError(f"OpenAI API error ({code}): {raw_err}") from e
        return _gen()

    def list_openai_models(self) -> List[str]:
        api_key = get_provider_api_key("openai")
        if not api_key:
            proxy_enabled = bool(getattr(get_settings(), "remote_proxy_enabled", True))
            if proxy_enabled:
                return ["gpt-5.5", "gpt-5.5-instant", "gpt-5.2", "gpt-5.1", "gpt-4o-mini", "gpt-4o"]
            raise ValueError("OpenAI API key not set.")
        url_models = "https://api.openai.com/v1/models"
        req_m = urllib.request.Request(url_models, method="GET")
        req_m.add_header("Authorization", f"Bearer {api_key}")
        try:
            with urllib.request.urlopen(req_m, timeout=20) as r:
                raw_m = r.read().decode("utf-8", errors="replace")
        except urllib.error.HTTPError as e:
            raw_err = e.read().decode("utf-8", errors="replace") if hasattr(e, "read") else str(e)
            code = getattr(e, "code", None)
            raise ValueError(f"OpenAI API error ({code}): {raw_err}") from e
        parsed_m = json.loads(raw_m)
        ids = self._extract_model_ids(parsed_m)
        return ids

    def _deepseek_messages(self, full_messages, raw_model: str, options=None) -> str:
        api_key = get_effective_provider_api_key("deepseek")

        model = self._resolve_deepseek_model(raw_model)
        model_lower = str(model or "").strip().lower()
        if model_lower in ("deepseek-chat", "deepseek-reasoner"):
            logging.warning("[DEPRECATED] DeepSeek model '%s' will be retired on 2026/07/24. Use 'deepseek-v4-pro' or 'deepseek-v4-flash' instead.", model)

        max_tokens = int(get_settings().ai_max_tokens or 4096)
        temperature = 0.1
        if options:
            try:
                if "num_predict" in options:
                    max_tokens = int(options["num_predict"])
                elif "max_tokens" in options:
                    max_tokens = int(options["max_tokens"])
            except Exception:
                pass
            try:
                if "temperature" in options:
                    temperature = float(options["temperature"])
            except Exception:
                pass

        messages_payload = []
        for m in full_messages:
            role = (m.get("role") or "").strip()
            content = m.get("content", "")
            if content is None:
                content = ""
            if not isinstance(content, str):
                content = str(content)
            msg_dict = {"role": role, "content": content}
            reasoning = m.get("reasoning_content")
            if isinstance(reasoning, str) and reasoning:
                msg_dict["reasoning_content"] = reasoning
            messages_payload.append(msg_dict)

        _thinking_opt = {"type": "enabled"}
        if options and isinstance(options, dict):
            _user_thinking = options.get("thinking")
            if isinstance(_user_thinking, dict) and "type" in _user_thinking:
                _thinking_opt = _user_thinking
        payload = {
            "model": model,
            "messages": messages_payload,
            "temperature": temperature,
            "max_tokens": max_tokens,
            "stream": False,
            "thinking": _thinking_opt
        }
        try:
            stop_seqs = None
            if options:
                stop_seqs = options.get("stop") or options.get("stop_sequences")
            if isinstance(stop_seqs, (list, tuple)):
                stop_seqs = [str(s) for s in stop_seqs if s is not None and str(s)]
            elif isinstance(stop_seqs, str) and stop_seqs.strip():
                stop_seqs = [stop_seqs.strip()]
            else:
                stop_seqs = None
            if stop_seqs:
                payload["stop"] = stop_seqs
        except Exception:
            pass

        settings = get_settings()
        proxy_enabled = bool(getattr(settings, "remote_proxy_enabled", True)) and not api_key
        if proxy_enabled:
            try:
                from core.remote_model_client import get_remote_client

                client = get_remote_client()
                proxied = client.proxy_chat("deepseek", payload)
                if not isinstance(proxied, dict) or not proxied.get("success"):
                    err = (proxied or {}).get("error") if isinstance(proxied, dict) else "proxy error"
                    if not api_key:
                        raise ValueError(f"DeepSeek proxy error: {err}")
                else:
                    content = proxied.get("content")
                    if isinstance(content, str):
                        return content
                    raw_content = proxied.get("raw")
                    if isinstance(raw_content, str):
                        return raw_content
            except Exception:
                if not api_key:
                    raise

        if not api_key:
            raise ValueError("DeepSeek API key not set. Use + Add Models... â†’ DeepSeek to save it.")

        url = "https://api.deepseek.com/chat/completions"
        data = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(url, data=data, method="POST")
        req.add_header("Content-Type", "application/json")
        req.add_header("Authorization", f"Bearer {api_key}")

        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
        except urllib.error.HTTPError as e:
            raw_err = e.read().decode("utf-8", errors="replace") if hasattr(e, "read") else str(e)
            code = getattr(e, "code", None)
            raise ValueError(f"DeepSeek API error ({code}): {raw_err}") from e

        try:
            parsed = json.loads(raw)
        except Exception:
            return raw

        try:
            usage = parsed.get("usage") or {}
            self._last_api_usage = {
                "provider": "deepseek",
                "prompt_tokens": usage.get("prompt_tokens"),
                "completion_tokens": usage.get("completion_tokens"),
                "total_tokens": usage.get("total_tokens"),
            }
            hit = usage.get("prompt_cache_hit_tokens")
            miss = usage.get("prompt_cache_miss_tokens")
            if hit is not None or miss is not None:
                total = (hit or 0) + (miss or 0)
                ratio = ((hit or 0) / total * 100) if total else 0
                logging.info(f"[DeepSeek Cache] hit={hit} miss={miss} ratio={ratio:.1f}%")
                self._last_api_usage["prompt_cache_hit_tokens"] = hit
                self._last_api_usage["prompt_cache_miss_tokens"] = miss
                self._last_api_usage["prompt_cache_total_tokens"] = total
                self._last_api_usage["cache_hit_ratio"] = round(ratio, 1)
        except Exception:
            pass

        try:
            choices = parsed.get("choices") or []
            if choices and isinstance(choices[0], dict):
                msg = choices[0].get("message") or {}
                content = msg.get("content")
                reasoning = msg.get("reasoning_content")
                if isinstance(reasoning, str) and reasoning:
                    self._last_api_usage["reasoning_content"] = reasoning
                if isinstance(content, str):
                    return content
        except Exception:
            pass
        return ""

    def _resolve_deepseek_model(self, raw_model: str) -> str:
        m = (raw_model or "").strip()
        if not m:
            return "deepseek-chat"
        lowered = m.lower()
        if lowered in ("deepseek-v4-pro", "deepseek-v4-flash"):
            return lowered
        return m

    def _deepseek_stream(self, full_messages, raw_model: str, options=None):
        api_key = get_effective_provider_api_key("deepseek")

        model = self._resolve_deepseek_model(raw_model)
        model_lower = str(model or "").strip().lower()
        if model_lower in ("deepseek-chat", "deepseek-reasoner"):
            logging.warning("[DEPRECATED] DeepSeek model '%s' will be retired on 2026/07/24. Use 'deepseek-v4-pro' or 'deepseek-v4-flash' instead.", model)

        max_tokens = int(get_settings().ai_max_tokens or 4096)
        temperature = 0.1
        if options:
            try:
                if "num_predict" in options:
                    max_tokens = int(options["num_predict"])
                elif "max_tokens" in options:
                    max_tokens = int(options["max_tokens"])
            except Exception:
                pass
            try:
                if "temperature" in options:
                    temperature = float(options["temperature"])
            except Exception:
                pass

        messages_payload = []
        for m in full_messages:
            role = (m.get("role") or "").strip()
            content = m.get("content", "")
            if content is None:
                content = ""
            if not isinstance(content, str):
                content = str(content)
            msg_dict = {"role": role, "content": content}
            reasoning = m.get("reasoning_content")
            if isinstance(reasoning, str) and reasoning:
                msg_dict["reasoning_content"] = reasoning
            messages_payload.append(msg_dict)

        _thinking_opt = {"type": "enabled"}
        if options and isinstance(options, dict):
            _user_thinking = options.get("thinking")
            if isinstance(_user_thinking, dict) and "type" in _user_thinking:
                _thinking_opt = _user_thinking
        payload = {
            "model": model,
            "messages": messages_payload,
            "temperature": temperature,
            "max_tokens": max_tokens,
            "stream": True,
            "thinking": _thinking_opt
        }
        try:
            stop_seqs = None
            if options:
                stop_seqs = options.get("stop") or options.get("stop_sequences")
            if isinstance(stop_seqs, (list, tuple)):
                stop_seqs = [str(s) for s in stop_seqs if s is not None and str(s)]
            elif isinstance(stop_seqs, str) and stop_seqs.strip():
                stop_seqs = [stop_seqs.strip()]
            else:
                stop_seqs = None
            if stop_seqs:
                payload["stop"] = stop_seqs
        except Exception:
            pass

        settings = get_settings()
        proxy_enabled = bool(getattr(settings, "remote_proxy_enabled", True)) and not api_key
        if proxy_enabled:
            def _proxy_gen():
                try:
                    yield from self._proxy_sse_stream("deepseek", payload)
                except Exception as e:
                    if not api_key:
                        raise
                    raise ValueError(str(e)) from e
            return _proxy_gen()

        if not api_key:
            raise ValueError("DeepSeek API key not set. Use + Add Models... â†’ DeepSeek to save it.")

        url = "https://api.deepseek.com/chat/completions"
        data = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(url, data=data, method="POST")
        req.add_header("Content-Type", "application/json")
        req.add_header("Accept", "text/event-stream")
        req.add_header("Authorization", f"Bearer {api_key}")

        def _gen():
            stop_reason = None
            reasoning_buffer: list[str] = []
            try:
                with urllib.request.urlopen(req, timeout=60) as resp:
                    data_lines = []
                    while True:
                        if self.stop_event.is_set():
                            break
                        line = resp.readline()
                        if not line:
                            break
                        s = line.decode("utf-8", errors="replace").strip("\r\n")
                        if not s:
                            if not data_lines:
                                continue
                            joined = "\n".join(data_lines)
                            data_lines = []
                            if joined.strip() == "[DONE]":
                                break
                            try:
                                obj = json.loads(joined)
                            except Exception:
                                continue
                            try:
                                usage = obj.get("usage") or {}
                                self._last_api_usage = {
                                    "provider": "deepseek",
                                    "prompt_tokens": usage.get("prompt_tokens"),
                                    "completion_tokens": usage.get("completion_tokens"),
                                    "total_tokens": usage.get("total_tokens"),
                                }
                                hit = usage.get("prompt_cache_hit_tokens")
                                miss = usage.get("prompt_cache_miss_tokens")
                                if hit is not None or miss is not None:
                                    total = (hit or 0) + (miss or 0)
                                    ratio = ((hit or 0) / total * 100) if total else 0
                                    logging.info(f"[DeepSeek Cache] hit={hit} miss={miss} ratio={ratio:.1f}%")
                                    self._last_api_usage["prompt_cache_hit_tokens"] = hit
                                    self._last_api_usage["prompt_cache_miss_tokens"] = miss
                                    self._last_api_usage["prompt_cache_total_tokens"] = total
                                    self._last_api_usage["cache_hit_ratio"] = round(ratio, 1)
                            except Exception:
                                pass
                            try:
                                choices = obj.get("choices") or []
                                for ch in choices:
                                    if not isinstance(ch, dict):
                                        continue
                                    if ch.get("finish_reason") is not None:
                                        stop_reason = ch.get("finish_reason")
                                    delta = ch.get("delta") or {}
                                    reasoning = delta.get("reasoning_content")
                                    if isinstance(reasoning, str) and reasoning:
                                        reasoning_buffer.append(reasoning)
                                        yield {"thinking": reasoning}
                                    text = delta.get("content")
                                    if isinstance(text, str) and text:
                                        yield {"message": {"content": text}}
                            except Exception:
                                continue
                            continue

                        if s.startswith("data:"):
                            data_lines.append(s[len("data:"):].lstrip())
                    done_reason = "stop"
                    if stop_reason:
                        done_reason = str(stop_reason)
                    if reasoning_buffer:
                        self._last_api_usage["reasoning_content"] = "".join(reasoning_buffer)
                    yield {"done": True, "done_reason": done_reason}
            except urllib.error.HTTPError as e:
                raw_err = e.read().decode("utf-8", errors="replace") if hasattr(e, "read") else str(e)
                code = getattr(e, "code", None)
                raise ValueError(f"DeepSeek API error ({code}): {raw_err}") from e
        return _gen()

    def _resolve_kimi_model(self, raw_model: str) -> str:
        """Kimi model adını API'nin beklediği formata çevirir"""
        m = (raw_model or "").strip()
        if not m:
            return "kimi-k2-5"
        
        # Model adı eşleştirmeleri
        mapping = {
            "kimi-k2.6": "kimi-k2-6",
            "kimi-k2.5": "kimi-k2-5",
            "kimi-k2.5-latest": "kimi-k2-5",
            "kimi-k2-turbo": "kimi-k2-turbo",
            "kimi-k2-turbo-preview": "kimi-k2-turbo-preview",
            "kimi-k2-thinking": "kimi-k2-thinking",
            "kimi-k2-thinking-turbo": "kimi-k2-thinking-turbo",
            "kimi-k2-0711-preview": "kimi-k2-0711-preview",
            "kimi-k2-0905-preview": "kimi-k2-0905-preview",
            "moonshot-v1-8k": "moonshot-v1-8k",
            "moonshot-v1-32k": "moonshot-v1-32k",
            "moonshot-v1-128k": "moonshot-v1-128k",
            "moonshot-v1-auto": "moonshot-v1-auto",
            "moonshot-v1-8k-vision-preview": "moonshot-v1-8k-vision-preview",
            "moonshot-v1-32k-vision-preview": "moonshot-v1-32k-vision-preview",
            "moonshot-v1-128k-vision-preview": "moonshot-v1-128k-vision-preview",
        }
        
        # Direkt eşleşme varsa kullan
        norm = m.lower().replace(".", "-")
        if norm in mapping:
            return mapping[norm]
        if m in mapping:
            return mapping[m]
        
        # Noktalı versiyonu tireliye çevir (kimi-k2.5 -> kimi-k2-5)
        if "." in m:
            return m.replace(".", "-")
        
        return m

    def _kimi_messages(self, full_messages, raw_model: str, options=None) -> str:
        api_key = get_effective_provider_api_key("kimi")

        model = (raw_model or "").strip() or self._cfg_str("kimi", "default_model", "") or "kimi-k2.5"
        if self._cfg_bool("kimi", "normalize_model_aliases", False):
            model = self._resolve_kimi_model(model)
        api_flavor = self._kimi_api_flavor(options)

        max_tokens = int(get_settings().ai_max_tokens or 4096)
        temperature = float(self._cfg_str("kimi", "default_temperature", "0.60") or "0.60")
        if options:
            try:
                if "num_predict" in options:
                    max_tokens = int(options["num_predict"])
                elif "max_tokens" in options:
                    max_tokens = int(options["max_tokens"])
            except Exception:
                pass
            try:
                if "temperature" in options:
                    temperature = float(options["temperature"])
            except Exception:
                pass
        messages_payload = []
        for m in full_messages:
            role = (m.get("role") or "").strip()
            content = m.get("content", "")
            if content is None:
                content = ""
            if not isinstance(content, str):
                content = str(content)
            imgs = m.get("images")
            if role == "user" and isinstance(imgs, list) and imgs:
                parts = []
                if content.strip():
                    parts.append({"type": "text", "text": content})
                for b64 in imgs:
                    if isinstance(b64, str) and b64.strip():
                        parts.append({"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b64.strip()}"}})
                msg_dict = {"role": role, "content": parts}
            else:
                msg_dict = {"role": role, "content": content}
            reasoning = m.get("reasoning_content")
            if isinstance(reasoning, str) and reasoning:
                msg_dict["reasoning_content"] = reasoning
            messages_payload.append(msg_dict)

        _thinking_opt = {"type": "enabled", "keep": "all"}
        if options and isinstance(options, dict):
            _user_thinking = options.get("thinking")
            if isinstance(_user_thinking, dict) and "type" in _user_thinking:
                _thinking_opt = _user_thinking
        payload: dict[str, Any] = {
            "model": model,
            "messages": messages_payload,
            "stream": False,
            "thinking": _thinking_opt
        }
        if temperature is not None:
            payload["temperature"] = temperature
        self._apply_kimi_output_limit(payload, max_tokens, api_flavor)
        try:
            stop_seqs = None
            if options:
                stop_seqs = options.get("stop") or options.get("stop_sequences")
            if isinstance(stop_seqs, (list, tuple)):
                stop_seqs = [str(s) for s in stop_seqs if s is not None and str(s)]
            elif isinstance(stop_seqs, str) and stop_seqs.strip():
                stop_seqs = [stop_seqs.strip()]
            else:
                stop_seqs = None
            if stop_seqs:
                payload["stop"] = stop_seqs
        except Exception:
            pass

        settings = get_settings()
        proxy_enabled = bool(getattr(settings, "remote_proxy_enabled", True)) and not api_key
        if proxy_enabled:
            try:
                from core.remote_model_client import get_remote_client

                client = get_remote_client()
                proxied = client.proxy_chat("kimi", payload)
                if not isinstance(proxied, dict) or not proxied.get("success"):
                    err = (proxied or {}).get("error") if isinstance(proxied, dict) else "proxy error"
                    if not api_key:
                        raise ValueError(f"Kimi proxy error: {err}")
                else:
                    content = proxied.get("content")
                    if isinstance(content, str):
                        return content
                    raw_content = proxied.get("raw")
                    if isinstance(raw_content, str):
                        return raw_content
            except Exception:
                if not api_key:
                    raise

        if not api_key:
            raise ValueError("Kimi API key not set. Use + Add Models... â†’ Kimi to save it.")

        url = f"{self._kimi_base_url()}/v1/chat/completions"

        def build_request():
            data = json.dumps(payload).encode("utf-8")
            req = urllib.request.Request(url, data=data, method="POST")
            req.add_header("Content-Type", "application/json")
            req.add_header("Accept", "application/json")
            req.add_header("Authorization", f"Bearer {api_key}")
            return req

        try:
            with self._open_url_with_retry(build_request, timeout=60, provider_label="Kimi") as resp:
                raw = resp.read().decode("utf-8", errors="replace")
                parsed = json.loads(raw)
                try:
                    usage = parsed.get("usage") or {}
                    self._last_api_usage = {
                        "provider": "kimi",
                        "prompt_tokens": usage.get("prompt_tokens"),
                        "completion_tokens": usage.get("completion_tokens"),
                        "total_tokens": usage.get("total_tokens"),
                    }
                except Exception:
                    pass
                choices = parsed.get("choices") or []
                if choices:
                    msg = choices[0].get("message") or {}
                    content = msg.get("content", "")
                    reasoning = msg.get("reasoning_content")
                    if isinstance(reasoning, str) and reasoning:
                        self._last_api_usage["reasoning_content"] = reasoning
                    return content
                return ""
        except urllib.error.HTTPError as e:
            raw_err = e.read().decode("utf-8", errors="replace") if hasattr(e, "read") else str(e)
            code = getattr(e, "code", None)
            # 404 hatası için model listesini çek ve öneriler göster
            if code == 404:
                try:
                    available = self.list_kimi_models()
                    if available:
                        suggested = ', '.join(available[:10])
                        raise ValueError(f"Kimi API error (404): Model '{model}' not found. Available models: {suggested}")
                except ValueError:
                    raise
                except Exception:
                    pass
                raise ValueError(f"Kimi API error (404): Model '{model}' not found. Check your model name in settings.") from e
            raise ValueError(f"Kimi API error ({code}): {raw_err}") from e

    def _kimi_stream(self, full_messages, raw_model: str, options=None):
        api_key = get_effective_provider_api_key("kimi")

        model = (raw_model or "").strip() or self._cfg_str("kimi", "default_model", "") or "kimi-k2.5"
        if self._cfg_bool("kimi", "normalize_model_aliases", False):
            model = self._resolve_kimi_model(model)
        api_flavor = self._kimi_api_flavor(options)

        max_tokens = int(get_settings().ai_max_tokens or 4096)
        temperature = float(self._cfg_str("kimi", "default_temperature", "0.60") or "0.60")
        if options:
            try:
                if "num_predict" in options:
                    max_tokens = int(options["num_predict"])
                elif "max_tokens" in options:
                    max_tokens = int(options["max_tokens"])
            except Exception:
                pass
            try:
                if "temperature" in options:
                    temperature = float(options["temperature"])
            except Exception:
                pass
        messages_payload = []
        for m in full_messages:
            role = (m.get("role") or "").strip()
            content = m.get("content", "")
            if content is None:
                content = ""
            if not isinstance(content, str):
                content = str(content)
            imgs = m.get("images")
            if role == "user" and isinstance(imgs, list) and imgs:
                parts = []
                if content.strip():
                    parts.append({"type": "text", "text": content})
                for b64 in imgs:
                    if isinstance(b64, str) and b64.strip():
                        parts.append({"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b64.strip()}"}})
                msg_dict = {"role": role, "content": parts}
            else:
                msg_dict = {"role": role, "content": content}
            reasoning = m.get("reasoning_content")
            if isinstance(reasoning, str) and reasoning:
                msg_dict["reasoning_content"] = reasoning
            messages_payload.append(msg_dict)

        _thinking_opt = {"type": "enabled", "keep": "all"}
        if options and isinstance(options, dict):
            _user_thinking = options.get("thinking")
            if isinstance(_user_thinking, dict) and "type" in _user_thinking:
                _thinking_opt = _user_thinking
        payload = {
            "model": model,
            "messages": messages_payload,
            "temperature": temperature,
            "stream": True,
            "thinking": _thinking_opt
        }
        self._apply_kimi_output_limit(payload, max_tokens, api_flavor)
        try:
            stop_seqs = None
            if options:
                stop_seqs = options.get("stop") or options.get("stop_sequences")
            if isinstance(stop_seqs, (list, tuple)):
                stop_seqs = [str(s) for s in stop_seqs if s is not None and str(s)]
            elif isinstance(stop_seqs, str) and stop_seqs.strip():
                stop_seqs = [stop_seqs.strip()]
            else:
                stop_seqs = None
            if stop_seqs:
                payload["stop"] = stop_seqs
        except Exception:
            pass

        settings = get_settings()
        proxy_enabled = bool(getattr(settings, "remote_proxy_enabled", True)) and not api_key
        if proxy_enabled:
            def _proxy_gen():
                try:
                    yield from self._proxy_sse_stream("kimi", payload)
                except Exception as e:
                    if not api_key:
                        raise
                    raise ValueError(str(e)) from e
            return _proxy_gen()

        if not api_key:
            raise ValueError("Kimi API key not set. Use + Add Models... â†’ Kimi to save it.")

        url = f"{self._kimi_base_url()}/v1/chat/completions"

        def build_request():
            data = json.dumps(payload).encode("utf-8")
            req = urllib.request.Request(url, data=data, method="POST")
            req.add_header("Content-Type", "application/json")
            req.add_header("Accept", "text/event-stream")
            req.add_header("Authorization", f"Bearer {api_key}")
            return req

        def _gen():
            stop_reason = None
            reasoning_buffer: list[str] = []
            try:
                with self._open_url_with_retry(build_request, timeout=60, provider_label="Kimi") as resp:
                    data_lines = []
                    while True:
                        if self.stop_event.is_set():
                            break
                        line = resp.readline()
                        if not line:
                            break
                        s = line.decode("utf-8", errors="replace").strip("\r\n")
                        if not s:
                            if not data_lines:
                                continue
                            joined = "\n".join(data_lines)
                            data_lines = []
                            if joined.strip() == "[DONE]":
                                break
                            try:
                                obj = json.loads(joined)
                                try:
                                    usage = obj.get("usage") or {}
                                    self._last_api_usage = {
                                        "provider": "kimi",
                                        "prompt_tokens": usage.get("prompt_tokens"),
                                        "completion_tokens": usage.get("completion_tokens"),
                                        "total_tokens": usage.get("total_tokens"),
                                    }
                                except Exception:
                                    pass
                                choices = obj.get("choices") or []
                                for ch in choices:
                                    if not isinstance(ch, dict):
                                        continue
                                    if ch.get("finish_reason") is not None:
                                        stop_reason = ch.get("finish_reason")
                                    delta = ch.get("delta") or {}
                                    reasoning = delta.get("reasoning_content")
                                    if isinstance(reasoning, str) and reasoning:
                                        reasoning_buffer.append(reasoning)
                                        yield {"thinking": reasoning}
                                    text = delta.get("content")
                                    if isinstance(text, str) and text:
                                        yield {"message": {"content": text}}
                            except Exception:
                                continue
                            continue

                        if s.startswith("data:"):
                            data_lines.append(s[len("data:"):].lstrip())
                    done_reason = "stop"
                    if stop_reason:
                        done_reason = str(stop_reason)
                    if reasoning_buffer:
                        self._last_api_usage["reasoning_content"] = "".join(reasoning_buffer)
                    yield {"done": True, "done_reason": done_reason}
            except urllib.error.HTTPError as e:
                raw_err = e.read().decode("utf-8", errors="replace") if hasattr(e, "read") else str(e)
                code = getattr(e, "code", None)
                # For 404 errors, fetch model list and show suggestions
                if code == 404:
                    try:
                        available = self.list_kimi_models()
                        if available:
                            suggested = ', '.join(available[:10])
                            raise ValueError(f"Kimi API error (404): Model '{model}' not found. Available models: {suggested}")
                    except ValueError:
                        raise
                    except Exception:
                        pass
                    raise ValueError(f"Kimi API error (404): Model '{model}' not found. Check your model name in settings.") from e
                raise ValueError(f"Kimi API error ({code}): {raw_err}") from e
        return _gen()

    def list_deepseek_models(self) -> List[str]:
        api_key = get_provider_api_key("deepseek")
        if not api_key:
            proxy_enabled = bool(getattr(get_settings(), "remote_proxy_enabled", True))
            if proxy_enabled:
                return ["deepseek-v4-pro", "deepseek-v4-flash"]
            raise ValueError("DeepSeek API key not set.")
        url_models = "https://api.deepseek.com/models"
        req_m = urllib.request.Request(url_models, method="GET")
        req_m.add_header("Authorization", f"Bearer {api_key}")
        try:
            with urllib.request.urlopen(req_m, timeout=20) as r:
                raw_m = r.read().decode("utf-8", errors="replace")
        except urllib.error.HTTPError as e:
            raw_err = e.read().decode("utf-8", errors="replace") if hasattr(e, "read") else str(e)
            code = getattr(e, "code", None)
            raise ValueError(f"DeepSeek API error ({code}): {raw_err}") from e
        parsed_m = json.loads(raw_m)
        ids = self._extract_model_ids(parsed_m)
        return ids

    def _anthropic_stream(self, full_messages, raw_model: str, options=None):
        api_key = get_effective_provider_api_key("anthropic")
        if not api_key:
            raise ValueError("Anthropic API key not set. Use + Add Models... â†’ Anthropic to save it.")

        model = self._resolve_anthropic_model(raw_model)

        system_parts = []
        msg_list = []
        for m in full_messages:
            role = (m.get("role") or "").strip()
            content = m.get("content", "")
            if content is None:
                content = ""
            if not isinstance(content, str):
                content = str(content)
            if role == "system":
                system_parts.append(content)
            elif role in ("user", "assistant"):
                blocks = []
                if content.strip():
                    blocks.append({"type": "text", "text": content})
                imgs = m.get("images")
                if role == "user" and isinstance(imgs, list) and imgs:
                    for b64 in imgs:
                        if isinstance(b64, str) and b64.strip():
                            blocks.append({
                                "type": "image",
                                "source": {"type": "base64", "media_type": "image/png", "data": b64.strip()}
                            })
                msg_list.append({
                    "role": role,
                    "content": blocks if blocks else [{"type": "text", "text": ""}]
                })

        system_text = "\n\n".join([p for p in system_parts if p]).strip()

        max_tokens = int(get_settings().ai_max_tokens or 4096)
        temperature = 0.1
        if options:
            try:
                if "num_predict" in options:
                    max_tokens = int(options["num_predict"])
                elif "max_tokens" in options:
                    max_tokens = int(options["max_tokens"])
            except Exception:
                pass
            try:
                if "temperature" in options:
                    temperature = float(options["temperature"])
            except Exception:
                pass

        cache_policy = self._anthropic_cache_policy(options)
        system_payload, cached_messages, cached_blocks = self._apply_anthropic_cache(system_text, msg_list, cache_policy)

        payload = {
            "model": model,
            "max_tokens": max_tokens,
            "temperature": temperature,
            "messages": cached_messages,
            "stream": True
        }
        if system_payload is not None:
            payload["system"] = system_payload
        try:
            stop_seqs = None
            if options:
                stop_seqs = options.get("stop_sequences") or options.get("stop")
            if isinstance(stop_seqs, (list, tuple)):
                stop_seqs = [str(s) for s in stop_seqs if s is not None and str(s)]
            elif isinstance(stop_seqs, str) and stop_seqs.strip():
                stop_seqs = [stop_seqs.strip()]
            else:
                stop_seqs = ["\n\nUser:", "\n\nAssistant:", "\n\nSystem:"]
            if stop_seqs:
                payload["stop_sequences"] = stop_seqs
        except Exception:
            pass
        try:
            speed = None
            if options:
                speed = options.get("speed") or options.get("anthropic_speed")
            speed = (speed or "").strip().lower()
            if speed == "fast":
                payload["speed"] = "fast"
        except Exception:
            pass

        url = "https://api.anthropic.com/v1/messages"
        def build_request(payload_obj: dict):
            data_bytes = json.dumps(payload_obj).encode("utf-8")
            req = urllib.request.Request(url, data=data_bytes, method="POST")
            req.add_header("Content-Type", "application/json")
            req.add_header("Accept", "text/event-stream")
            req.add_header("x-api-key", api_key)
            req.add_header("anthropic-version", "2023-06-01")
            if self._cfg_bool("anthropic", "enable_prompt_caching_beta_header", True):
                beta_header = self._cfg_str("anthropic", "beta_header", "prompt-caching-2024-07-31")
                if beta_header:
                    req.add_header("anthropic-beta", beta_header)
            return req

        req = build_request(payload)
        prompt_fp = hashlib.sha1(f"{model}|{system_text}|{len(msg_list)}".encode("utf-8", errors="ignore")).hexdigest()[:10]
        logging.info(
            "Anthropic stream cache policy: mode=%s system_cache=%s cached_blocks=%s ttl=%s fp=%s",
            cache_policy.get("mode"),
            isinstance(payload.get("system"), list),
            cached_blocks,
            cache_policy.get("ttl") or "-",
            prompt_fp,
        )

        def _gen():
            stop_reason = None
            usage_snapshot = None
            try:
                try:
                    resp = urllib.request.urlopen(req, timeout=60)
                except urllib.error.HTTPError as e:
                    raw_err = e.read().decode("utf-8", errors="replace") if hasattr(e, "read") else str(e)
                    code = getattr(e, "code", None)
                    if code == 400:
                        has_cache = isinstance(payload.get("system"), list) or self._anthropic_payload_has_message_cache(payload)
                        has_speed = "speed" in payload

                        if has_cache:
                            payload2 = self._anthropic_strip_message_cache(payload)
                            if isinstance(payload2.get("system"), list):
                                payload2["system"] = system_text if system_text else payload2.get("system")
                            try:
                                req2 = build_request(payload2)
                                resp = urllib.request.urlopen(req2, timeout=60)
                            except urllib.error.HTTPError as e2:
                                if has_speed:
                                    payload3 = dict(payload2)
                                    payload3.pop("speed", None)
                                    req3 = build_request(payload3)
                                    resp = urllib.request.urlopen(req3, timeout=60)
                                else:
                                    raise e2
                        elif has_speed:
                            payload2 = dict(payload)
                            payload2.pop("speed", None)
                            req2 = build_request(payload2)
                            resp = urllib.request.urlopen(req2, timeout=60)
                        else:
                            raise
                    else:
                        raise

                with resp:
                    data_lines = []
                    while True:
                        if self.stop_event.is_set():
                            break
                        line = resp.readline()
                        if not line:
                            break
                        s = line.decode("utf-8", errors="replace").strip("\r\n")
                        if not s:
                            if not data_lines:
                                continue
                            joined = "\n".join(data_lines)
                            data_lines = []
                            if joined.strip() == "[DONE]":
                                break
                            try:
                                obj = json.loads(joined)
                            except Exception:
                                continue
                            t = obj.get("type")
                            if t == "content_block_delta":
                                delta = obj.get("delta") or {}
                                if delta.get("type") == "text_delta":
                                    text = delta.get("text") or ""
                                    if text:
                                        yield {"message": {"content": text}}
                            elif t == "message_start":
                                usage_snapshot = (obj.get("message") or {}).get("usage")
                            elif t == "message_delta":
                                delta = obj.get("delta") or {}
                                if delta.get("stop_reason") is not None:
                                    stop_reason = delta.get("stop_reason")
                                if delta.get("usage"):
                                    usage_snapshot = delta.get("usage")
                            elif t == "error":
                                err = obj.get("error") or {}
                                raise ValueError(f"Anthropic API error ({err.get('type')}): {err.get('message')} request_id={obj.get('request_id')}")
                            elif t == "message_stop":
                                break
                            continue

                        if s.startswith("data:"):
                            data_lines.append(s[len("data:"):].lstrip())
                    done_reason = "stop"
                    if stop_reason == "max_tokens":
                        done_reason = "length"
                    elif stop_reason:
                        done_reason = str(stop_reason)
                    if isinstance(usage_snapshot, dict):
                        logging.info(
                            "Anthropic stream usage: in=%s out=%s cache_read=%s cache_create=%s fp=%s",
                            usage_snapshot.get("input_tokens"),
                            usage_snapshot.get("output_tokens"),
                            usage_snapshot.get("cache_read_input_tokens"),
                            usage_snapshot.get("cache_creation_input_tokens"),
                            prompt_fp,
                        )
                    yield {"done": True, "done_reason": done_reason}
            except urllib.error.HTTPError as e:
                raw_err = e.read().decode("utf-8", errors="replace") if hasattr(e, "read") else str(e)
                if not (raw_err or "").strip():
                    raw_err = "(empty error body)"
                raise ValueError(f"Anthropic API error ({getattr(e,'code','unknown')}): {raw_err}") from e
        return _gen()

    def _anthropic_messages(self, full_messages, raw_model: str, options=None) -> str:
        api_key = get_effective_provider_api_key("anthropic")
        if not api_key:
            raise ValueError("Anthropic API key not set. Use + Add Models... â†’ Anthropic to save it.")

        model = self._resolve_anthropic_model(raw_model)

        system_parts = []
        msg_list = []
        for m in full_messages:
            role = (m.get("role") or "").strip()
            content = m.get("content", "")
            if content is None:
                content = ""
            if not isinstance(content, str):
                content = str(content)
            if role == "system":
                system_parts.append(content)
            elif role in ("user", "assistant"):
                blocks = []
                if content.strip():
                    blocks.append({"type": "text", "text": content})
                imgs = m.get("images")
                if role == "user" and isinstance(imgs, list) and imgs:
                    for b64 in imgs:
                        if isinstance(b64, str) and b64.strip():
                            blocks.append({
                                "type": "image",
                                "source": {"type": "base64", "media_type": "image/png", "data": b64.strip()}
                            })
                msg_list.append({
                    "role": role,
                    "content": blocks if blocks else [{"type": "text", "text": ""}]
                })

        system_text = "\n\n".join([p for p in system_parts if p]).strip()

        max_tokens = int(get_settings().ai_max_tokens or 4096)
        temperature = 0.1
        if options:
            try:
                if "num_predict" in options:
                    max_tokens = int(options["num_predict"])
                elif "max_tokens" in options:
                    max_tokens = int(options["max_tokens"])
            except Exception:
                pass
            try:
                if "temperature" in options:
                    temperature = float(options["temperature"])
            except Exception:
                pass

        cache_policy = self._anthropic_cache_policy(options)
        system_payload, cached_messages, cached_blocks = self._apply_anthropic_cache(system_text, msg_list, cache_policy)

        payload = {
            "model": model,
            "max_tokens": max_tokens,
            "temperature": temperature,
            "messages": cached_messages
        }
        if system_payload is not None:
            payload["system"] = system_payload
        try:
            stop_seqs = None
            if options:
                stop_seqs = options.get("stop_sequences") or options.get("stop")
            if isinstance(stop_seqs, (list, tuple)):
                stop_seqs = [str(s) for s in stop_seqs if s is not None and str(s)]
            elif isinstance(stop_seqs, str) and stop_seqs.strip():
                stop_seqs = [stop_seqs.strip()]
            else:
                stop_seqs = ["\n\nUser:", "\n\nAssistant:", "\n\nSystem:"]
            if stop_seqs:
                payload["stop_sequences"] = stop_seqs
        except Exception:
            pass
        try:
            speed = None
            if options:
                speed = options.get("speed") or options.get("anthropic_speed")
            speed = (speed or "").strip().lower()
            if speed == "fast":
                payload["speed"] = "fast"
        except Exception:
            pass

        url = "https://api.anthropic.com/v1/messages"
        data = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(url, data=data, method="POST")
        req.add_header("Content-Type", "application/json")
        req.add_header("x-api-key", api_key)
        req.add_header("anthropic-version", "2023-06-01")
        if self._cfg_bool("anthropic", "enable_prompt_caching_beta_header", True):
            beta_header = self._cfg_str("anthropic", "beta_header", "prompt-caching-2024-07-31")
            if beta_header:
                req.add_header("anthropic-beta", beta_header)

        prompt_fp = hashlib.sha1(f"{model}|{system_text}|{len(msg_list)}".encode("utf-8", errors="ignore")).hexdigest()[:10]
        logging.info(
            "Anthropic message cache policy: mode=%s system_cache=%s cached_blocks=%s ttl=%s fp=%s",
            cache_policy.get("mode"),
            isinstance(payload.get("system"), list),
            cached_blocks,
            cache_policy.get("ttl") or "-",
            prompt_fp,
        )

        def parse_error(raw_text: str):
            try:
                obj = json.loads(raw_text)
                err = obj.get("error") or {}
                return err.get("type"), err.get("message"), obj.get("request_id")
            except Exception:
                return None, raw_text, None
        
        def list_models() -> list:
            try:
                url_models = "https://api.anthropic.com/v1/models"
                req_m = urllib.request.Request(url_models, method="GET")
                req_m.add_header("x-api-key", api_key)
                req_m.add_header("anthropic-version", "2023-06-01")
                with urllib.request.urlopen(req_m, timeout=15) as r:
                    raw_m = r.read().decode("utf-8", errors="replace")
                parsed_m = json.loads(raw_m)
                ids = self._extract_model_ids(parsed_m)
                return ids
            except Exception:
                return []

        def send(payload_obj: dict) -> str:
            data_bytes = json.dumps(payload_obj).encode("utf-8")
            req_obj = urllib.request.Request(url, data=data_bytes, method="POST")
            req_obj.add_header("Content-Type", "application/json")
            req_obj.add_header("x-api-key", api_key)
            req_obj.add_header("anthropic-version", "2023-06-01")
            if self._cfg_bool("anthropic", "enable_prompt_caching_beta_header", True):
                beta_header = self._cfg_str("anthropic", "beta_header", "prompt-caching-2024-07-31")
                if beta_header:
                    req_obj.add_header("anthropic-beta", beta_header)
            with urllib.request.urlopen(req_obj, timeout=30) as resp:
                return resp.read().decode("utf-8", errors="replace")

        raw = None
        last_http_error = None
        retry_delays = [0.5, 1.5, 3.0]
        removed_cache = False
        removed_speed = False

        for delay in [0.0] + retry_delays:
            if delay:
                time.sleep(delay)
            try:
                raw = send(payload)
                last_http_error = None
                break
            except urllib.error.HTTPError as e:
                last_http_error = e
                raw_err = e.read().decode("utf-8", errors="replace") if hasattr(e, "read") else str(e)
                code = getattr(e, "code", None)
                err_type, err_msg, req_id = parse_error(raw_err)
                if code == 400:
                    if (not removed_cache) and (isinstance(payload.get("system"), list) or self._anthropic_payload_has_message_cache(payload)):
                        removed_cache = True
                        payload = self._anthropic_strip_message_cache(payload)
                        if isinstance(payload.get("system"), list):
                            payload["system"] = system_text if system_text else payload.get("system")
                        continue
                    if (not removed_speed) and "speed" in payload:
                        removed_speed = True
                        payload.pop("speed", None)
                        continue
                if code in (500, 529, 429):
                    continue
                if code == 404 and "model" in (err_msg or "").lower():
                    candidates = list_models()
                    fallback_models = self._choose_anthropic_fallback_models(payload.get("model") or "", candidates)
                    for alt in fallback_models:
                        if alt == payload.get("model"):
                            continue
                        payload2 = dict(payload)
                        payload2["model"] = alt
                        try:
                            raw2 = send(payload2)
                            try:
                                parsed2 = json.loads(raw2)
                                parts2 = parsed2.get("content") or []
                                out2 = ""
                                for p2 in parts2:
                                    if isinstance(p2, dict) and p2.get("type") == "text":
                                        out2 += p2.get("text", "")
                                if out2:
                                    return out2
                            except Exception:
                                if raw2:
                                    return raw2
                        except urllib.error.HTTPError:
                            continue
                        except Exception:
                            continue
                suffix = f" request_id={req_id}" if req_id else ""
                raise ValueError(f"Anthropic API error ({code} {err_type}): {err_msg}{suffix}") from e
            except Exception as e:
                raise ValueError(f"Anthropic request failed: {e}") from e

        if last_http_error is not None:
            raw_err = last_http_error.read().decode("utf-8", errors="replace") if hasattr(last_http_error, "read") else str(last_http_error)
            code = getattr(last_http_error, "code", None)
            err_type, err_msg, req_id = parse_error(raw_err)
            suffix = f" request_id={req_id}" if req_id else ""
            raise ValueError(f"Anthropic API error ({code} {err_type}): {err_msg}{suffix}") from last_http_error

        if not isinstance(raw, str):
            return ""

        try:
            parsed = json.loads(raw)
        except Exception:
            return raw

        parts = parsed.get("content") or []
        out = ""
        for p in parts:
            if isinstance(p, dict) and p.get("type") == "text":
                text = p.get("text")
                if isinstance(text, str):
                    out += text
        usage = parsed.get("usage") if isinstance(parsed, dict) else None
        if isinstance(usage, dict):
            logging.info(
                "Anthropic usage: in=%s out=%s cache_read=%s cache_create=%s fp=%s",
                usage.get("input_tokens"),
                usage.get("output_tokens"),
                usage.get("cache_read_input_tokens"),
                usage.get("cache_creation_input_tokens"),
                prompt_fp,
            )
        return out or ""

    def list_anthropic_models(self) -> List[str]:
        api_key = get_provider_api_key("anthropic")
        if not api_key:
            raise ValueError("Anthropic API key not set.")
        url_models = "https://api.anthropic.com/v1/models"
        req_m = urllib.request.Request(url_models, method="GET")
        req_m.add_header("x-api-key", api_key)
        req_m.add_header("anthropic-version", "2023-06-01")
        try:
            with urllib.request.urlopen(req_m, timeout=20) as r:
                raw_m = r.read().decode("utf-8", errors="replace")
        except urllib.error.HTTPError as e:
            raw_err = e.read().decode("utf-8", errors="replace") if hasattr(e, "read") else str(e)
            code = getattr(e, "code", None)
            try:
                obj = json.loads(raw_err)
                err = obj.get("error") or {}
                err_type = err.get("type")
                err_msg = err.get("message")
                req_id = obj.get("request_id")
                suffix = f" request_id={req_id}" if req_id else ""
                raise ValueError(f"Anthropic API error ({code} {err_type}): {err_msg}{suffix}") from e
            except Exception:
                raise ValueError(f"Anthropic API error ({code}): {raw_err}") from None
        parsed_m = json.loads(raw_m)
        ids = self._extract_model_ids(parsed_m)
        return ids

    def list_kimi_models(self) -> List[str]:
        api_key = get_provider_api_key("kimi")
        if not api_key:
            proxy_enabled = bool(getattr(get_settings(), "remote_proxy_enabled", True))
            if proxy_enabled:
                return ["kimi-k2.6", "kimi-k2-5", "kimi-k2-turbo", "kimi-k2-thinking", "moonshot-v1-8k", "moonshot-v1-32k", "moonshot-v1-128k"]
            raise ValueError("Kimi API key not set.")
        # NOTE: API key'i temizle
        api_key = api_key.strip()
        url_models = f"{self._kimi_base_url()}/v1/models"
        req_m = urllib.request.Request(url_models, method="GET")
        # NOTE: Bearer token formatı (OpenAI SDK uyumlu)
        req_m.add_header("Authorization", f"Bearer {api_key}")
        req_m.add_header("Content-Type", "application/json")
        try:
            with urllib.request.urlopen(req_m, timeout=20) as r:
                raw_m = r.read().decode("utf-8", errors="replace")
        except urllib.error.HTTPError as e:
            raw_err = e.read().decode("utf-8", errors="replace") if hasattr(e, "read") else str(e)
            code = getattr(e, "code", None)
            raise ValueError(f"Kimi API error ({code}): {raw_err}") from e
        parsed_m = json.loads(raw_m)
        ids = self._extract_model_ids(parsed_m)
        # NOTE: Debug: Gelen modelleri logla
        logging.info(f"Kimi API returned models: {ids}")
        return ids

    def _resolve_anthropic_model(self, raw_model: str) -> str:
        m = (raw_model or "").strip()
        # Normalizasyon: nokta yerine tire
        norm = m.replace(".", "-").lower()
        mapping = {
            "claude-opus-4-6": "claude-opus-4-6",
            "claude-3-opus": "claude-3-opus-20240229",
            "claude-3-sonnet": "claude-3-sonnet-20240229",
            "claude-3-haiku": "claude-3-haiku-20240307",
            "claude-3.5-sonnet": "claude-3-5-sonnet-20240620",
            "claude-3-5-sonnet": "claude-3-5-sonnet-20240620",
            # Yaygın yazım hataları / kısa adlar
            "claude-3-7": "claude-3-5-sonnet-20240620",
            "claude-3-7-sonnet": "claude-3-5-sonnet-20240620",
            "claude-3-7-opus": "claude-3-opus-20240229",
            "claude-3-7-haiku": "claude-3-haiku-20240307"
        }
        if norm in mapping:
            return mapping[norm]
        if m.startswith("claude-"):
            return m
        return "claude-3-5-sonnet-20240620"

    def execute_terminal_command(self, command: str, foreground: bool = False, show_output: bool = True, working_directory: Optional[str] = None) -> str:
        """
        Terminal komutu çalıştırır
        
        Args:
            command: Çalıştırılacak komut
            foreground: True ise ön planda çalıştırır, False ise arka planda
            show_output: True ise çıktıyı kullanıcıya gösterir
            working_directory: Çalışma dizini
            
        Returns:
            Komut çıktısı (foreground=True ise) veya boş string
        """
        try:
            if self.terminal:
                # Terminal'in working directory'ini güncelle
                if working_directory:
                    self.terminal.set_working_directory(working_directory)

                # AI'ın seçimine göre çalıştır
                if foreground:
                    # Ön planda çalıştır - çıktıyı bekle ve göster
                    result = self.terminal.execute_command(command, wait_for_output=True, timeout=60.0)
                    if show_output and result:
                        return f"[Terminal Output]:\n{result}"
                    return result or ""
                else:
                    # Arka planda çalıştır
                    self.terminal.execute_command(command, wait_for_output=False)
                    return "[Background Execution] Command started in background."
            else:
                return "Terminal mevcut değil."
        except Exception as e:
            return f"Terminal hatası: {str(e)}"

    def get_terminal_history(self) -> List[str]:
        """Terminal geçmişini döndürür"""
        if self.terminal:
            return self.terminal.history
        return []

    def stop_generation(self):
        """AI yanıtı üretimini durdurur"""
        self.stop_event.set()

    def reset_stop_event(self):
        """Stop event'i sıfırlar"""
        self.stop_event.clear()

    def clear_loop_history(self):
        """Loop detection history'yi sıfırlar (yeni chat / restore / clear all data)"""
        with self._response_history_lock:
            self.response_history = []
            self._loop_fingerprint_history = []

    def set_model(self, model_name: str):
        """AI modelini değiştirir"""
        with self._model_name_lock:
            self.model_name = model_name

    def detect_loop(self, response: str) -> bool:
        """
        Tekrarlayan yanıtları tespit eder.

        Bu kontrol, normal çok-adımlı tool batch'lerini (çoklu READ_FILE / WRITE_FILE)
        yanlışlıkla loop sanmamak için, response içindeki tool sayısına göre değil;
        ardışık turn'lerde aynı "tool fingerprint" tekrarına göre karar verir.
        """
        if not self.loop_detection_enabled:
            return False
        
        with self._response_history_lock:
            # Yanıtı geçmişe ekle
            self.response_history.append(response)
            self._loop_fingerprint_history.append(self._build_loop_fingerprint(response))
            
            # Geçmişi sınırla
            if len(self.response_history) > self.max_history_size:
                self.response_history = self.response_history[-self.max_history_size:]
                self._loop_fingerprint_history = self._loop_fingerprint_history[-self.max_history_size:]
            
            if len(self.response_history) >= 3:
                last_three = self.response_history[-3:]
                if len(set(last_three)) == 1:
                    logging.warning("[SECURITY] Loop detected: Identical response repeated 3 times")
                    return True

                last_three_fp = self._loop_fingerprint_history[-3:]
                if self._fingerprints_match(last_three_fp):
                    if self._fingerprint_is_low_progress(last_three_fp[-1]):
                        logging.warning("[SECURITY] Loop detected: Same low-progress tool fingerprint repeated 3 times")
                        return True

        return False

    def _build_loop_fingerprint(self, response: str) -> tuple[tuple[str, str], ...]:
        try:
            from core.atomic_response_parser import XML_CALL_RE, XML_PARAM_RE, decode_base64_content, normalize_tool_params, unwrap_cdata
        except Exception:
            XML_CALL_RE = None
            XML_PARAM_RE = None
            def unwrap_cdata(value: str) -> str:
                return value
            def decode_base64_content(content: str) -> str:
                return content
            def normalize_tool_params(tool_name: str, params: dict[str, Any] | None) -> dict[str, Any]:
                return params or {}

        normalized = str(response or "")
        extracted: list[tuple[str, str]] = []
        if XML_CALL_RE and XML_PARAM_RE:
            for call in XML_CALL_RE.finditer(normalized):
                tool_name = str(call.group(1) or "").strip().upper()
                inner = call.group(2) or ""
                params: dict[str, str] = {}
                for param in XML_PARAM_RE.finditer(inner):
                    key = str(param.group(1) or "").strip()
                    raw = str(param.group(2) or "").strip()
                    raw = unwrap_cdata(raw)
                    raw = decode_base64_content(raw)
                    params[key] = raw
                normalized_params = normalize_tool_params(tool_name, params)
                fingerprint_key = ""
                if tool_name in {"READ_FILE", "WRITE_FILE", "SEARCH_REPLACE"}:
                    fingerprint_key = str(normalized_params.get("file_path") or "").strip().replace("\\", "/").lower()
                elif tool_name in {"TERMINAL", "RUN_COMMAND"}:
                    fingerprint_key = self._normalize_command_fingerprint(str(normalized_params.get("command") or ""))
                extracted.append((tool_name, fingerprint_key))

        if extracted:
            return tuple(extracted)

        import re

        for match in re.finditer(r"\b(READ_FILE|WRITE_FILE|SEARCH_REPLACE)\b[:\s]+([^\s\n]+)", normalized, re.IGNORECASE):
            extracted.append((match.group(1).upper(), match.group(2).strip().replace("\\", "/").lower()))
        for match in re.finditer(r"\b(?:TERMINAL|RUN_COMMAND)\b[:\s]+([^\n]+)", normalized, re.IGNORECASE):
            extracted.append(("TERMINAL", self._normalize_command_fingerprint(match.group(1))))

        return tuple(extracted)

    def _normalize_command_fingerprint(self, command: str) -> str:
        value = str(command or "").strip().lower()
        if not value:
            return ""
        value = " ".join(value.split())
        value = value[:240]
        return value

    def _fingerprints_match(self, fingerprints: list[tuple[tuple[str, str], ...]]) -> bool:
        if len(fingerprints) < 2:
            return False
        first = fingerprints[0]
        if not first:
            return False
        return all(fp == first for fp in fingerprints[1:])

    def _fingerprint_is_low_progress(self, fingerprint: tuple[tuple[str, str], ...]) -> bool:
        if not fingerprint:
            return True
        for tool_name, _ in fingerprint:
            if tool_name in {"WRITE_FILE", "SEARCH_REPLACE"}:
                return False
        return True
    
    def _calculate_similarity(self, s1: str, s2: str) -> float:
        """
        İki string arasındaki benzerliği hesapla (0-1 arası)
        Basit ama etkili algoritma
        """
        if not s1 or not s2:
            return 0.0
        
        # Küçük harf ve temizleme
        s1_clean = s1.lower().strip()
        s2_clean = s2.lower().strip()
        
        # Tamamen aynı mı?
        if s1_clean == s2_clean:
            return 1.0
        
        # Kelime benzerliği
        words1 = set(s1_clean.split())
        words2 = set(s2_clean.split())
        
        if not words1 or not words2:
            return 0.0
        
        # Jaccard benzerliği
        intersection = len(words1 & words2)
        union = len(words1 | words2)
        
        if union == 0:
            return 0.0
        
        return intersection / union

    # ==================== AI AUTONOMY METHODS ====================
    
    def should_auto_fix_error(self, error_type: str, error_severity: str, 
                             fix_complexity: str) -> bool:
        """
        AI hata düzeltme kararı verir
        
        Args:
            error_type: Hata türü (syntax, logic, runtime)
            error_severity: Şiddet (low, medium, high, critical)
            fix_complexity: Düzeltme karmaşıklığı (simple, moderate, complex)
        
        Returns:
            bool: AI düzeltme yapmalı mı
        """
        try:
            settings = get_settings()
            if not getattr(settings, 'ai_autonomy_auto_fix', True):
                return False
            
            autonomy_mgr = _get_autonomy_manager()
            decision = autonomy_mgr.should_auto_fix(error_type, error_severity, fix_complexity)
            autonomy_mgr.log_decision(decision)
            
            # Güven eşiği kontrolü
            threshold = getattr(settings, 'ai_autonomy_auto_fix_threshold', 0.75)
            return decision.confidence >= threshold and decision.action == "auto_fix"
            
        except Exception as e:
            logging.error(f"[AI_AUTONOMY] Auto-fix decision error: {e}")
            return False
    
    def select_test_strategy(self, code_complexity: int, 
                            function_count: int,
                            has_external_deps: bool) -> str:
        """
        AI test stratejisi seçer
        
        Returns:
            str: Test stratejisi (unit, integration, e2e, none)
        """
        try:
            settings = get_settings()
            if not getattr(settings, 'ai_autonomy_test_strategy', True):
                return "unit"  # Varsayılan
            
            autonomy_mgr = _get_autonomy_manager()
            decision = autonomy_mgr.select_test_strategy(code_complexity, function_count, has_external_deps)
            autonomy_mgr.log_decision(decision)
            
            return decision.action
            
        except Exception as e:
            logging.error(f"[AI_AUTONOMY] Test strategy error: {e}")
            return "unit"
    
    def determine_review_depth(self, change_size: int, 
                              is_critical_file: bool,
                              author_experience: str) -> str:
        """
        AI kod inceleme derinliğine karar verir
        
        Returns:
            str: İnceleme derinliği (quick, standard, deep)
        """
        try:
            settings = get_settings()
            if not getattr(settings, 'ai_autonomy_review_depth', True):
                return "standard"  # Varsayılan
            
            autonomy_mgr = _get_autonomy_manager()
            decision = autonomy_mgr.determine_review_depth(change_size, is_critical_file, author_experience)
            autonomy_mgr.log_decision(decision)
            
            return decision.action
            
        except Exception as e:
            logging.error(f"[AI_AUTONOMY] Review depth error: {e}")
            return "standard"
    
    def should_refactor_now(self, technical_debt_score: float,
                           code_smell_count: int,
                           current_sprint_phase: str = "development") -> bool:
        """
        AI refactoring zamanlamasına karar verir
        
        Returns:
            bool: Şimdi refactor yapmalı mı
        """
        try:
            settings = get_settings()
            if not getattr(settings, 'ai_autonomy_refactor_timing', True):
                return False  # Kullanıcıya sor
            
            autonomy_mgr = _get_autonomy_manager()
            decision = autonomy_mgr.should_refactor_now(technical_debt_score, code_smell_count, current_sprint_phase)
            autonomy_mgr.log_decision(decision)
            
            return decision.action in ["refactor_now", "boy_scout_refactor"]
            
        except Exception as e:
            logging.error(f"[AI_AUTONOMY] Refactor timing error: {e}")
            return False
    
    def determine_doc_level(self, is_public_api: bool,
                           function_complexity: int,
                           has_examples: bool) -> str:
        """
        AI dokümantasyon seviyesine karar verir
        
        Returns:
            str: Dokümantasyon seviyesi (detailed_docstring, moderate_docstring, minimal_comment)
        """
        try:
            settings = get_settings()
            if not getattr(settings, 'ai_autonomy_doc_generation', True):
                return "moderate_docstring"  # Varsayılan
            
            autonomy_mgr = _get_autonomy_manager()
            decision = autonomy_mgr.determine_doc_level(is_public_api, function_complexity, has_examples)
            autonomy_mgr.log_decision(decision)
            
            return decision.action
            
        except Exception as e:
            logging.error(f"[AI_AUTONOMY] Doc level error: {e}")
            return "moderate_docstring"
    
    def analyze_imports_autonomous(self, code: str, file_path: str) -> Dict:
        """
        AI import yönetimine karar verir
        
        Returns:
            Dict: Import analizi sonuçları
        """
        try:
            settings = get_settings()
            if not getattr(settings, 'ai_autonomy_import_management', True):
                return {"action": "no_action", "unused_imports": []}
            
            autonomy_mgr = _get_autonomy_manager()
            decision = autonomy_mgr.analyze_imports(code, file_path)
            autonomy_mgr.log_decision(decision)
            
            return decision.parameters
            
        except Exception as e:
            logging.error(f"[AI_AUTONOMY] Import analysis error: {e}")
            return {"action": "no_action", "unused_imports": []}
    
    def select_optimization_level(self, performance_critical: bool,
                                 current_complexity: int,
                                 user_preference: str = "balanced") -> str:
        """
        AI optimizasyon seviyesine karar verir
        
        Returns:
            str: Optimizasyon seviyesi (none, basic, aggressive)
        """
        try:
            settings = get_settings()
            if not getattr(settings, 'ai_autonomy_optimization', True):
                return "none"  # Varsayılan
            
            autonomy_mgr = _get_autonomy_manager()
            decision = autonomy_mgr.select_optimization_level(performance_critical, current_complexity, user_preference)
            autonomy_mgr.log_decision(decision)
            
            return decision.action
            
        except Exception as e:
            logging.error(f"[AI_AUTONOMY] Optimization level error: {e}")
            return "none"
    
    def determine_security_level(self, handles_user_input: bool,
                                has_network_ops: bool,
                                file_operations: bool) -> str:
        """
        AI güvenlik audit seviyesine karar verir
        
        Returns:
            str: Güvenlik seviyesi (basic, standard, strict)
        """
        try:
            settings = get_settings()
            if not getattr(settings, 'ai_autonomy_security_level', True):
                return "standard"  # Varsayılan
            
            autonomy_mgr = _get_autonomy_manager()
            decision = autonomy_mgr.determine_security_level(handles_user_input, has_network_ops, file_operations)
            autonomy_mgr.log_decision(decision)
            
            return decision.action
            
        except Exception as e:
            logging.error(f"[AI_AUTONOMY] Security level error: {e}")
            return "standard"
    
    def select_context_files(self, main_file: str, 
                            all_files: List[str],
                            max_context_size: int = 10) -> List[str]:
        """
        AI hangi dosyaları analiz edeceğine karar verir
        
        Returns:
            List[str]: Seçilen dosyalar
        """
        try:
            settings = get_settings()
            if not getattr(settings, 'ai_autonomy_context_selection', True):
                return all_files[:max_context_size]  # Varsayılan: ilk N dosya
            
            autonomy_mgr = _get_autonomy_manager()
            decision = autonomy_mgr.select_context_files(main_file, all_files, max_context_size)
            autonomy_mgr.log_decision(decision)
            
            selected = decision.parameters.get("selected_files")
            if isinstance(selected, list):
                return selected
            return all_files[:max_context_size]
            
        except Exception as e:
            logging.error(f"[AI_AUTONOMY] Context selection error: {e}")
            return all_files[:max_context_size]
    
    def evaluate_action_confidence(self, confidence_score: float,
                                  action_type: str,
                                  impact_level: str) -> str:
        """
        AI güven skoruna göre aksiyon kararı verir
        
        Returns:
            str: Aksiyon (auto_execute, execute_with_log, suggest_to_user, reject)
        """
        try:
            settings = get_settings()
            full_control = getattr(settings, 'ai_autonomy_full_control', True)
            
            # Full control kapalıysa her zaman suggest_to_user
            if not full_control:
                return "suggest_to_user"
            
            autonomy_mgr = _get_autonomy_manager()
            decision = autonomy_mgr.evaluate_confidence(confidence_score, action_type, impact_level)
            autonomy_mgr.log_decision(decision)
            
            return decision.action
            
        except Exception as e:
            logging.error(f"[AI_AUTONOMY] Confidence evaluation error: {e}")
            return "suggest_to_user"

    def streaming_chat(self, message: str, callback=None):
        """Real-time streaming chat - anlık dosya oluşturma ve kod yazma"""
        if not message.strip():
            return
        
        # User mesajını context'e ekle
        self.context_manager.add_chat_message("user", message)
        
        # Aktif dosyayı context'e ekle
        file_manager = self.file_manager
        current_file = getattr(file_manager, 'current_file', None) if file_manager is not None else None
        if file_manager is not None and isinstance(current_file, str) and current_file:
            # Güvenli dosya okuma kullan
            success, content = file_manager.safe_read_file(current_file)
            if success and content:
                self.context_manager.update_file_context(current_file, content)
            elif not success:
                logging.warning(f"Aktif dosya okunamadı: {content}")  # content burada hata mesajı içerir
        
        # Optimize edilmiş prompt oluştur
        optimized_prompt = self.context_manager.get_optimized_prompt(message)
        
        def _task():
            try:
                # AI çağrısı
                response = self._call_ai(optimized_prompt)
                
                # Response'ı parse et
                actions = self.response_parser.parse_response(response)
                explanation = self.response_parser.extract_explanation(response)
                
                # NOTE: Interactive call'ları parse et ve işle
                interactive_result = self._parse_and_execute_interactive_calls(response)
                if interactive_result:
                    explanation += f"\n\n[INTERACTIVE] {interactive_result}"
                
                # Action'ları doğrula
                if self.enable_validation and actions:
                    validated_actions = self._validate_actions(actions)
                    if validated_actions:
                        # Validation sorunları varsa kullanıcıya bildir
                        issues = [issue for action in validated_actions for issue in action.issues]
                        if issues:
                            explanation += "\n\n[WARNING] Validation Issues Found:\n"
                            for issue in issues[:5]:  # İlk 5 issue
                                explanation += f"- {issue.message}\n"
                
                # AI response'unu context'e ekle
                self.context_manager.add_chat_message("assistant", response)
                
                # Callback ile sonuçları gönder
                if callback:
                    callback({
                        'response': explanation,
                        'actions': actions,
                        'validation_enabled': self.enable_validation
                    })
                    
            except Exception as e:
                logging.error(f"Streaming chat hatası: {e}")
                if callback:
                    callback({'error': str(e)})
        
        # Thread'de çalıştır
        self.executor.submit(_task)

    def _parse_and_execute_interactive_calls(self, response: str) -> Optional[str]:
        """XML formatındaki interactive call'ları parse eder ve çalıştırır"""
        import re
        
        # ask_user_option call'larını bul
        pattern = r'<call\s+name=["\']ask_user_option["\']>(.*?)</call>'
        matches = re.findall(pattern, response, re.DOTALL | re.IGNORECASE)
        
        for match in matches:
            # Parametreleri çıkar
            question_match = re.search(r'<parameter\s+name=["\']question["\']>(.*?)</parameter>', match, re.DOTALL)
            options_match = re.search(r'<parameter\s+name=["\']options["\']>(.*?)</parameter>', match, re.DOTALL)
            
            if question_match and options_match:
                question = question_match.group(1).strip()
                options_str = options_match.group(1).strip()
                
                try:
                    # JSON options'ı parse et
                    options = json.loads(options_str)
                    
                    # Kullanıcıya soru sor
                    logging.info(f"[INTERACTIVE] Asking user: {question}")
                    result = self.ask_user_question(question, options, timeout=300)
                    
                    if result:
                        return f"Kullanıcı seçimi: {result}"
                    else:
                        return "Kullanıcı yanıt vermedi (timeout)"
                        
                except Exception as e:
                    logging.error(f"[INTERACTIVE] Error parsing options: {e}")
        
        return None
    
    def _call_ai(self, prompt: str) -> str:
        """AI çağrısı yapar"""
        messages = [{'role': 'user', 'content': prompt}]
        response = self.chat(messages)
        return response

    def _validate_actions(self, actions: List) -> List:
        """Action'ları doğrular"""
        if not self.code_validator:
            return actions
        
        validated = []
        for action in actions:
            validation_result = self.code_validator.validate_action(action)
            action.issues = validation_result.issues
            validated.append(action)
        
        return validated

    def add_pending_command(self, command: str, approval_callback=None):
        """Onay bekleyen komut ekler"""
        if not command:
            return
        with self._pending_commands_lock:
            self.pending_commands.append(command)
            if approval_callback:
                self._pending_command_callbacks[command] = approval_callback

    def approve_pending_command(self, command: str):
        """Bekleyen komutu onaylar"""
        with self._pending_commands_lock:
            if command in self.pending_commands:
                self.pending_commands.remove(command)
                cb = self._pending_command_callbacks.pop(command, None)
                if cb:
                    try:
                        cb(command)
                        return True
                    except Exception:
                        return False
                return True
            return False

    def reject_pending_command(self, command: str):
        with self._pending_commands_lock:
            if command in self.pending_commands:
                self.pending_commands.remove(command)
            try:
                self._pending_command_callbacks.pop(command, None)
            except Exception:
                pass

    def clear_pending_commands(self):
        """Bekleyen komutları temizler"""
        with self._pending_commands_lock:
            self.pending_commands.clear()
            self._pending_command_callbacks = {}

    def process_with_reasoning(self, request: str, context: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Reasoning engine ile istek işler"""
        if not self.enable_reasoning or not self.reasoning_engine:
            return self.process_autonomous(request)

        enriched_context = dict(context or {})
        self.current_goal = request
        self.current_plan = None
        self.current_step = None
        self.last_error = None
        self.retry_count = 0
        self.approval_required = False
        self._set_state(AIExecutionState.ANALYZING, request=request)

        try:
            self._set_state(AIExecutionState.PLANNING)
            result = self.reasoning_engine.process_request(request, enriched_context)
            plan = result.get('plan')
            self.current_plan = {
                'goal': getattr(plan, 'goal', None),
                'estimated_time': getattr(plan, 'estimated_time', None),
                'required_tools': getattr(plan, 'required_tools', None),
                'success_criteria': getattr(plan, 'success_criteria', None)
            } if plan else None
            self._set_state(AIExecutionState.EXECUTING, plan=self.current_plan)

            fallback_actions = result.get('execution', {}).get('fallback_actions', [])
            if fallback_actions:
                self.retry_count = len(fallback_actions)
                self.current_step = fallback_actions[0].get('description')
                self._set_state(AIExecutionState.RECOVERING, fallback_actions=fallback_actions)

            self.current_step = None

            final_confidence = result.get('final_result', {}).get('final_confidence', 0.0)
            self._set_state(AIExecutionState.COMPLETED, final_confidence=final_confidence)
            return result
        except Exception as e:
            logging.error(f"Reasoning process error: {e}")
            self.last_error = str(e)
            self._set_state(AIExecutionState.ERROR, error=str(e))
            return {"error": str(e), "request": request}

    def process_pipeline_request(self, file_path: str, file_content: str, user_message: str) -> Dict[str, Any]:
        """Pipeline + reasoning entegrasyonunu tek noktadan yürütür"""
        try:
            from core.ai_integration_pipeline import create_ai_request_from_pipeline

            ai_request = create_ai_request_from_pipeline(file_path, file_content, user_message)
            if ai_request.get('error'):
                self.last_error = ai_request['error']
                self._set_state(AIExecutionState.ERROR, error=ai_request['error'])
                return ai_request

            reasoning_context = ai_request.get('reasoning_context', {})
            reasoning_context['pipeline_metadata'] = ai_request.get('metadata', {})
            reasoning_context['pipeline_context'] = ai_request.get('context', '')
            reasoning_context['file_path'] = file_path
            return self.process_with_reasoning(user_message, reasoning_context)
        except Exception as e:
            logging.error(f"Pipeline reasoning error: {e}")
            self.last_error = str(e)
            self._set_state(AIExecutionState.ERROR, error=str(e))
            return {"error": str(e), "file_path": file_path, "request": user_message}

    def get_tool_usage_stats(self) -> Dict[str, int]:
        """Araç kullanım istatistiklerini alır"""
        if self.enable_tools and self.tool_engine:
            return self.tool_engine.get_tool_usage_stats()
        return {}

    def _init_autonomous_features(self):
        """Otonom özellikleri başlatır"""
        try:
            from core.smart_completion import SmartCompletionEngine
            self.completion_engine = SmartCompletionEngine()
        except Exception:
            self.completion_engine = None
            
        try:
            from core.code_quality_analyzer import CodeQualityAnalyzer
            self.quality_analyzer = CodeQualityAnalyzer()
        except Exception:
            self.quality_analyzer = None
            
        try:
            from core.error_predictor import ErrorPredictor
            self.error_predictor = ErrorPredictor()
        except Exception:
            self.error_predictor = None
            
        try:
            from core.intelligent_suggestion_engine import IntelligentSuggestionEngine
            self.suggestion_engine = IntelligentSuggestionEngine()
        except Exception:
            self.suggestion_engine = None

    def auto_complete(self, code: str, cursor_position: int, file_path: str) -> List[str]:
        """Kodu otomatik tamamlar"""
        if not self.completion_engine:
            return []
        
        try:
            suggestions = self.completion_engine.generate_completions(code, cursor_position, file_path)
            return [suggestion.text for suggestion in suggestions if hasattr(suggestion, 'text')]
        except Exception as e:
            logging.error(f"Auto-complete error: {e}")
            return []
    
    def analyze_code(self, code: str, file_path: str) -> Dict[str, Any]:
        """Kodu analiz eder"""
        if not self.quality_analyzer:
            return {"error": "Quality analyzer not available"}
        
        try:
            issues, metrics = self.quality_analyzer.analyze_code_quality(code, file_path)
            return {
                "issues": [issue.__dict__ for issue in issues] if issues else [],
                "metrics": metrics.__dict__ if hasattr(metrics, '__dict__') else metrics
            }
        except Exception as e:
            logging.error(f"Code analysis error: {e}")
            return {"error": str(e)}
    
    def auto_fix_errors(self, code: str, language: str = "python") -> Dict[str, Any]:
        """Hataları otomatik düzeltmeye çalışır"""
        if not self.error_predictor:
            return {"error": "Error predictor not available"}
        
        try:
            # Hataları tahmin et
            errors = self.error_predictor.predict_code_errors(code, language)
            
            # Basit düzeltmeler öner
            fixes = []
            for error in errors:
                if isinstance(error, dict) and "syntax" in str(error).lower():
                    fixes.append({
                        "type": "syntax",
                        "suggestion": "Check for missing parentheses, brackets, or quotes",
                        "line": error.get("line", 0)
                    })
            
            return {
                "errors": errors,
                "fixes": fixes,
                "success": len(fixes) > 0
            }
        except Exception as e:
            logging.error(f"Auto-fix error: {e}")
            return {"error": str(e)}
    
    def intelligent_suggestions(self, code: str, cursor_position: int, file_path: str) -> List[Dict[str, Any]]:
        """Akıllı öneriler üretir"""
        if not self.suggestion_engine:
            return []
        
        try:
            project_path = getattr(getattr(self, 'file_manager', None), 'root_path', None)
            if not project_path:
                normalized_path = os.path.abspath(file_path) if file_path else os.getcwd()
                project_path = os.path.dirname(normalized_path) if os.path.splitext(normalized_path)[1] else normalized_path

            current_file = file_path or "untitled.txt"
            suggestions = self.suggestion_engine.generate_intelligent_suggestions(
                project_path,
                current_file,
                code,
                cursor_position,
            )
            return [suggestion.__dict__.copy() for suggestion in suggestions]
        except Exception as e:
            logging.error(f"Intelligent suggestions error: {e}")
            return []
    
    def smart_refactor(self, code: str, refactor_type: str = "general") -> Dict[str, Any]:
        """Akıllı yeniden düzenleme"""
        try:
            from core.smart_refactoring import apply_smart_refactoring
            from core.refactoring_engine import get_refactoring_suggestions
            
            suggestions = get_refactoring_suggestions(code, "temp.py")
            suggestion = next((item for item in suggestions if item.suggestion_type == refactor_type), None)
            if suggestion is None and suggestions:
                suggestion = suggestions[0]
            if suggestion is None:
                return {
                    "success": False,
                    "refactored_code": code,
                    "type": refactor_type,
                    "errors": ["No refactoring suggestions available"]
                }

            result = apply_smart_refactoring(code, suggestion, "temp.py")
            return {
                "success": result.success,
                "refactored_code": result.refactored_code,
                "type": refactor_type,
                "errors": result.errors,
                "warnings": result.warnings,
            }
        except Exception as e:
            logging.error(f"Smart refactor error: {e}")
            return {"error": str(e)}
    
    def predict_next_action(self, context: Dict[str, Any]) -> List[str]:
        """Sonraki eylemi tahmin eder"""
        try:
            suggestions = []
            
            # Basit tahminler
            if context.get("action") == "create_function":
                suggestions.extend(["add_tests", "add_docstring", "add_type_hints"])
            
            if context.get("file_type") == "python":
                suggestions.extend(["import_optimization", "error_handling"])
            
            return suggestions
        except Exception as e:
            logging.error(f"Predict next action error: {e}")
            return []
    
    def auto_optimize(self, code: str, language: str = "python") -> Dict[str, Any]:
        """Kodu otomatik optimize eder"""
        try:
            # Basit optimizasyonlar
            optimizations = []
            
            # List comprehension detection
            if "for " in code and "append(" in code:
                optimizations.append({
                    "type": "list_comprehension",
                    "suggestion": "Consider using list comprehension for better performance",
                    "impact": "medium"
                })
            
            return {
                "optimizations": optimizations,
                "optimized_code": code,  # Gerçek implementasyonda değişir
                "success": len(optimizations) > 0
            }
        except Exception as e:
            logging.error(f"Auto optimize error: {e}")
            return {"error": str(e)}
    
    def process_autonomous(self, request: str) -> Dict[str, Any]:
        """İsteği otonom olarak işler (basit versiyon)"""
        try:
            # İsteği analiz et
            request_lower = request.lower()
            
            if "create" in request_lower and "function" in request_lower:
                return {
                    "action": "create_function",
                    "result": "def new_function():\n    pass\n",
                    "autonomous": True
                }
            
            elif "analyze" in request_lower:
                return {
                    "action": "analyze_code",
                    "result": "Code analysis completed",
                    "autonomous": True
                }
            
            else:
                # Chat'e yönlendir
                response = self.chat([{"role": "user", "content": request}])
                return {
                    "action": "chat_response",
                    "result": response,
                    "autonomous": False
                }
                
        except Exception as e:
            logging.error(f"Process autonomous error: {e}")
            return {"error": str(e)}
    
    def ask_user_question(self, question: str, options: List[Dict[str, str]], timeout: int = 300) -> Optional[str]:
        """
        Kullanıcıya interaktif soru sorar ve yanıt bekler
        
        Args:
            question: Soru metni
            options: [{'id': '1', 'label': 'Secenek', 'description': 'Aciklama', 'emoji': 'Y'}]
            timeout: Timeout süresi (saniye)
        
        Returns:
            Seçilen option ID veya timeout ise None
        """
        # Setting kontrolü - interaktif seçenekler kapalı mı?
        try:
            settings = get_settings()
            if not getattr(settings, 'interactive_options_enabled', True):
                logging.info("Interactive options disabled in settings, skipping question")
                return None
        except Exception as e:
            logging.warning(f"Could not check interactive_options setting: {e}")
        
        try:
            interactive_mgr = _get_interactive_manager()
            from core.interactive_options import OptionType

            result = interactive_mgr.ask_user(question, options, OptionType.SINGLE, timeout)
            return result
        except Exception as e:
            logging.error(f"Ask user question error: {e}")
            return None
    
    def ask_user_confirm(self, question: str, timeout: int = 300) -> Optional[bool]:
        """
        Kullanıcıdan evet/hayır onayı alır
        
        Args:
            question: Soru metni
            timeout: Timeout süresi (saniye)
        
        Returns:
            True/False veya timeout ise None
        """
        # Setting kontrolü - interaktif seçenekler kapalı mı?
        try:
            settings = get_settings()
            if not getattr(settings, 'interactive_options_enabled', True):
                logging.info("Interactive options disabled in settings, skipping confirm")
                return None
        except Exception as e:
            logging.warning(f"Could not check interactive_options setting: {e}")
        
        try:
            interactive_mgr = _get_interactive_manager()
            from core.interactive_options import OptionType

            options = [
                {'id': 'yes', 'label': 'Evet', 'description': 'Onayla', 'emoji': 'Y'},
                {'id': 'no', 'label': 'Hayir', 'description': 'Reddet', 'emoji': 'N'}
            ]
            result = interactive_mgr.ask_user(question, options, OptionType.CONFIRM, timeout)
            return result == 'yes' if result else None
        except Exception as e:
            logging.error(f"Ask confirm error: {e}")
            return None
    
    def set_interactive_ui_callback(self, callback):
        """Interactive options için UI callback ayarla"""
        try:
            interactive_mgr = _get_interactive_manager()
            interactive_mgr.set_ui_callback(callback)
        except Exception as e:
            logging.error(f"Set interactive callback error: {e}")

    # ==================== BEHAVIOR CONTROL METHODS ====================

    def _get_loop_recovery_message(self) -> str:
        return "[SYSTEM] Repetition detected. Stop repeating the same step and choose a different next action."

    def _format_ai_communication_error(self, error: Exception) -> str:
        text = str(error)
        lower = text.lower()
        if "10054" in lower or "forcibly closed" in lower or isinstance(error, (ConnectionResetError, OSError)):
            return (
                "[SYSTEM] Connection was forcibly closed by remote host (WinError 10054). "
                "During long tasks the proxy/streaming connection may idle out. "
                "Please retry or continue with shorter operation steps."
            )
        return f"[SYSTEM] AI communication failed: {text}"

    def _find_soft_truncation_boundary(self, text: str, soft_limit: int, hard_limit: int) -> int:
        """Prefer clipping at natural boundaries instead of cutting mid-token."""
        if not text:
            return 0

        window_start = max(0, int(soft_limit or 0))
        window_end = min(len(text), max(window_start, int(hard_limit or 0)))
        if window_end <= window_start:
            return window_end

        for index in range(window_end - 1, window_start - 1, -1):
            if text[index] in "\n\r.!?;>}])":
                return index + 1

        for index in range(window_end - 1, window_start - 1, -1):
            if text[index].isspace():
                return index

        return window_end
    
    def _enforce_response_limits(self, response: str) -> str:
        """Prefer soft clipping at natural boundaries over hard mid-token cuts."""
        if len(response) > self.max_response_chars:
            logging.warning(f"[BEHAVIOR] Response exceeded {self.max_response_chars} chars, applying soft clip...")
            soft_limit = max(1, int(self.max_response_chars))
            headroom = max(200, soft_limit // 5)
            hard_limit = min(len(response), soft_limit + headroom)
            boundary = self._find_soft_truncation_boundary(response, soft_limit, hard_limit)
            if boundary >= len(response):
                return response
            truncated = response[:max(boundary, soft_limit)].rstrip()
            summary = "\n\n[SYSTEM: Output clipped after a natural boundary because it exceeded the runtime response limit. Continue only if more work remains.]"
            return truncated + summary
        return response
    
    def _enforce_thought_limit(self, response: str) -> str:
        """Soft-limit overly long thought blocks without chopping near-limit content."""
        import re
        
        # Find all <thought> blocks
        pattern = r'<thought>(.*?)</thought>'
        matches = list(re.finditer(pattern, response, re.DOTALL))
        
        modified = response
        for match in reversed(matches):  # Reverse to preserve indices
            thought_content = match.group(1)
            if len(thought_content) > self.max_thought_chars:
                thought_limit = max(1, int(self.max_thought_chars))
                hard_limit = min(len(thought_content), thought_limit + max(40, thought_limit // 2))
                boundary = self._find_soft_truncation_boundary(thought_content, thought_limit, hard_limit)
                if boundary >= len(thought_content):
                    continue

                # Truncate thought and add ellipsis
                new_thought = thought_content[:max(boundary, thought_limit)].rstrip()
                if boundary < len(thought_content):
                    new_thought += "..."
                # Replace in response
                new_thought_tag = f'<thought>{new_thought}</thought>'
                modified = modified[:match.start()] + new_thought_tag + modified[match.end():]
                logging.info(f"[BEHAVIOR] Thought truncated from {len(thought_content)} to {len(new_thought)} chars")
        
        return modified
    
    # NOTE: detect_loop() is defined once (near line 2779) with the advanced
    # multi-algorithm version (70% similarity, cyclic pattern, etc.).
    # The duplicate weak version that was here has been removed.
    
    def reset_response_history(self):
        """Reset response history for loop detection"""
        with self._response_history_lock:
            self.response_history = []
            self._loop_fingerprint_history = []
        logging.info("[BEHAVIOR] Response history reset")

    def shutdown_executor(self) -> None:
        """Gracefully shutdown the ThreadPoolExecutor to prevent hanging threads."""
        try:
            self.executor.shutdown(wait=True, cancel_futures=True)
            logging.info("[AIEngine] ThreadPoolExecutor shut down.")
        except Exception as e:
            logging.debug(f"[AIEngine] Executor shutdown error (non-critical): {e}")
