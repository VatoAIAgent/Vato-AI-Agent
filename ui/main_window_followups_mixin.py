from __future__ import annotations

import logging
import os
import re
import threading
import time
from typing import Any
from collections.abc import Callable

from core.continuation_utils import extract_all_tasks_completed_message, extract_incomplete_tool_call
from utils.thread_safe_collections import get_lock_or_nullcontext
from core.file_write_audit import log_write_file_result
from core.orchestration_policy import (
    classify_followup_prompt,
    describe_continuation_reason,
    get_followup_allowed_target_files,
    get_repair_working_set_files,
    get_request_spec_shared_files,
    is_followup_file_in_allowed_scope,
)
from ui.completion_turn_state import CompletionTurnState
from core.request_manager import (
    command_looks_like_verification,
    should_auto_trigger_repair_followup,
    should_block_continuation_on_passed_verification,
)
from ui.orchestration_runtime_state import (
    add_accepted_no_change_task_completions,
    FollowupState,
    ensure_followup_state,
    ensure_turn_runtime_state,
    ensure_validation_repair_state,
    increment_validation_read_block_recovery_attempts,
    increment_validation_read_only_turns,
    reset_validation_read_state,
    set_verification_state,
    set_validation_read_block_reason,
    sync_followup_state,
    sync_validation_repair_state,
)

# Fallback lock for pyright type inference in getattr defaults
_NULL_LOCK = threading.Lock()


class MainWindowFollowupsMixin:
    """Followup, carried-read memory, and continuation helpers for MainWindow."""

    def _build_exact_relative_path_guidance(self: Any) -> str:
        return (
            "\nFILE TARGETING DISCIPLINE:\n"
            "- When targeting files, use exact relative paths whenever possible (e.g., site/header.php).\n"
            "- Especially for READ_FILE, WRITE_FILE, and SEARCH_REPLACE, prefer exact paths over bare basenames; if a TARGET FILE is given, use that exact path verbatim.\n"
            "- If the target is unclear, use LIST_FILES to discover the directory contents, then READ_FILE the specific file you need. Avoid TERMINAL discovery loops.\n"
            "- Skip backup/copy/old artifact paths unless the user explicitly requests that exact path.\n"
        )

    def _build_task_followup_prompt(self: Any, intro: str, extra_guidance: str = "") -> str:
        followup_policy = classify_followup_prompt(intro)
        reason_guidance = describe_continuation_reason(followup_policy.continuation_reason)
        reason_block = ""
        if followup_policy.is_system_followup and followup_policy.continuation_reason:
            reason_block = (
                "\nCONTINUATION REASON:\n"
                f"- Key: {followup_policy.continuation_reason}\n"
                f"- Guidance: {reason_guidance}\n"
            )
        path_guidance = self._build_exact_relative_path_guidance()
        if getattr(self, '_is_orchestration_blocking_disabled', lambda: False)():
            next_task = self._get_next_incomplete_task_info(skip_effectively_ready=True)
            request_info = ""
            original_request = self._get_original_request_context()
            if original_request:
                request_info = f"\n\nORIGINAL USER REQUEST:\n{original_request}\n"

            target_info = ""
            if next_task:
                target_info = f"\nCURRENT TASK: {next_task.get('content', '')}\n"
                target_file = str(next_task.get('file_path') or '').strip()
                if target_file:
                    target_info += f"TARGET FILE: {target_file}\n"

            guidance_block = f"\n{extra_guidance}\n" if str(extra_guidance or '').strip() else "\n"
            return (
                f"{intro}\n"
                f"{request_info}"
                f"{target_info}"
                f"{reason_block}"
                f"{guidance_block}"
                f"{path_guidance}"
                "EXPERIMENTAL UNBLOCKED MODE: Continue from the current state and take the next necessary action.\n"
            )

        progress_info = self._get_task_progress_info()
        next_task = self._get_next_incomplete_task_info(skip_effectively_ready=True)
        written_files = sorted(getattr(self, '_task_written_files', set()))
        phase_guidance = self._build_multi_page_phase_guidance()
        written_info = ""
        if written_files:
            written_info = (
                "\n\n⚠️ FILES ALREADY WRITTEN (skip completed files; use SEARCH_REPLACE if needed): "
                + ", ".join(written_files)
            )

        # 🆕 Recent SEARCH_REPLACE state so the AI knows what was already applied
        _sr_state_info = ""
        _registry = getattr(self, '_applied_search_replace_registry', None) or {}
        _current_turn = int(getattr(self, '_orchestration_turn_index', 0) or 0)
        if _registry:
            _recent_srs = [
                f"{k[0]}: '{k[1]}' → '{k[2]}' (turn {v})"
                for k, v in _registry.items()
                if (_current_turn - v) <= 3
            ]
            if _recent_srs:
                _sr_state_info = (
                    "\n\n📋 RECENT SEARCH_REPLACE ALREADY APPLIED (skip repeating these):\n"
                    + "\n".join(f"  - {item}" for item in _recent_srs)
                )

        request_info = ""
        original_request = self._get_original_request_context()
        with get_lock_or_nullcontext(self, '_followup_counters_lock'):
            _cf = getattr(self, '_consecutive_followups', 0)
        if original_request and _cf <= 2:
            request_info = f"\n\n🎯 ORIGINAL USER REQUEST (follow this exactly):\n{original_request}\n"
        constraint_info = self._build_request_constraint_hints()
        blocked_write_info = self._build_blocked_write_recovery_hint()

        target_info = ""
        target_file = ""
        required_tool = ""
        if next_task:
            target_file = next_task.get('file_path', '')
            discovery_pattern = self._build_discovery_keyword_pattern(next_task.get('content', ''))
            task_text = str(next_task.get('content') or '')
            task_text_folded = task_text.translate(str.maketrans({
                'ç': 'c', 'Ç': 'c',
                'ğ': 'g', 'Ğ': 'g',
                'ı': 'i', 'İ': 'i',
                'ö': 'o', 'Ö': 'o',
                'ş': 's', 'Ş': 's',
                'ü': 'u', 'Ü': 'u',
            })).lower()

            from core.i18n_task_keywords import detect_task_language, task_text_matches_category

            required_tool = ""
            # Use original task text for language detection so Turkish unicode chars
            # earn the tr bonus; use folded text for regex keyword matching so
            # word-boundary patterns (e.g. icerigini) align correctly.
            lang = detect_task_language(task_text)
            create_like_task = task_text_matches_category(task_text_folded, lang, "create")
            edit_like_task = task_text_matches_category(task_text_folded, lang, "edit")
            read_like_task = task_text_matches_category(task_text_folded, lang, "read")
            verify_like_task = task_text_matches_category(task_text_folded, lang, "verify")
            terminal_like_task = task_text_matches_category(task_text_folded, lang, "terminal")

            # Explicit read/verify keywords ALWAYS win (READ_FILE) even if edit/create also present.
            # Ambiguous verify keywords (kontrol/incele/analiz) only count as READ_FILE
            # when no edit/create verb is present, matching legacy behavior.
            if read_like_task or verify_like_task:
                # Any explicit read/verify keyword wins over edit/create
                required_tool = "READ_FILE"
            elif terminal_like_task:
                required_tool = "TERMINAL"
            else:
                if create_like_task and not next_task.get('exists'):
                    required_tool = "WRITE_FILE"
                elif edit_like_task:
                    required_tool = "SEARCH_REPLACE" if next_task.get('exists') else "WRITE_FILE"

            if target_file:
                operation = required_tool or ("SEARCH_REPLACE" if next_task.get('exists') else "WRITE_FILE")
                existence = "EXISTS" if next_task.get('exists') else "MISSING"
                target_info = (
                    f"\n🎯 CURRENT TARGET TASK: #{next_task.get('index')} — {next_task.get('content')}\n"
                    f"🎯 TARGET FILE: {target_file} ({existence} on disk)\n"
                    f"🎯 REQUIRED TOOL: {operation}\n"
                )
                # Phase 2.1: dependency graph advisory for multi-file refactor awareness
                try:
                    graph = getattr(self, '_dependency_graph', None)
                    if graph is not None:
                        affected = graph.get_affected_files(target_file, depth=2)
                        # Exclude the target file itself and files outside the workspace
                        affected = {f for f in affected if f != target_file and os.path.exists(f)}
                        if affected:
                            affected_sorted = sorted(affected)[:8]
                            target_info += (
                                "🎯 AFFECTED FILES (detected by dependency graph):\n"
                                + "".join(f"  - {af}\n" for af in affected_sorted)
                            )
                except Exception as dep_err:
                    logging.debug("[dependency_graph] followup enrichment skipped: %s", dep_err)
            else:
                target_info = f"\n🎯 CURRENT TARGET TASK: #{next_task.get('index')} — {next_task.get('content')}\n"
                if discovery_pattern:
                    target_info += f"🎯 DISCOVERY KEYWORDS: {discovery_pattern}\n"
                if required_tool:
                    target_info += f"🎯 REQUIRED TOOL: {required_tool}\n"

        # Phase 4.4: if the task is read/verify and the file was already read,
        # explicitly discourage redundant READ_FILE / TERMINAL usage.
        if next_task and target_file and required_tool in ("READ_FILE", "TERMINAL"):
            _norm_target = str(target_file).strip().lower().replace("\\", "/")
            _already_seen = False
            try:
                _cached_reads = self.ai_engine.get_read_files()
                for _cr in _cached_reads:
                    if str(_cr).strip().lower().replace("\\", "/") == _norm_target:
                        _already_seen = True
                        break
            except Exception:
                pass
            if not _already_seen:
                _last_reads = getattr(self, '_last_read_turn_by_file', {}) or {}
                for _lr in _last_reads:
                    if str(_lr).strip().lower().replace("\\", "/") == _norm_target:
                        _already_seen = True
                        break
            if _already_seen:
                target_info += (
                    "📝 NOTE: This file was already read in a previous turn. "
                    "Use the content already visible in chat history instead of READ_FILE or TERMINAL to perform your analysis/verification.\n"
                )

        extra_section = f"{extra_guidance}\n" if str(extra_guidance or '').strip() else ""

        # Phase 5: inject adaptive prompt adjustments based on recent turn quality
        adaptive_section = ""
        try:
            ao = getattr(self, '_adaptive_orchestrator', None)
            if ao is not None:
                adj_text = ao.get_adjustment_text()
                if adj_text:
                    adaptive_section = f"\n🧠 ADAPTIVE GUIDANCE (based on recent performance):\n{adj_text}\n"
        except Exception as ao_err:
            logging.debug(f"[adaptive_orchestrator] followup injection failed: {ao_err}")

        if next_task:
            try:
                from core.request_manager import task_text_indicates_verification
                if task_text_indicates_verification(next_task.get('content', '')):
                    target_info += (
                        "🔴 VERIFICATION TASK — MANDATORY RULE: After you observe the verification result "
                        "(terminal output, file content, or read result), you MUST immediately emit "
                        "<TASK_COMPLETED index=N>exact_task_text</TASK_COMPLETED> for THIS task. "
                        "Emit the completion tag immediately after the result, then proceed to the next task.\n"
                    )
            except Exception:
                pass

        return (
            f"{intro}\n"
            f"{progress_info}"
            f"{written_info}"
            f"{_sr_state_info}"
            f"{request_info}"
            f"{constraint_info}"
            f"{reason_block}"
            f"{path_guidance}"
            f"{blocked_write_info}"
            f"{phase_guidance}"
            f"{target_info}"
            f"{extra_section}"
            f"{adaptive_section}"
            "FOLLOWUP FOCUS:\n"
            "- Continue with the active TODO plan; fold newly discovered required files or blockers into the current task instead of restarting with a fresh TODO_LIST.\n"
            "- Focus on the next incomplete task; skip completed files and the old plan.\n"
            "- If the target file is clear, use it; change strategy instead of blindly repeating the same attempt.\n"
            "- If the target file does NOT exist on disk → WRITE_FILE; if it exists → apply the required update directly.\n"
            "- Only write <ALL_TASKS_COMPLETED> if truly done; if you run out of space, continue.\n"
            "- After each task is done, emit <TASK_COMPLETED index=N>exact_task_text</TASK_COMPLETED>.\n"
        )

    def _get_orchestration_mode_label(self: Any) -> str:
        if self._is_placeholder_execution_guard_active():
            return 'placeholder_fill'
        if self._is_validation_repair_followup_active():
            return 'repair'
        return str(getattr(self, '_current_orchestration_mode', 'build') or 'build')

    def _process_terminal_commands(self: Any, terminal_commands: list[str]) -> list[str]:
        logging.info("[atomic] TERMINAL COMMANDS: %d commands to execute", len(terminal_commands))

        from core.settings_manager import settings_manager

        executed_commands: list[str] = []
        for cmd in terminal_commands:
            try:
                if command_looks_like_verification(cmd):
                    verification_state = set_verification_state(
                        self,
                        status='running',
                        command=cmd,
                        generation=int(getattr(self, '_file_change_generation', 0) or 0),
                    )
                    logging.info(
                        "[atomic] Verification command queued for generation %s: %s",
                        verification_state.verification_generation,
                        cmd[:120],
                    )
                    # Phase 3.2: register with repair engine
                    try:
                        engine = getattr(self, '_validation_repair_engine', None)
                        if engine is not None:
                            engine.on_verification_queued(cmd, 0)
                    except Exception as engine_err:
                        logging.debug("[validation_repair] on_verification_queued failed: %s", engine_err)
            except (AttributeError, TypeError, ValueError) as verification_err:
                logging.info("[atomic] Verification command detection skipped: %s", verification_err)

            # 🆕 Already-finalized guard: if this exact command was executed before and
            # its TERMINAL_RESULT is already in chat history, skip re-execution.
            try:
                finalized = getattr(self, '_terminal_finalized_commands', None) or set()
                _norm_raw = getattr(self, '_normalize_terminal_command_for_loop', None)
                if _norm_raw is None:
                    def _norm_func(c):
                        return ' '.join(str(c or '').strip().lower().split())
                else:
                    _norm_func = _norm_raw
                normalized_cmd = _norm_func(cmd)
                if any(_norm_func(f) == normalized_cmd for f in finalized):
                    logging.info("[atomic] Terminal command already finalized, skipping: %s", cmd[:120])
                    self._append_storage_chat_message(
                        "system",
                        "[TERMINAL_RESULT already available]: This command was already executed and its result is in chat history. "
                        "Use the existing result to proceed. Do NOT run the same command again."
                    )
                    continue
            except Exception:
                pass

            # 🆕 Semantic intent dedup: if a command reading the same file set was
            # executed recently (even with different syntax), block it immediately.
            # 🔥 Verification commands are EXEMPT — they often re-read the same files
            # across different phases to validate state changes.
            try:
                if not command_looks_like_verification(cmd):
                    _extract_fp = getattr(self, '_extract_terminal_file_set_fingerprint', None)
                    if _extract_fp is not None:
                        intent_fp = _extract_fp(cmd)
                        if intent_fp:
                            recent_fp = getattr(self, '_recent_terminal_intent_fingerprints', []) or []
                            if any(fp == intent_fp for fp in recent_fp):
                                logging.info(
                                    "[atomic] Semantic duplicate terminal intent blocked: %s (fingerprint=%s)",
                                    cmd[:120], intent_fp,
                                )
                                self._append_storage_chat_message(
                                    "system",
                                    "[TERMINAL blocked]: A terminal command reading the same files was already executed recently. "
                                    "Do NOT run another similar terminal command. "
                                    "Your next action must be: READ_FILE one modified file to verify its content, then emit <TASK_COMPLETED>."
                                )
                                continue
            except Exception:
                pass

            try:
                if not settings_manager.get_setting("enable_terminal_commands", True):
                    self.after(0, lambda c=cmd: self._update_chat(f"❌ Terminal commands are disabled in settings: {c}\n", "error"))
                    continue
            except Exception:
                pass

            try:
                is_python_c = cmd.strip().startswith('python') and ' -c ' in cmd
                if self.terminal_controller.is_dangerous_command(cmd) and not is_python_c:
                    self.after(0, lambda c=cmd: self._update_chat(f"❌ Blocked dangerous terminal command: {c}\n", "error"))
                    continue
            except Exception:
                pass

            try:
                require_approval = bool(settings_manager.get_setting("terminal_command_approval_required", False))
            except Exception:
                require_approval = False

            if require_approval:
                try:
                    self.ai_engine.add_pending_command(cmd, approval_callback=self._on_terminal_command_approved)
                except Exception:
                    pass

                try:
                    self.after(0, lambda c=cmd: self._update_chat(f"⚠️ Terminal command pending approval: {c}\n", "system"))
                    self.after(0, lambda c=cmd: self.terminal_controller.show_command_approval(c))
                except Exception:
                    pass
            else:
                try:
                    self._last_terminal_command_execution_blocked = False
                    self._on_terminal_command_approved(cmd)
                except Exception:
                    pass
                if not getattr(self, '_last_terminal_command_execution_blocked', False):
                    executed_commands.append(cmd)
                    self._gap4_actual_changes = getattr(self, '_gap4_actual_changes', 0) + 1
                    self._bump_turn_quality_metric('actual_changes')

        return executed_commands

    def _handle_terminal_only_followup(
        self: Any,
        *,
        terminal_commands: list[str],
        all_files: dict[str, str],
        search_replace_ops: list[dict[str, str]],
        read_files: list[dict[str, Any]],
        todo_lists: list[str],
        completion_message: str | None,
    ) -> None:
        todo_seed_followup_ok = False
        has_accepted_todos = False
        if todo_lists:
            todo_widget = self._get_active_todo_widget()
            if todo_widget and getattr(todo_widget, 'current_list', None):
                has_accepted_todos = True
                tasks = list(todo_widget.current_list.get('items', []) or [])
                todo_seed_followup_ok = bool(tasks) and any(
                    not (task.get('completed', False) if isinstance(task, dict) else False)
                    for task in tasks
                )
        # If todo_lists were parsed but all rejected by state machine gating
        # (none accepted into the widget), they should not block terminal-only
        # followup scheduling. Use has_accepted_todos to detect rejection.
        terminal_only_turn = (
            bool(terminal_commands)
            and not all_files
            and not search_replace_ops
            and not read_files
            and (not todo_lists or not has_accepted_todos or todo_seed_followup_ok)
            and completion_message is None
        )
        if not terminal_only_turn or not self._should_auto_continue_after_terminal_only_step():
            return

        terminal_recovery_prompt = self._build_task_followup_prompt(
            "Terminal command executed. Continue.",
            "After invoking TERMINAL, stop responding. Do NOT predict, simulate, or invent terminal output. [TERMINAL_RESULT] is a system-generated artifact — the system injects it automatically. NEVER generate [TERMINAL_RESULT] yourself; it will be ignored and is considered an invalid response. ABSOLUTELY DO NOT send <TASK_COMPLETED> or <ALL_TASKS_COMPLETED> until the system has injected [TERMINAL_RESULT] into chat history. If the result is not yet visible, WAIT — do nothing else. Once [TERMINAL_RESULT] appears, use it as evidence. Use the existing [TERMINAL_RESULT] in chat history. Skip rerunning the same TERMINAL command just to view the same output again. If an exact file path is now known or a report file was created, use READ_FILE on that path instead of terminal Get-Content. Only run another TERMINAL command if you need materially different information."
        )
        self._queue_terminal_followup(
            terminal_recovery_prompt,
            "terminal_only_followup",
            commands=list(terminal_commands),
        )
        if not getattr(self, '_is_orchestration_blocking_disabled', lambda: False)():
            self.after(0, lambda: self._update_chat(
                "ℹ️ Terminal-only step completed, waiting for output. DO NOT send <TASK_COMPLETED> or <ALL_TASKS_COMPLETED> until [TERMINAL_RESULT] appears in chat history.\n",
                "system",
            ))

        try:
            if not (getattr(self, '_terminal_output_command_order', None) or []):
                self._flush_pending_terminal_followup(reason="no_active_command")
        except Exception:
            pass

    def _prepare_validation_followup_read_requests(
        self: Any,
        read_files: list[dict[str, Any]],
    ) -> tuple[list[dict[str, Any]], bool, int]:
        validation_followup_active = self._is_validation_repair_followup_active()
        requested_read_count = len(read_files)
        prepared_requests = list(read_files or [])

        if prepared_requests and validation_followup_active:
            allowed_requests = []
            for request in prepared_requests:
                prepared, allowed = self._prepare_followup_read_request(request)
                if allowed:
                    allowed_requests.append(prepared)
                else:
                    reason = str(ensure_validation_repair_state(self).last_read_block_reason or '')
                    if reason:
                        self.after(0, lambda r=reason: self._update_chat(f"{r}\n", "warning"))
            prepared_requests = allowed_requests

        return prepared_requests, validation_followup_active, requested_read_count

    def _handle_validation_blocked_read_followup(
        self: Any,
        *,
        validation_followup_active: bool,
        requested_read_count: int,
        read_files: list[dict[str, Any]],
        all_files: dict[str, str],
        search_replace_ops: list[dict[str, str]],
        terminal_commands: list[str],
    ) -> None:
        if not (
            validation_followup_active
            and requested_read_count > 0
            and not read_files
            and not all_files
            and not search_replace_ops
            and not terminal_commands
        ):
            return

        should_stop_validation_noop, validation_noop_reason = self._should_stop_validation_noop_followup()
        if should_stop_validation_noop:
            self.after(0, lambda m=validation_noop_reason: self._update_chat(f"⛔ {m}\n", "warning"))
            self._continuation_stop_requested = True
            self.after(0, lambda: self._enable_chat_input())
            return

        increment_validation_read_block_recovery_attempts(self)
        validation_state = ensure_validation_repair_state(self)
        rewrite_target = str(validation_state.rewrite_target or '').strip().lower()
        block_reason = str(validation_state.last_read_block_reason or '')
        if rewrite_target and self._is_active_validation_rewrite_target(rewrite_target):
            recovery_prompt = self._build_validation_single_file_rewrite_prompt(
                rewrite_target,
                block_reason
                or "READ_FILE blocked — use WRITE_FILE to rewrite the file."
            )
        else:
            recovery_prompt = self._build_validation_read_block_recovery_prompt(
                block_reason
                or "⛔ READ_FILE is now disabled. File contents have already been seen; now only fix the blockers."
            )

        self._start_continuation_thread(
            lambda p=recovery_prompt: self._ai_chat_task(p),
            "validation_read_block_recovery",
        )

    def _execute_read_requests(
        self: Any,
        read_files: list[dict[str, Any]],
    ) -> list[tuple[dict[str, Any], str, str, Any, Any, int]]:
        from core.settings_manager import get_model_context_length, settings_manager

        read_results: list[tuple[dict[str, Any], str, str, Any, Any, int]] = []
        for request in read_files:
            display_path = request.get('file_path', '')
            request = self._normalize_read_request(request)
            requested_path = request.get('file_path', '')
            request['requested_file_path'] = requested_path
            request['display_file_path'] = display_path
            path, path_block_reason = self._resolve_operation_file_path(requested_path, "READ_FILE")
            if path_block_reason:
                self._record_blocked_read_request(requested_path, path_block_reason)
                continue
            if path:
                request['file_path'] = path
            if not path:
                continue
            if self.ai_engine.is_failed_read(path):
                logging.info(f"[READ_FILE] Skipping {path} - already known to not exist")
                read_results.append((request, "", f"[SKIPPED: File does not exist] {path}", None, None, 0))
                continue

            content = None
            try:
                content = self.file_manager.read_file(path)
            except Exception:
                content = None

            # Race-condition guard: if this file was written this turn (WRITE_FILE or TERMINAL),
            # it may not be flushed to disk yet. Retry briefly before giving up.
            if content is None:
                written_this_turn = path in getattr(self, '_task_written_files', set())
                if written_this_turn:
                    import time as _time
                    for _attempt in range(3):
                        _time.sleep(0.3)
                        try:
                            content = self.file_manager.read_file(path)
                        except Exception:
                            content = None
                        if content is not None:
                            logging.info("[READ_FILE] Race-condition retry succeeded for %s on attempt %d", path, _attempt + 1)
                            break

            if content is None:
                self.ai_engine.add_failed_read(path)
                read_results.append((request, "", f"[FILE_NOT_FOUND] {path}", None, None, 0))
                msg = {
                    'id': len(self.chat_messages),
                    'role': 'system',
                    'content': f"[SYSTEM]: File '{path}' does not exist.",
                    'timestamp': time.time(),
                    'is_tool_output': True,
                }
                self.chat_messages.append(msg)
                continue

            try:
                ext = os.path.splitext(path)[1].lstrip(".").lower()
            except Exception:
                ext = ""
            try:
                current_model = self.model_var.get()
            except Exception:
                current_model = getattr(self.ai_engine, "model_name", "") or ""
            effective_model = self._resolve_effective_model_name(current_model)
            ctx_tokens = get_model_context_length(effective_model, default=settings_manager.get_setting("ai_context_length", 16000))
            max_chars = max(15000, min(80000, int(ctx_tokens * 3)))
            text, actual_start, actual_end, total_lines = self._slice_read_content(
                content,
                request.get('start_line'),
                request.get('end_line'),
            )
            if len(text) > max_chars:
                head = text[:max_chars // 2]
                tail = text[-max_chars // 2:]
                text = head + "\n... [mid-section truncated] ...\n" + tail

            read_results.append((request, ext, text, actual_start, actual_end, total_lines))
            try:
                self.ai_engine.add_read_file(path)
            except Exception:
                pass
            self._bump_turn_quality_metric('read_operations')
            display_path = request.get('display_file_path', path)
            if actual_start and actual_end:
                read_label = f"{display_path}:{actual_start}-{actual_end}"
            else:
                read_label = display_path
            if not getattr(self, '_is_orchestration_blocking_disabled', lambda: False)():
                if actual_start and actual_end:
                    self.after(0, lambda p=read_label, s=actual_start, e=actual_end, t=total_lines: self._update_chat(
                        f"📖 Read: {p} (lines {s}-{e}/{t})\n", "system"
                    ))
                else:
                    self.after(0, lambda p=read_label: self._update_chat(f"📖 Read: {p}\n", "system"))

        return read_results

    def _integrate_read_results(
        self: Any,
        read_results: list[tuple[dict[str, Any], str, str, Any, Any, int]],
        *,
        validation_followup_active: bool,
    ) -> None:
        if validation_followup_active:
            if getattr(self, '_gap4_actual_changes', 0) > 0:
                reset_validation_read_state(self)
            elif read_results:
                increment_validation_read_only_turns(self)

        if not read_results:
            return

        successful_read_paths: set[str] = set()
        read_result_lines: list[str] = []
        for (request, ext, text, actual_start, actual_end, total_lines) in read_results:
            path = request.get('file_path', '')
            read_label = self._format_read_request_label(request, actual_start, actual_end)
            range_header = ""
            if actual_start and actual_end:
                range_header = f"[Requested lines {actual_start}-{actual_end} of {total_lines}]\n"
            if path:
                self._read_files_this_turn.add(str(path))
                self._remember_read_turn_for_file(path, actual_start, actual_end, total_lines)
                self._remember_exact_path_alias(request.get('requested_file_path', ''), path)
                try:
                    text_preview = str(text or "")
                    if not text_preview.startswith("[FILE_NOT_FOUND]") and not text_preview.startswith("[SKIPPED:"):
                        successful_read_paths.add(str(path))
                except Exception:
                    pass
            read_result_lines.append(
                f"[READ_FILE_RESULT] {read_label}\n{range_header}```{ext}\n{text}\n```"
            )

        if read_result_lines:
            combined_content = "\n\n".join(read_result_lines)
            msg = {
                'id': len(self.chat_messages),
                'role': 'system',
                'content': combined_content,
                'timestamp': time.time(),
                'is_tool_output': True,
            }
            self.chat_messages.append(msg)

        if successful_read_paths:
            for _srp in successful_read_paths:
                try:
                    self.ai_engine.add_read_file(_srp)
                except Exception:
                    pass
                # Phase 7: read-back counts as verification for written artifacts
                try:
                    ledger = getattr(self, '_artifact_ledger', None)
                    if ledger is not None:
                        ledger.record_read(_srp)
                except Exception as ledger_err:
                    logging.debug(f"[artifact_ledger] record_read error: {ledger_err}")
            try:
                auto_complete = getattr(self, "_auto_complete_todo_tasks_from_read_files", None)
                if callable(auto_complete):
                    auto_complete(set(successful_read_paths))
            except Exception:
                pass
            # Persist read file discoveries to AgentMemory
            try:
                mem = getattr(self, '_get_agent_memory', lambda: None)()
                if mem is not None:
                    for _path in successful_read_paths:
                        mem.remember(
                            file=_path,
                            symbol="",
                            description="File read by agent",
                        )
                    logging.debug(f"[agent_memory] Remembered {len(successful_read_paths)} read files")
            except Exception as mem_err:
                logging.debug(f"[agent_memory] READ_FILE remember error: {mem_err}")

        read_request_list = [request for (request, _, _, _, _, _) in read_results]
        read_signature = self._build_read_loop_signature(read_request_list)
        current_read_ranges = [
            normalized_entry
            for normalized_entry in (
                self._normalize_read_memory_entry(
                    request.get('file_path', ''),
                    start_line=actual_start,
                    end_line=actual_end,
                    total_lines=total_lines,
                )
                for (request, _ext, _text, actual_start, actual_end, total_lines) in read_results
            )
            if normalized_entry
        ]
        current_read_files = tuple(sorted({
            normalized_path
            for normalized_path in (
                self._normalize_request_file_key(request.get('file_path', ''))
                for request in read_request_list
            )
            if normalized_path
        }))
        recent_read_history: list = []
        with get_lock_or_nullcontext(self, '_read_history_lock'):
            recent_read_history = list(getattr(self, '_recent_read_history', []) or [])
            recent_read_files = list(getattr(self, '_recent_read_files', []) or [])
            recent_read_files.append(current_read_files)
            if len(recent_read_files) > 4:
                recent_read_files = recent_read_files[-4:]
            self._recent_read_files = recent_read_files
            recent_read_ranges = list(getattr(self, '_recent_read_ranges', []) or [])
            recent_read_ranges.append(tuple(dict(entry) for entry in current_read_ranges))
            if len(recent_read_ranges) > 4:
                recent_read_ranges = recent_read_ranges[-4:]
            self._recent_read_ranges = recent_read_ranges

            recent_read_history.append(read_signature)
            if len(recent_read_history) > 3:
                recent_read_history = recent_read_history[-3:]
            self._recent_read_history = recent_read_history

            # Cross-turn debug accumulator
            debug_rh = list(getattr(self, '_debug_read_history', []) or [])
            debug_rh.append((read_signature, current_read_files))
            if len(debug_rh) > 50:
                debug_rh = debug_rh[-50:]
            self._debug_read_history = debug_rh

            is_loop = (
                len(recent_read_history) >= 3
                and len(set(recent_read_history[-3:])) == 1
                and len(read_request_list) > 0
            )

        if is_loop:
            loop_labels = [self._format_read_request_label(self._normalize_read_request(r)) for r in read_request_list]
            with get_lock_or_nullcontext(self, '_read_history_lock'):
                self._recent_read_files = []
                self._recent_read_ranges = []
                self._recent_read_history = []
            if self._is_system_followup_active() and not self._is_validation_repair_followup_active():
                self.after(0, lambda: self._update_chat(
                    "[System] READ_FILE loop detected. Switching to focused recovery mode instead of re-reading the same files.\n", "system"
                ))
                self._schedule_read_loop_file_discovery_followup(loop_labels)
            else:
                self.after(0, lambda: self._update_chat(
                    "[System] READ_FILE loop detected. Same files read 3 times without intervening edits. Stopping auto-continuation.\n", "system"
                ))
                self.after(0, lambda: self._enable_chat_input())
            return

        carried_read_files = [
            request.get('file_path', '')
            for (request, _ext, text, _actual_start, _actual_end, _total_lines) in read_results
            if request.get('file_path', '') and isinstance(text, str) and not text.startswith("[FILE_NOT_FOUND]")
        ]
        self._set_followup_carried_read_ranges(current_read_ranges)
        self._set_followup_carried_read_files(carried_read_files)
        post_read_prompt = self._build_post_read_followup_prompt(read_results)
        self._start_continuation_thread(
            lambda p=post_read_prompt: self._ai_chat_task(p),
            "read_file_followup",
        )

    def _reset_validation_read_followup_progress(self: Any, validation_followup_active: bool) -> None:
        if not validation_followup_active:
            return
        if getattr(self, '_gap4_actual_changes', 0) <= 0:
            return

        with get_lock_or_nullcontext(self, '_followup_counters_lock'):
            self._consecutive_followups = max(
                0,
                getattr(self, '_consecutive_followups', 0) - getattr(self, '_gap4_actual_changes', 0) * 3,
            )
        reset_validation_read_state(self)

    def _handle_verification_driven_followup(self: Any, full_response: str) -> None:
        if getattr(self, '_continuation_spawned', False):
            return

        try:
            intent_state = getattr(self, '_last_detected_intent', {}) or {}
            turn_state = ensure_turn_runtime_state(self)
            v_status = str(turn_state.verification_status or '').strip().lower()
            v_gen = int(turn_state.verification_generation or 0)
            with get_lock_or_nullcontext(self, '_file_change_generation_lock'):
                f_gen = int(getattr(self, '_file_change_generation', 0) or 0)
        except (AttributeError, TypeError, ValueError) as state_err:
            logging.info("[atomic] Verification followup state unavailable: %s", state_err)
            return

        patched_intent = dict(intent_state) if intent_state else {}
        if v_status == 'failed':
            secondaries = list(patched_intent.get('secondary_intents', []))
            if 'debug_fix' not in {str(i).strip().lower() for i in secondaries}:
                secondaries.append('debug_fix')
                patched_intent['secondary_intents'] = secondaries
                self._last_detected_intent = patched_intent
                logging.info("[atomic] Auto-added debug_fix secondary intent after verification failure")

        if should_auto_trigger_repair_followup(patched_intent, v_status, v_gen, f_gen):
            logging.info("[atomic] Verification failed -> auto-triggering repair followup (Intent Phase 4)")
            self._schedule_verification_failed_repair_followup(full_response)
            self._continuation_spawned = True
        elif should_block_continuation_on_passed_verification(intent_state, v_status, v_gen, f_gen):
            logging.info("[atomic] Verification passed -> blocking unnecessary continuation (Intent Phase 4)")
            self._continuation_spawned = True

    def _run_post_operation_followup_schedulers(self: Any, full_response: str) -> None:
        if not getattr(self, '_continuation_spawned', False):
            try:
                if not getattr(self, '_todo_seed_followup_scheduled', False):
                    todo_updated = bool(getattr(self, '_todo_list_updated_this_turn', False))
                    if not todo_updated:
                        todo_updated = bool(re.search(r'<TODO_LIST>.*?</TODO_LIST>', str(full_response or ''), re.DOTALL | re.IGNORECASE))

                    if todo_updated and not self._is_system_followup_active():
                        metrics = getattr(self, '_turn_quality_metrics', {}) or {}
                        has_progress = bool(
                            metrics.get('actual_changes', 0)
                            or metrics.get('system_blocked_progress', 0)
                            or metrics.get('read_operations', 0)
                        )
                        todo_widget = self._get_active_todo_widget()
                        tasks = []
                        if todo_widget and getattr(todo_widget, 'current_list', None):
                            tasks = list(todo_widget.current_list.get('items', []) or [])
                        has_remaining = bool(tasks) and any(
                            not (task.get('completed', False) if isinstance(task, dict) else False)
                            for task in tasks
                        )

                        if has_remaining and not has_progress:
                            followup_prompt = self._build_task_followup_prompt(
                                "Proceed to task #1.",
                                (
                                    "A TODO_LIST was created but work has not started yet.\n"
                                    "Now start directly on task 1.\n"
                                    "- If you lack context, gather READ_FILE for the main files listed (main.py, requirements.txt, build.bat, VatoAIAgent.spec).\n"
                                    "- Then systematically examine core modules and produce the detailed report for the user.\n"
                                    "- Don't just keep writing plans; implement the next concrete step."
                                ),
                            )

                            self._todo_seed_followup_scheduled = True
                            self._start_delayed_continuation(
                                lambda p=followup_prompt: self._ai_chat_task(p),
                                "todo_seed_kickoff",
                                delay_ms=600,
                            )
            except Exception as error:
                logging.debug(f"Todo-seed kickoff followup skipped: {error}")

        if not getattr(self, '_continuation_spawned', False):
            self._schedule_validation_repair_followup(full_response)

        remaining_scheduled = False
        if not getattr(self, '_continuation_spawned', False):
            remaining_scheduled = self._schedule_remaining_task_followup(full_response)

        if not remaining_scheduled and not getattr(self, '_continuation_spawned', False):
            _vgf = getattr(self, '_schedule_verification_gate_followup', None)
            if _vgf is not None:
                _vgf(full_response)

    def _schedule_verification_gate_followup(self: Any, full_response: str) -> bool:
        """Schedule a follow-up when the verification gate has pending reads."""
        if getattr(self, '_continuation_spawned', False):
            return False
        _adapter = getattr(self, '_verification_gate_adapter', None)
        if _adapter is None:
            return False
        try:
            _pending = _adapter._pending_verification_reads
        except Exception:
            return False
        if not _pending:
            return False

        def _continue_verification() -> None:
            try:
                if getattr(self, '_continuation_stop_requested', False):
                    logging.info("Verification gate followup cancelled - explicit stop requested")
                    return
                self._clear_followup_locked_target_file()
                self.ai_engine.stop_event.clear()
                self._ai_chat_task("Continue.")
            except Exception as error:
                logging.error(f"Verification gate followup error: {error}")

        return self._start_delayed_continuation(_continue_verification, "verification_gate", delay_ms=800)

    def _ensure_followup_state(self: Any) -> FollowupState:
        return ensure_followup_state(self)

    def _is_system_followup_active(self: Any) -> bool:
        return bool(self._ensure_followup_state().is_system)

    def _get_current_followup_type(self: Any):
        return self._ensure_followup_state().followup_type

    def _get_current_continuation_reason(self: Any) -> str:
        return str(self._ensure_followup_state().continuation_reason or '')

    def _set_followup_runtime_state(self: Any, *, is_system_followup: bool, followup_type=None, continuation_reason='') -> None:
        followup_state = self._ensure_followup_state()
        followup_state.is_system = bool(is_system_followup)
        followup_state.followup_type = followup_type if is_system_followup else None
        followup_state.continuation_reason = str(continuation_reason or '') if is_system_followup else ''
        if not is_system_followup:
            followup_state.locked_target_file = ''
        sync_followup_state(self, followup_state)

    def _clear_followup_runtime_state(self: Any) -> None:
        followup_state = self._ensure_followup_state()
        followup_state.clear()
        sync_followup_state(self, followup_state)

    def _reset_placeholder_followup_state(self: Any) -> None:
        self._placeholder_execution_guard_enabled = False

    def _ensure_placeholder_block_state(self: Any) -> dict[str, str]:
        state = object.__getattribute__(self, '__dict__')
        block_state = state.get('_placeholder_block_state')
        if isinstance(block_state, dict):
            return block_state
        block_state = {
            'name': str(state.get('_last_placeholder_blocked_name', '') or '').strip(),
            'reason': str(state.get('_last_placeholder_block_reason', '') or '').strip(),
        }
        state['_placeholder_block_state'] = block_state
        state.pop('_last_placeholder_blocked_name', None)
        state.pop('_last_placeholder_block_reason', None)
        return block_state

    def _get_placeholder_blocked_name(self: Any) -> str:
        return str(self._ensure_placeholder_block_state().get('name', '') or '').strip()

    def _get_placeholder_block_reason(self: Any) -> str:
        return str(self._ensure_placeholder_block_state().get('reason', '') or '').strip()

    def _set_placeholder_block_state(self: Any, placeholder_name: str, reason: str) -> str:
        block_state = self._ensure_placeholder_block_state()
        block_state['name'] = str(placeholder_name or '').strip()
        block_state['reason'] = str(reason or '').strip()
        return str(block_state['reason'] or '').strip()

    def _clear_placeholder_block_state(self: Any, placeholder_name: str = "") -> None:
        normalized_name = str(placeholder_name or '').strip()
        current_name = self._get_placeholder_blocked_name()
        if normalized_name and current_name and current_name != normalized_name:
            return
        block_state = self._ensure_placeholder_block_state()
        block_state['name'] = ""
        block_state['reason'] = ""

    def _handle_placeholder_order_violation(
        self: Any,
        file_path: str,
        target_placeholder: str,
        expected_placeholder: str,
    ) -> str:
        normalized_file = str(file_path or '').strip()
        normalized_target = str(target_placeholder or '').strip()
        normalized_expected = str(expected_placeholder or '').strip()
        self._set_placeholder_block_state(
            normalized_target,
            f"Order violation: fill {normalized_expected} first, then fill {normalized_target}. Complete CSS/JS and later sections after the expected placeholder is filled.",
        )
        self._bump_turn_quality_metric('placeholder_skips')
        self.after(
            0,
            lambda f=normalized_file, t=normalized_target, e=normalized_expected: self._update_chat(
                f" {f}: placeholder order violation ({t}). Fill {e} first; this operation was skipped.\n",
                "system",
            ),
        )
        return normalized_expected

    def _handle_blocked_validation_search_replace(self: Any, file_path: str, reason: str) -> bool:
        normalized_file = str(file_path or '').strip()
        normalized_reason = str(reason or '').strip()
        self._bump_turn_quality_metric('no_op_skips')
        self._record_blocked_search_replace_request(normalized_file, normalized_reason)
        if getattr(self, '_continuation_spawned', False) and self._is_validation_repair_followup_active():
            logging.info(
                f"Validation rewrite recovery already scheduled after blocked SEARCH_REPLACE for '{normalized_file}'; skipping remaining SEARCH_REPLACE ops in this turn"
            )
            return True
        return False

    def _handle_fragment_violation(self: Any, file_path: str, target_placeholder: str, reason: str) -> str:
        normalized_file = str(file_path or '').strip()
        normalized_target = str(target_placeholder or '').strip()
        normalized_reason = str(reason or '').strip()
        self._set_placeholder_block_state(normalized_target, normalized_reason)
        self._bump_turn_quality_metric('placeholder_skips')
        self.after(
            0,
            lambda f=normalized_file, m=normalized_reason: self._update_chat(
                f" {f}: content violating request constraint was blocked: {m}.\n",
                "warning",
            ),
        )
        return normalized_reason

    def _handle_validation_search_replace_targeted_read_recovery(self: Any, file_path: str, reason: str) -> bool:
        normalized_file = str(file_path or '').strip()
        normalized_reason = str(reason or '').strip()
        set_validation_read_block_reason(self, normalized_reason)
        self._bump_turn_quality_metric('no_op_skips')
        self._record_blocked_search_replace_request(normalized_file, normalized_reason)
        self._schedule_validation_targeted_read(normalized_file, normalized_reason)
        return bool(getattr(self, '_continuation_spawned', False))

    def _handle_system_followup_search_replace_targeted_read_recovery(self: Any, file_path: str, reason: str) -> bool:
        normalized_file = str(file_path or '').strip()
        normalized_reason = str(reason or '').strip()
        self._bump_turn_quality_metric('no_op_skips')
        self._record_blocked_search_replace_request(normalized_file, normalized_reason)
        self._schedule_system_followup_targeted_read(normalized_file, normalized_reason)
        return bool(getattr(self, '_continuation_spawned', False))

    def _handle_already_filled_placeholder_search_guard(
        self: Any,
        file_path: str,
        search_text: str,
        current_content: str,
    ) -> bool:
        normalized_file = str(file_path or '').strip()
        search_value = str(search_text or '')
        current_value = str(current_content or '')
        stripped_search = search_value.strip()

        is_placeholder_search = bool(
            re.match(r'^\s*/\*\s*\w+_PLACEHOLDER\s*\*/\s*$', stripped_search)
            or re.match(r'^\s*<!--\s*\w+_(?:PLACEHOLDER|CONTENT)\s*-->\s*$', stripped_search, re.IGNORECASE)
        )
        if is_placeholder_search:
            self._bump_turn_quality_metric('placeholder_skips')
            self.after(
                0,
                lambda f=normalized_file, s=stripped_search: self._update_chat(
                    f" {f}: placeholder '{s}' already filled (not in file). Skipping.\n",
                    "system",
                ),
            )
            return True

        wrapped_placeholder_names = re.findall(r'(\w+_(?:PLACEHOLDER|CONTENT))', search_value)
        if wrapped_placeholder_names:
            if any(placeholder_name not in current_value for placeholder_name in wrapped_placeholder_names):
                self._bump_turn_quality_metric('placeholder_skips')
                self.after(
                    0,
                    lambda f=normalized_file: self._update_chat(
                        f" {f}: wrapped placeholder already filled (not in file). Skipping.\n",
                        "system",
                    ),
                )
                return True

        return False

    def _is_placeholder_execution_guard_active(self: Any) -> bool:
        return bool(getattr(self, '_placeholder_execution_guard_enabled', False))

    def _set_followup_carried_read_files(self: Any, file_paths) -> set[str]:
        normalized = sorted(
            {
                self._normalize_request_file_key(path)
                for path in (file_paths or [])
                if self._normalize_request_file_key(path)
            }
        )
        followup_state = self._ensure_followup_state()
        followup_state.carried_read_files = normalized
        sync_followup_state(self, followup_state)
        return set(normalized)

    def _normalize_read_memory_entry(self: Any, entry_or_path, start_line=None, end_line=None, total_lines=None):
        file_path = entry_or_path
        if isinstance(entry_or_path, dict):
            file_path = entry_or_path.get('file_path', entry_or_path.get('path', ''))
            start_line = entry_or_path.get('start_line', entry_or_path.get('actual_start', start_line))
            end_line = entry_or_path.get('end_line', entry_or_path.get('actual_end', end_line))
            total_lines = entry_or_path.get('total_lines', total_lines)

        normalized = self._normalize_request_file_key(file_path)
        if not normalized:
            return None

        def _to_positive_int(value):
            try:
                number = int(value)
            except (TypeError, ValueError):
                return None
            return number if number > 0 else None

        normalized_start = _to_positive_int(start_line)
        normalized_end = _to_positive_int(end_line)
        normalized_total = _to_positive_int(total_lines)

        if normalized_start and not normalized_end:
            normalized_end = normalized_start
        if normalized_end and not normalized_start:
            normalized_start = 1
        if normalized_total and not normalized_start:
            normalized_start = 1
        if normalized_total and not normalized_end:
            normalized_end = normalized_total
        if normalized_start and normalized_end and normalized_end < normalized_start:
            normalized_start, normalized_end = normalized_end, normalized_start
        if normalized_total and normalized_start:
            normalized_start = max(1, min(normalized_start, normalized_total))
        if normalized_total and normalized_end:
            normalized_end = max(normalized_start or 1, min(normalized_end, normalized_total))

        return {
            'file_path': normalized,
            'start_line': normalized_start,
            'end_line': normalized_end,
            'total_lines': normalized_total,
        }

    def _set_followup_carried_read_ranges(self: Any, read_ranges):
        normalized_entries = []
        seen = set()
        for entry in (read_ranges or []):
            normalized_entry = self._normalize_read_memory_entry(entry)
            if not normalized_entry:
                continue
            entry_key = (
                normalized_entry.get('file_path', ''),
                normalized_entry.get('start_line'),
                normalized_entry.get('end_line'),
                normalized_entry.get('total_lines'),
            )
            if entry_key in seen:
                continue
            seen.add(entry_key)
            normalized_entries.append(normalized_entry)
        followup_state = self._ensure_followup_state()
        followup_state.carried_read_ranges = normalized_entries
        sync_followup_state(self, followup_state)
        return list(normalized_entries)

    def _consume_followup_carried_read_files(self: Any) -> set[str]:
        followup_state = self._ensure_followup_state()
        raw_carried_files = list(followup_state.carried_read_files or [])
        carried = {
            str(path or '').strip().lower()
            for path in raw_carried_files
            if str(path or '').strip()
        }
        followup_state.carried_read_files = []
        sync_followup_state(self, followup_state)
        return carried

    def _consume_followup_carried_read_ranges(self: Any):
        followup_state = self._ensure_followup_state()
        raw_carried_ranges = list(followup_state.carried_read_ranges or [])
        carried = []
        for entry in raw_carried_ranges:
            normalized_entry = self._normalize_read_memory_entry(entry)
            if normalized_entry:
                carried.append(normalized_entry)
        followup_state.carried_read_ranges = []
        sync_followup_state(self, followup_state)
        return carried

    def _resolve_search_replace_current_content(self: Any, file_path: str):
        normalized_file = str(file_path or '').strip()
        if not normalized_file:
            return '', None

        try:
            current_content = self.file_manager.read_file(normalized_file)
        except Exception:
            current_content = None
        if current_content is not None:
            return normalized_file, current_content

        try:
            basename = os.path.basename(str(normalized_file).replace('/', os.sep))
            matches = []
            try:
                matches = [
                    path
                    for path in (self.file_manager.list_files(recursive=True) or [])
                    if os.path.basename(path) == basename
                ]
            except Exception:
                matches = []
            if len(matches) == 1:
                resolved_file = matches[0]
                try:
                    resolved_content = self.file_manager.read_file(resolved_file)
                except Exception:
                    resolved_content = None
                if resolved_content is not None:
                    return resolved_file, resolved_content
        except Exception:
            pass

        return normalized_file, None

    def _remember_search_replace_miss(self: Any, file_path: str, anchor_text: str) -> str:
        normalized_file = str(file_path or '').strip().replace('\\', '/').lstrip('/').lower()
        if not normalized_file:
            return ''

        miss_files = set(getattr(self, '_search_replace_miss_files_this_turn', set()) or set())
        miss_files.add(normalized_file)
        self._search_replace_miss_files_this_turn = miss_files

        normalized_anchor = re.sub(r'\s+', ' ', str(anchor_text or '').strip())
        if normalized_anchor:
            anchors_by_file = dict(getattr(self, '_search_replace_miss_anchor_texts', {}) or {})
            anchors = list(anchors_by_file.get(normalized_file, []) or [])
            anchor_sample = normalized_anchor[:600]
            if anchor_sample not in anchors:
                anchors.append(anchor_sample)
            anchors_by_file[normalized_file] = anchors[-3:]
            self._search_replace_miss_anchor_texts = anchors_by_file

        return normalized_file

    def _clear_search_replace_miss(self: Any, file_path: str) -> str:
        normalized_file = str(file_path or '').strip().replace('\\', '/').lstrip('/').lower()
        if not normalized_file:
            return ''

        miss_files = set(getattr(self, '_search_replace_miss_files_this_turn', set()) or set())
        if normalized_file in miss_files:
            miss_files.discard(normalized_file)
            self._search_replace_miss_files_this_turn = miss_files

        anchors_by_file = dict(getattr(self, '_search_replace_miss_anchor_texts', {}) or {})
        if normalized_file in anchors_by_file:
            anchors_by_file.pop(normalized_file, None)
            self._search_replace_miss_anchor_texts = anchors_by_file

        return normalized_file

    def _record_search_replace_no_op_skip(self: Any, file_path: str, message: str) -> str:
        normalized_file = str(file_path or '').strip()
        if normalized_file:
            no_op_files = set(getattr(self, '_no_op_skip_files_this_turn', set()) or set())
            no_op_files.add(normalized_file)
            self._no_op_skip_files_this_turn = no_op_files
        self._bump_turn_quality_metric('no_op_skips')
        self.after(0, lambda text=str(message or ''): self._update_chat(text, "system"))
        try:
            chat_messages = getattr(self, 'chat_messages', [])
            if chat_messages is not None:
                chat_messages.append({
                    'id': len(chat_messages),
                    'role': 'system',
                    'content': str(message or ''),
                    'timestamp': time.time(),
                    'is_tool_output': True,
                })
        except Exception:
            pass
        return normalized_file

    def _generate_search_replace_anchor_hint(self: Any, current_content: str, search_text: str) -> str:
        """Return actionable hint when the search anchor is missing.

        Uses token overlap + difflib ratio to surface the closest existing
        lines so the AI can pick a correct anchor on the next attempt.
        """
        content_text = str(current_content or '')
        search_value = str(search_text or '')
        if not content_text or not search_value.strip():
            return ""
        search_lines = [ln for ln in search_value.splitlines() if ln.strip()]
        if not search_lines:
            return ""
        first_line = search_lines[0].strip()
        if first_line in content_text:
            return ""  # actually found, no hint needed

        import difflib
        file_lines = [ln.rstrip() for ln in content_text.splitlines()]
        search_tokens = set(first_line.split())
        best_matches: list[tuple[float, int, str]] = []
        for idx, line in enumerate(file_lines, start=1):
            if not line.strip():
                continue
            line_tokens = set(line.split())
            if not line_tokens:
                continue
            overlap = len(search_tokens & line_tokens)
            if overlap == 0:
                continue
            ratio = difflib.SequenceMatcher(None, first_line, line).ratio()
            score = overlap + ratio
            best_matches.append((score, idx, line))
        best_matches.sort(reverse=True)
        if best_matches:
            hint_lines = [f"  L{idx}: {line}" for _, idx, line in best_matches[:3]]
            return (
                " Anchor not found. Closest existing lines:\n"
                + "\n".join(hint_lines)
                + "\n Pick a unique anchor (3–12 lines) that exactly matches the current file.\n"
            )
        return (
            " Anchor not found in file. "
            f"First 200 chars of current content: {content_text[:200]}\n"
        )

    def _handle_search_replace_miss(self: Any, file_path: str, search_text: str, current_content: str = "") -> int:
        failure_count = int(self._record_validation_search_replace_failure(file_path) or 0)
        normalized_file = str(file_path or '').strip()
        self._remember_search_replace_miss(file_path, search_text)
        self._bump_turn_quality_metric('no_op_skips')
        self._bump_turn_quality_metric('search_replace_misses')

        if not getattr(self, '_is_orchestration_blocking_disabled', lambda: False)():
            anchor_hint = self._generate_search_replace_anchor_hint(current_content, search_text)
            self.after(
                0,
                lambda f=normalized_file, h=anchor_hint: self._update_chat(
                    f" {f} update failed: search text not found.\n{h}",
                    "error",
                ),
            )

        if failure_count >= 2:
            if not getattr(self, '_is_orchestration_blocking_disabled', lambda: False)():
                self.after(
                    0,
                    lambda f=normalized_file, n=failure_count: self._update_chat(
                        f" Truncation hint: {f} SEARCH_REPLACE failed {n} times for this file. Consider a full WRITE_FILE for validation recovery.\n",
                        "warning",
                    ),
                )
            try:
                self._schedule_validation_single_file_rewrite(
                    file_path,
                    f"SEARCH_REPLACE search text not found {failure_count} times during validation repair.",
                )
            except Exception as exc:
                logging.error(f"Validation single-file rewrite scheduling failed after SR miss: {exc}")

        return failure_count

    def _handle_search_replace_guard_recoveries(
        self: Any,
        file_path: str,
        search_text: str,
        current_content: str,
    ) -> str:
        if self._handle_already_filled_placeholder_search_guard(
            file_path,
            search_text,
            current_content,
        ):
            return 'continue'

        validation_read_reason = self._get_validation_search_replace_read_first_reason(file_path, search_text)
        if validation_read_reason:
            if self._handle_validation_search_replace_targeted_read_recovery(
                file_path,
                validation_read_reason,
            ):
                return 'break'
            return 'continue'

        system_followup_read_reason = self._get_system_followup_search_replace_read_first_reason(file_path, search_text)
        if system_followup_read_reason:
            if self._handle_system_followup_search_replace_targeted_read_recovery(
                file_path,
                system_followup_read_reason,
            ):
                return 'break'
            return 'continue'

        return ''

    def _handle_search_replace_fallback_outcome(
        self: Any,
        file_path: str,
        search_text: str,
        current_content: str,
        new_content: str | None,
        applied: bool,
        sr_strategy: str | None,
    ) -> bool:
        if applied and new_content and new_content != current_content:
            strategy = sr_strategy or "fallback_applied"
            self.after(0, lambda f=file_path, s=strategy: self._update_chat(f" SR fallback applied ({s}): {f}\n", "system"))
            return True

        self._handle_search_replace_miss(file_path, search_text, current_content)
        return False

    def _get_last_read_turn_for_file(self: Any, file_path: str) -> int:
        normalized = self._normalize_request_file_key(file_path)
        if not normalized:
            return 0

        read_turns = dict(getattr(self, '_last_read_turn_by_file', {}) or {})
        direct_turn = int(read_turns.get(normalized, 0) or 0)
        if direct_turn > 0:
            return direct_turn

        direct_range = self._get_last_read_range_for_file(normalized)
        if isinstance(direct_range, dict):
            range_turn = int(direct_range.get('turn', 0) or 0)
            if range_turn > 0:
                return range_turn

        basename = os.path.basename(normalized)
        if not basename:
            return 0

        matched_turns = [
            int(turn or 0)
            for path, turn in read_turns.items()
            if os.path.basename(str(path or '').strip().lower()) == basename
        ]
        return max(matched_turns, default=0)

    def _get_last_read_range_for_file(self: Any, file_path: str):
        normalized = self._normalize_request_file_key(file_path)
        if not normalized:
            return None

        read_ranges = dict(getattr(self, '_last_read_range_by_file', {}) or {})
        direct_range = read_ranges.get(normalized)
        if isinstance(direct_range, dict):
            return dict(direct_range)

        basename = os.path.basename(normalized)
        if not basename:
            return None

        matched_ranges = [
            dict(entry)
            for path, entry in read_ranges.items()
            if isinstance(entry, dict) and os.path.basename(str(path or '').strip().lower()) == basename
        ]
        if not matched_ranges:
            return None
        matched_ranges.sort(key=lambda entry: int(entry.get('turn', 0) or 0), reverse=True)
        return matched_ranges[0]

    def _ranges_meaningfully_overlap(self: Any, first_entry, second_entry, min_overlap_ratio: float = 0.7) -> bool:
        first = self._normalize_read_memory_entry(first_entry)
        second = self._normalize_read_memory_entry(second_entry)
        if not first or not second:
            return False
        if first.get('file_path', '') != second.get('file_path', ''):
            return False

        first_start = first.get('start_line')
        first_end = first.get('end_line')
        second_start = second.get('start_line')
        second_end = second.get('end_line')

        if not first_start or not first_end or not second_start or not second_end:
            return True
        if first_start == second_start and first_end == second_end:
            return True

        overlap_start = max(first_start, second_start)
        overlap_end = min(first_end, second_end)
        if overlap_end < overlap_start:
            return False

        overlap_length = overlap_end - overlap_start + 1
        first_length = max(1, first_end - first_start + 1)
        second_length = max(1, second_end - second_start + 1)
        overlap_ratio = overlap_length / float(min(first_length, second_length))
        return overlap_ratio >= max(0.0, float(min_overlap_ratio or 0.0))

    def _remember_read_turn_for_file(self: Any, file_path: str, start_line=None, end_line=None, total_lines=None) -> int:
        normalized = self._normalize_request_file_key(file_path)
        if not normalized:
            return 0

        current_turn = int(getattr(self, '_orchestration_turn_index', 0) or 0)
        read_turns = dict(getattr(self, '_last_read_turn_by_file', {}) or {})
        read_turns[normalized] = current_turn
        self._last_read_turn_by_file = read_turns

        normalized_entry = self._normalize_read_memory_entry(
            normalized,
            start_line=start_line,
            end_line=end_line,
            total_lines=total_lines,
        )
        if normalized_entry:
            range_entry = dict(normalized_entry)
            range_entry['turn'] = current_turn
            read_ranges = dict(getattr(self, '_last_read_range_by_file', {}) or {})
            read_ranges[normalized] = range_entry
            self._last_read_range_by_file = read_ranges

            ranges_this_turn = {
                str(path or ''): list(entries or [])
                for path, entries in dict(getattr(self, '_read_ranges_this_turn', {}) or {}).items()
            }
            existing_entries = list(ranges_this_turn.get(normalized, []) or [])
            candidate_key = (
                normalized_entry.get('start_line'),
                normalized_entry.get('end_line'),
                normalized_entry.get('total_lines'),
            )
            if all(
                (
                    entry.get('start_line'),
                    entry.get('end_line'),
                    entry.get('total_lines'),
                ) != candidate_key
                for entry in existing_entries
                if isinstance(entry, dict)
            ):
                existing_entries.append(normalized_entry)
            ranges_this_turn[normalized] = existing_entries
            self._read_ranges_this_turn = ranges_this_turn

        return current_turn

    def _get_explicit_followup_locked_target_file(self: Any) -> str:
        return str(self._ensure_followup_state().locked_target_file or '').strip().lower()

    def _set_followup_locked_target_file(self: Any, file_path: str) -> str:
        normalized = str(file_path or '').strip().lower()
        followup_state = self._ensure_followup_state()
        followup_state.locked_target_file = normalized
        sync_followup_state(self, followup_state)
        return normalized

    def _clear_followup_locked_target_file(self: Any) -> None:
        followup_state = self._ensure_followup_state()
        followup_state.locked_target_file = ""
        sync_followup_state(self, followup_state)

    def _get_primary_followup_target_file(self: Any) -> str:
        placeholder_target = self._get_placeholder_followup_target_file()
        if placeholder_target:
            return placeholder_target
        locked_target = self._get_explicit_followup_locked_target_file()
        if locked_target:
            return locked_target
        if not self._is_system_followup_active():
            return ""
        next_task = self._get_next_incomplete_task_info(skip_effectively_ready=True)
        return str(next_task.get('file_path') or '').strip().lower() if next_task else ''

    def _get_request_spec_shared_files(self: Any) -> tuple[list[str], list[str], list[str]]:
        state = object.__getattribute__(self, '__dict__')
        spec = state.get('_active_request_spec')
        return get_request_spec_shared_files(spec)

    def _get_repair_working_set_files(self: Any) -> set[str]:
        primary_target = self._get_primary_followup_target_file()
        html_files, css_files, js_files = self._get_request_spec_shared_files()
        blocker_files = {
            str(path or '').strip().lower()
            for path in (self._get_validation_blocker_file_paths() or set())
            if str(path or '').strip()
        }
        return get_repair_working_set_files(
            primary_target=primary_target,
            html_files=html_files,
            css_files=css_files,
            js_files=js_files,
            blocker_files=blocker_files,
            missing_required_files=(
                str(path or '').strip().lower()
                for path in (self._get_missing_required_validation_files() or [])
                if str(path or '').strip()
            ),
            is_placeholder_continuation=self._is_placeholder_execution_guard_active(),
        )

    def _get_followup_allowed_target_files(self: Any) -> set[str]:
        primary_target = self._get_primary_followup_target_file()
        return get_followup_allowed_target_files(
            is_system_followup=self._is_system_followup_active(),
            primary_target=primary_target,
            orchestration_mode_label=self._get_orchestration_mode_label(),
            repair_working_set=self._get_repair_working_set_files(),
        )

    def _is_followup_file_in_allowed_scope(self: Any, file_path: str) -> bool:
        return is_followup_file_in_allowed_scope(
            file_path,
            self._get_followup_allowed_target_files(),
        )

    def _get_followup_locked_target_file(self: Any) -> str:
        if not self._is_system_followup_active():
            return ""
        return self._get_primary_followup_target_file()

    def _is_validation_repair_followup_active(self: Any) -> bool:
        return self._is_validation_read_restricted_followup()

    def _get_last_assistant_response_text(self: Any) -> str:
        for msg in reversed(getattr(self, 'chat_messages', []) or []):
            if msg.get('role') == 'assistant' and not msg.get('is_tool_output'):
                return str(msg.get('content') or '')
        return ""

    def _reset_completion_state_for_new_user_turn(self: Any, prompt: str = "") -> bool:
        last_ai_response = self._get_last_assistant_response_text()
        had_stop_request = bool(getattr(self, '_continuation_stop_requested', False))
        had_completed_todo = self._has_completed_todo_list_state()

        try:
            had_accepted_completion = self._has_accepted_completion_marker(last_ai_response)
        except Exception as completion_err:
            logging.debug(f"Completion reset marker check skipped: {completion_err}")
            had_accepted_completion = False

        if not (had_stop_request or had_accepted_completion or had_completed_todo):
            return False

        prompt_preview = str(prompt or '').strip().replace("\n", " ")[:120]
        logging.info(
            "🧹 Resetting stale completion state for new user turn "
            f"(stop={had_stop_request}, marker={had_accepted_completion}, todo_done={had_completed_todo}, prompt='{prompt_preview}')"
        )

        self._continuation_stop_requested = False
        self._continuation_spawned = False
        self._manual_stop_latched = False
        self._cancel_scheduled_continuations()
        self._clear_followup_runtime_state()
        with get_lock_or_nullcontext(self, '_followup_counters_lock'):
            self._consecutive_followups = 0

        try:
            wd_ids = getattr(self, '_terminal_watchdog_after_ids', {}) or {}
            for wid in list(wd_ids.values()):
                try:
                    self.after_cancel(wid)
                except Exception:
                    pass
            self._terminal_watchdog_after_ids = {}
            deadline_id = getattr(self, '_terminal_followup_deadline_after_id', None)
            if deadline_id is not None:
                try:
                    self.after_cancel(deadline_id)
                except Exception:
                    pass
            self._terminal_followup_deadline_after_id = None
            self._terminal_output_buffers = {}
            self._terminal_output_command_order = []
            self._terminal_pending_followup = None
            self._terminal_finalized_commands = set()
        except Exception as reset_err:
            logging.debug(f"terminal buffer reset failed: {reset_err}")

        try:
            self.ai_engine.stop_event.clear()
        except Exception:
            pass

        if had_completed_todo and (had_stop_request or had_accepted_completion):
            try:
                self.clear_todo_list()
            except Exception as clear_err:
                logging.error(f"Error clearing stale completed todo state: {clear_err}")

        return True

    def _has_accepted_completion_marker(self: Any, response_text: str) -> bool:
        if extract_all_tasks_completed_message(response_text) is None:
            return False
        # State machine gating: ALL_TASKS_COMPLETED only acceptable in COMPLETING state
        try:
            sm = getattr(self, '_orchestration_sm', None)
            if sm is not None and not sm.is_acceptable_event("all_tasks_completed"):
                logging.warning(
                    "[orchestration_sm] ALL_TASKS_COMPLETED rejected in state %s",
                    sm.state.value,
                )
                return False
        except Exception as sm_err:
            logging.debug(f"[orchestration_sm] ALL_TASKS_COMPLETED gating error: {sm_err}")
        if getattr(self, '_is_orchestration_blocking_disabled', lambda: False)():
            return True
        if self._get_pending_validation_issues() or self._get_blocking_request_validation_issues():
            return False
        todo_widget = self._get_active_todo_widget()
        if todo_widget and getattr(todo_widget, 'current_list', None):
            remaining_tasks = [
                task for task in todo_widget.current_list.get('items', [])
                if not task.get('completed', False) and str(task.get('content', '') or '').strip()
            ]
            if remaining_tasks:
                if len(remaining_tasks) == 1:
                    full_task_text = str(remaining_tasks[0].get('content', '') or '').strip()
                    task_text = full_task_text[:80]
                    try:
                        from core.request_manager import task_text_indicates_signal_output
                        if task_text_indicates_signal_output(full_task_text):
                            logging.info(
                                "ALL_TASKS_COMPLETED accepted with 1 remaining signal-output task: %s",
                                task_text,
                            )
                            return True
                        from core.request_manager import task_text_indicates_verification
                        if task_text_indicates_verification(full_task_text):
                            logging.info(
                                "ALL_TASKS_COMPLETED marker not accepted; sole remaining task is verification-class: %s",
                                task_text,
                            )
                            return False
                    except Exception as verify_err:
                        logging.debug(f"Verification-only completion marker check skipped: {verify_err}")
                    logging.info("ALL_TASKS_COMPLETED accepted with 1 remaining task: %s", task_text)
                    return True
                logging.info("ALL_TASKS_COMPLETED marker ignored because TODO_LIST has %d remaining tasks", len(remaining_tasks))
                return False
        can_finish, _, _ = self._can_accept_completion_signal()
        return can_finish

    def _start_continuation_thread(self: Any, target, source: str) -> bool:
        """Start exactly one continuation thread for the current response."""
        return self._start_continuation_thread_claimed(target, source, preclaimed=False)

    def _start_continuation_thread_claimed(self: Any, target, source: str, preclaimed: bool = False) -> bool:
        """Start a continuation thread, optionally reusing a claimed continuation slot."""
        with getattr(self, '_continuation_lock', _NULL_LOCK):
            if getattr(self, '_continuation_spawned', False):
                if not preclaimed:
                    logging.info(f"Continuation already scheduled, skipping {source}")
                    return False

            try:
                if not preclaimed:
                    self._continuation_spawned = True
                threading.Thread(target=target, daemon=True, name=f"continuation_{source}").start()
                return True
            except Exception as error:
                self._continuation_spawned = False
                logging.error(f"Failed to start continuation thread ({source}): {error}")
                return False

    def _cancel_scheduled_continuations(self: Any) -> None:
        scheduled_ids = list(getattr(self, '_continuation_after_ids', []) or [])
        if not scheduled_ids:
            return

        for after_id in scheduled_ids:
            try:
                self.after_cancel(after_id)
            except Exception:
                pass
        self._continuation_after_ids = []

    def _build_truncation_response_tail(self: Any, full_response: str) -> str:
        text = str(full_response or '')
        if not text:
            return ""

        incomplete_call = extract_incomplete_tool_call(text)
        if incomplete_call:
            open_calls = list(re.finditer(r'<call\s+name=["\']', text, re.IGNORECASE))
            if open_calls:
                tail_start = max(0, open_calls[-1].start() - 250)
                return text[tail_start:][-1200:]

        close_calls = list(re.finditer(r'</(?:call|invoke)>', text, re.IGNORECASE))
        if close_calls:
            trailing_text = text[close_calls[-1].end():].strip()
            if trailing_text:
                return trailing_text[-500:]

            completed_write_files = []
            try:
                for call_match in re.finditer(r'<(?:call|invoke)\s+name=["\']WRITE_FILE["\']>(.*?)</(?:call|invoke)>', text, re.DOTALL | re.IGNORECASE):
                    file_match = re.search(r'<parameter\s+name=["\']file_path["\']>(.*?)</parameter>', call_match.group(1), re.DOTALL | re.IGNORECASE)
                    if file_match:
                        completed_write_files.append(file_match.group(1).strip())
            except Exception:
                completed_write_files = []
            if completed_write_files:
                return "Completed tool calls in previous response: " + ", ".join(completed_write_files[-3:])

        return text[-600:]

    def _should_prefer_remaining_task_followup_after_truncation(self: Any, completed_files, incomplete_file: str | None) -> bool:
        completed = [str(path or '').strip().lower() for path in (completed_files or []) if str(path or '').strip()]
        if not completed or str(incomplete_file or '').strip():
            return False

        next_task = self._get_next_incomplete_task_info(skip_effectively_ready=True)
        if not next_task:
            return False

        next_file = str(next_task.get('file_path') or '').strip().lower()
        if not next_file:
            return True

        return next_file not in set(completed)

    def _build_truncation_next_hint(self: Any, full_response: str) -> str:
        """Build continuation instructions for the last incomplete tool call."""
        incomplete_call = extract_incomplete_tool_call(full_response)
        completed_write_files = []
        try:
            for call_match in re.finditer(r'<(?:call|invoke)\s+name=["\']WRITE_FILE["\']>(.*?)</(?:call|invoke)>', full_response, re.DOTALL | re.IGNORECASE):
                file_match = re.search(r'<parameter\s+name=["\']file_path["\']>(.*?)</parameter>', call_match.group(1), re.DOTALL | re.IGNORECASE)
                if file_match:
                    completed_write_files.append(file_match.group(1).strip())
        except Exception:
            completed_write_files = []

        if not incomplete_call:
            if len(completed_write_files) == 1:
                completed_file = completed_write_files[0]
                next_task = self._get_next_incomplete_task_info(skip_effectively_ready=True)
                next_file = str(next_task.get('file_path') or '').strip() if next_task else ''
                if completed_file and next_task and next_file and next_file != completed_file:
                    next_operation = "SEARCH_REPLACE" if next_task.get('exists') else "WRITE_FILE"
                    return (
                        f"\n\n✅ '{completed_file}' was written successfully in the previous response and does not need re-checking.\n"
                        f"Do not return to '{completed_file}' with READ_FILE or WRITE_FILE.\n"
                        f"Proceed directly to the next incomplete task:\n"
                        f"- Task #{next_task.get('index')} — {next_task.get('content')}\n"
                        f"- Target file: '{next_file}'\n"
                        f"- Required tool: {next_operation}"
                    )
            return self._build_duplicate_retry_recovery_hint()

        tool_name = str(incomplete_call.get("tool_name") or "").upper()
        file_path = str(incomplete_call.get("file_path") or "").strip()
        track_key = file_path or tool_name or "UNKNOWN"

        with get_lock_or_nullcontext(self, '_truncated_file_attempts_lock'):
            if not hasattr(self, '_truncated_file_attempts'):
                self._truncated_file_attempts = {}
            self._truncated_file_attempts[track_key] = self._truncated_file_attempts.get(track_key, 0) + 1
            trunc_count = self._truncated_file_attempts[track_key]

        file_exists = False
        if file_path:
            if file_path in getattr(self, '_task_written_files', set()):
                file_exists = True
            else:
                try:
                    resolved = self.file_manager.resolve_workspace_path(file_path)
                    file_exists = os.path.exists(resolved)
                except Exception:
                    file_exists = False

        if tool_name == "SEARCH_REPLACE":
            raw_placeholder_names = incomplete_call.get("placeholder_names") or []
            if isinstance(raw_placeholder_names, list):
                placeholder_names = [str(name) for name in raw_placeholder_names if isinstance(name, str)]
            else:
                placeholder_names = []
            placeholder_hint = ""
            if placeholder_names:
                placeholder_hint = f" Target placeholder: {', '.join(placeholder_names)}."

            if file_exists:
                _salvaged_css = any('CSS_PLACEHOLDER' in p for p in placeholder_names)
                _salvaged_js = any('JS_PLACEHOLDER' in p for p in placeholder_names)
                if _salvaged_css or _salvaged_js:
                    _type = 'CSS' if _salvaged_css else 'JS'
                    return (
                        f"\n\n⚠️ {_type} response for '{file_path}' was truncated while writing (attempt #{trunc_count})."
                        f" Partial {_type} recovered and written to file.{placeholder_hint}\n"
                        f"🔧 /* {_type}_PLACEHOLDER */ is now GONE from the file — replaced with partial {_type} .\n"
                        f"1. Complete the existing {_type}' in the file using SEARCH_REPLACE instead of rewriting from scratch.\n"
                        f"2. Add missing rules after the last CSS rule\n"
                        f"3. Write compactly and focused\n"
                        f"4. Keep comments and whitespace minimal"
                    )
                return (
                    f"\n\n⚠️ SEARCH_REPLACE call for '{file_path}' was truncated (attempt #{trunc_count})."
                    f" The file exists on disk.{placeholder_hint}\n"
                    "1. Send ONLY ONE valid SEARCH_REPLACE\n"
                    "2. Use a short, exact anchor in the search part\n"
                    "3. If a placeholder remains, search for the placeholder comment directly\n"
                    "4. Keep EVERY response compact and focused"
                )

            return (
                f"\n\n⚠️ SEARCH_REPLACE call was truncated (attempt #{trunc_count}) but the target file could not be verified: "
                f"'{file_path or 'unknown'}'.{placeholder_hint}\n"
                "1. If the file does not exist on disk, write a short skeleton with WRITE_FILE\n"
                "2. If the file exists on disk, send ONE valid SEARCH_REPLACE\n"
                "3. Keep the response short and focused"
            )

        if file_path and file_path.lower().endswith(('.html', '.htm')) and trunc_count >= 2:
            return (
                f"\n\n⚠️ HTML generation for '{file_path}' was repeatedly truncated (attempt #{trunc_count}).\n"
                "- Avoid piecemeal fixes; use a clean full rewrite when needed.\n"
                f"- In the next validation repair turn, if necessary, rewrite only '{file_path}' from scratch with a full WRITE_FILE.\n"
                "- Preserve the navigation/CSS/JS selector contract."
            )

        if tool_name != "WRITE_FILE" or not file_path:
            if len(completed_write_files) == 1:
                completed_file = completed_write_files[0]
                next_task = self._get_next_incomplete_task_info(skip_effectively_ready=True)
                next_file = str(next_task.get('file_path') or '').strip() if next_task else ''
                if completed_file and next_task and next_file and next_file != completed_file:
                    next_operation = "SEARCH_REPLACE" if next_task.get('exists') else "WRITE_FILE"
                    return (
                        f"\n\n✅ '{completed_file}' was written successfully. The next tool call was truncated but this file is complete.\n"
                        f"'{completed_file}' Skip this completed file and move to the next task.\n"
                        f"- Target file: '{next_file}'\n"
                        f"- Required tool: {next_operation}"
                    )
            return "\n\n⚠️ The last tool call was truncated. Complete the missing operation with a small, valid tool call."

        if file_exists:
            next_task = self._get_next_incomplete_task_info(skip_effectively_ready=True)
            next_file = str(next_task.get('file_path') or '').strip() if next_task else ''
            if (
                file_path in getattr(self, '_task_written_files', set())
                and next_task
                and next_file
                and next_file != file_path
            ):
                next_operation = "SEARCH_REPLACE" if next_task.get('exists') else "WRITE_FILE"
                return (
                    f"\n\n⏭️ The truncated call for '{file_path}' is a stale retry attempt. This file was already written in this task flow.\n"
                    f"'{file_path}' Skip rewriting or continuing this file.\n"
                    f"Instead, proceed directly to the next incomplete task:\n"
                    f"- Task #{next_task.get('index')} — {next_task.get('content')}\n"
                    f"- Target file: '{next_file}'\n"
                    f"- Required tool: {next_operation}\n"
                    f"- For '{file_path}', declare TASK_COMPLETED if needed, then continue"
                )
            return f"\n\n'{file_path}' was truncated but the file already exists on disk. Complete the missing parts with SEARCH_REPLACE."

        partial_saved = self._handle_truncated_write_file(full_response)
        if partial_saved:
            return (
                f"\n\n💾 '{file_path}' was partially saved (truncation recovery). "
                f"The file is now on disk! With SEARCH_REPLACE:\n"
                f"1. Complete missing/incomplete sections\n"
                f"2. Fix truncated HTML tags\n"
                f"3. Eksik CSS/JS ekle\n"
                f"4. Keep the response short and focused"
            )

        if file_path.lower().endswith(('.html', '.htm')):
            next_task = self._get_next_incomplete_task_info(skip_effectively_ready=True)
            task_companion_files = []
            if next_task:
                try:
                    task_files = self._extract_task_filenames(str(next_task.get('content') or ''))
                except Exception:
                    task_files = []
                task_companion_files = [
                    path for path in task_files
                    if str(path or '').strip() and str(path).strip().lower() != file_path.lower()
                ]

            if task_companion_files:
                companion_text = ", ".join(task_companion_files[:4])
                return (
                    f"\n\n⛔ CRITICAL: Writing '{file_path}' was interrupted (attempt #{trunc_count}). "
                    f"FILE DOES NOT EXIST ON DISK — YOU CANNOT USE SEARCH_REPLACE!\n\n"
                    f"REQUIRED ACTIONS (use WRITE_FILE):\n"
                    f"1. Write a short but working HTML skeleton\n"
                    f"2. Keep separate files explicitly mentioned in this task external to the HTML: {companion_text}\n"
                    f"3. The user did not request a single file; preserve these files in separate WRITE_FILE / SEARCH_REPLACE steps\n"
                    f"4. After the HTML is saved, move on to the remaining separate files\n"
                    f"5. Keep the response short and focused"
                )

            return (
                f"\n\n⛔ CRITICAL: Writing '{file_path}' was interrupted (attempt #{trunc_count}). "
                f"FILE DOES NOT EXIST ON DISK — YOU CANNOT USE SEARCH_REPLACE!\n\n"
                f"REQUIRED ACTIONS (use WRITE_FILE):\n"
                f"1. Write a short but working HTML skeleton\n"
                f"2. Complete the required CSS/JS in this response as much as possible\n"
                f"3. Do not start a placeholder chain; do not rely on a separate continuation response\n"
                f"4. Keep the response short and focused"
            )

        return f"\n\n⛔ Writing '{file_path}' was interrupted — FILE DOES NOT EXIST ON DISK. SEARCH_REPLACE cannot be used! Write briefly with WRITE_FILE."

    def _salvage_truncated_placeholder(self: Any, full_response: str, complete_calls: list) -> list:
        """Recover partial CSS/JS from a truncated SEARCH_REPLACE placeholder fill."""
        salvaged = []
        complete_positions = {match.start() for match in complete_calls}

        for match in re.finditer(r'<(?:call|invoke)\s+name=["\']([^"\']+)["\']>', full_response, re.IGNORECASE):
            if match.start() in complete_positions:
                continue

            tool_name = match.group(1).upper()
            if tool_name != 'SEARCH_REPLACE':
                continue

            remaining = full_response[match.end():]
            if re.search(
                r'</(?:call|invoke)>',
                remaining[: len(remaining) // 2 + 500] if len(remaining) > 1000 else remaining,
                re.IGNORECASE,
            ):
                continue

            params = {}
            xml_param_pattern = (
                r'<parameter\s+name=["\']([^"\']+)["\']>(.*?)(?=</parameter>|<parameter\s+name=|</(?:call|invoke)>|$)'
            )
            for param_match in re.finditer(xml_param_pattern, remaining, re.DOTALL | re.IGNORECASE):
                param_name = param_match.group(1)
                param_value = param_match.group(2).strip()
                param_value = re.sub(r'<!\[CDATA\[', '', param_value)
                param_value = re.sub(r'\]\]>', '', param_value)
                params[param_name] = param_value

            if 'file_path' not in params or 'search' not in params or 'replace' not in params:
                continue

            search_text = params['search']
            replace_text = params['replace']
            is_css = 'CSS_PLACEHOLDER' in search_text
            is_js = 'JS_PLACEHOLDER' in search_text
            if not is_css and not is_js:
                continue
            if len(replace_text) < 200:
                continue

            if is_css:
                last_brace = replace_text.rfind('}')
                last_semi = replace_text.rfind(';')
                cut_pos = max(last_brace, last_semi)
                if cut_pos > len(replace_text) // 2:
                    replace_text = replace_text[: cut_pos + 1]

                open_count = replace_text.count('{')
                close_count = replace_text.count('}')
                if open_count > close_count:
                    replace_text += '\n' + '}\n' * (open_count - close_count)

            if is_js:
                last_semi = replace_text.rfind(';')
                last_brace = replace_text.rfind('}')
                cut_pos = max(last_semi, last_brace)
                if cut_pos > len(replace_text) // 2:
                    replace_text = replace_text[: cut_pos + 1]

                open_count = replace_text.count('{')
                close_count = replace_text.count('}')
                if open_count > close_count:
                    replace_text += '\n' + '}\n' * (open_count - close_count)

            salvaged.append(
                {
                    'file_path': params['file_path'],
                    'search': search_text,
                    'replace': replace_text,
                }
            )

            content_type = 'CSS' if is_css else 'JS'
            logging.info(f"🔧 Salvaged partial {content_type} ({len(replace_text)} chars) from truncated response")
            replace_len = len(replace_text)
            self.after(0, lambda t=content_type, n=replace_len: self._update_chat(
                f"[System] 🔧 Partial {t} recovered ({n} chars). Continuation will be added in the next turn.\n",
                "system",
            ))

        return salvaged

    def _handle_truncated_write_file(self: Any, full_response: str) -> str | None:
        """Recover a truncated WRITE_FILE payload and persist it when safe."""
        try:
            from core.realtime_streaming_parser import StreamingCallExtractor

            extractor = StreamingCallExtractor()
            partial = extractor.extract_partial_write_file(full_response)
            if not partial:
                return None

            file_path = partial['file_path']
            content = partial['content']

            if file_path in getattr(self, '_task_written_files', set()):
                return None

            content = re.sub(r'^```\w*\n?', '', content)
            content = re.sub(r'\n?```\s*$', '', content)
            if content.strip().startswith("<![CDATA["):
                normalized_content = content.strip()
                normalized_content = normalized_content[len("<![CDATA[") :]
                if normalized_content.endswith("]]>"):
                    normalized_content = normalized_content[: -len("]]>")]
                content = normalized_content.strip("\n\r ")
            content = self._cleanup_stale_code_placeholders(file_path, content)

            if str(file_path or '').strip().lower().endswith('.php'):
                reason = (
                    "Partial PHP recovery disabled: truncated PHP must be rewritten in a focused turn "
                    "(single file, compact output)."
                )
                self._log_partial_recovery_skip(file_path, reason)
                self._record_blocked_write_request(file_path, reason)
                return None

            full_path = self.file_manager.resolve_workspace_path(file_path)
            if not full_path:
                logging.warning(f"[SECURITY] Partial save blocked: unresolved target path '{file_path}'")
                return None

            partial_web_reason = self._should_block_partial_web_recovery(file_path, content)
            if partial_web_reason:
                self._log_partial_recovery_skip(file_path, partial_web_reason)
                self._record_blocked_write_request(file_path, partial_web_reason)
                return None

            if file_path.lower().endswith(('.html', '.htm')):
                content_lower = content.lower()
                if '<html' in content_lower:
                    if '</main>' not in content_lower and '<main' in content_lower:
                        content += '\n</main>'
                    if '</body>' not in content_lower:
                        content += '\n</body>'
                    if '</html>' not in content_lower:
                        content += '\n</html>'

            request_spec_block_reason = self._get_request_spec_write_block_reason(file_path, content)
            if request_spec_block_reason:
                self._log_write_block_event("Truncation recovery WRITE blocked", file_path, request_spec_block_reason)
                self._record_blocked_write_request(file_path, request_spec_block_reason)
                return None

            write_metadata: dict[str, Any] = {}
            success = self.file_manager.write_file(file_path, content, metadata_out=write_metadata)
            log_write_file_result(
                file_path=file_path,
                write_metadata=write_metadata,
                success=success,
                actor='system',
                action='write_file_recovery',
                operation_kind='truncation_recovery',
                executor='main_window_truncation_recovery',
                extra_details={
                    'source': 'truncation_recovery',
                    'message': f'Failed to recover truncated WRITE_FILE for {file_path}',
                } if not success else {'source': 'truncation_recovery'},
            )
            if not success:
                return None

            self._task_written_files.add(file_path)
            partial_recovery_files = set(getattr(self, '_truncation_recovered_files', set()) or set())
            partial_recovery_files.add(str(file_path or '').strip().lower())
            self._truncation_recovered_files = partial_recovery_files
            self._mark_file_change()
            self._gap4_actual_changes = getattr(self, '_gap4_actual_changes', 0) + 1
            self._bump_turn_quality_metric('actual_changes')
            logging.info(f"💾 Truncation recovery: '{file_path}' saved ({len(content)} chars)")
            content_len = len(content)
            self.after(0, lambda f=file_path, n=content_len: self._update_chat(
                f"💾 Partial file recovered: {f} ({n} chars)\n", "system"
            ))
            return file_path
        except Exception as error:
            logging.error(f"Truncation recovery error: {error}")
            return None

    def _prepare_atomic_xml_calls(
        self: Any,
        full_response: str,
        truncated: bool,
        xml_call_pattern: str,
    ) -> tuple[str, list[Any], int, list[dict[str, str]]]:
        xml_calls = list(re.finditer(xml_call_pattern, full_response, re.DOTALL | re.IGNORECASE))
        open_call_count = len(re.findall(r'<(?:call|invoke)\s+name=', full_response, re.IGNORECASE))
        # Only count closing tags that sit inside a matched XML call so
        # leaked garbage outside valid calls doesn't inflate the count.
        close_call_count = sum(
            len(re.findall(r'</(?:call|invoke)>', call.group(0), re.IGNORECASE))
            for call in xml_calls
        )
        logging.info(f"🔍 XML Call matches: {len(xml_calls)}, Open: {open_call_count}, Close: {close_call_count}")

        for index, call in enumerate(xml_calls, 1):
            tool_name = call.group(1).upper() if call.group(1) else "UNKNOWN"
            logging.info(f"🔍 XML Call {index}: tool_name={tool_name}")

        pending_salvaged: list[dict[str, str]] = []
        missing_calls = max(0, open_call_count - close_call_count)
        if open_call_count > close_call_count:
            if truncated:
                complete_call_count = len(xml_calls)
                self.after(0, lambda n=missing_calls, c=complete_call_count: self._update_chat(
                    f"[System] Truncated: {n} incomplete tool call(s) skipped, {c} complete call(s) will execute.\n",
                    "system",
                ))
                pending_salvaged = self._salvage_truncated_placeholder(full_response, xml_calls) or []
            else:
                full_response = full_response.rstrip() + ('</call>' * missing_calls)
                self.after(0, lambda n=missing_calls: self._update_chat(
                    f"[System] Auto-completed {n} incomplete XML tag(s).\n",
                    "system",
                ))
                xml_calls = list(re.finditer(xml_call_pattern, full_response, re.DOTALL | re.IGNORECASE))
                # Phase 3B: partial end-of-response recovery
                if missing_calls == 1 and not xml_calls:
                    _last_open = re.search(
                        r'<(invoke|call)\s+name=["\'][^"\']+["\']>',
                        full_response,
                        re.IGNORECASE,
                    )
                    if _last_open:
                        _tag = _last_open.group(1)
                        _prefix = full_response[:_last_open.start()]
                        _candidate = full_response[_last_open.start():] + f'</{_tag}>'
                        _recovered = list(re.finditer(xml_call_pattern, _candidate, re.DOTALL | re.IGNORECASE))
                        if _recovered:
                            xml_calls = _recovered
                            full_response = _prefix + _candidate
                            logging.warning("[xml-partial-recovery] Recovered 1 call from trailing open tag")

        return full_response, xml_calls, missing_calls, pending_salvaged

    def _start_delayed_continuation(self: Any, target, source: str, delay_ms: int = 0) -> bool:
        if int(delay_ms or 0) <= 0:
            return self._start_continuation_thread(target, source)

        with getattr(self, '_continuation_lock', _NULL_LOCK):
            if getattr(self, '_continuation_spawned', False):
                logging.info(f"Continuation already scheduled, skipping delayed {source}")
                return False
            self._continuation_spawned = True
        self._continuation_after_ids = list(getattr(self, '_continuation_after_ids', []) or [])
        after_id = None

        def _launch_delayed() -> None:
            scheduled_ids = list(getattr(self, '_continuation_after_ids', []) or [])
            if after_id in scheduled_ids:
                scheduled_ids.remove(after_id)
                self._continuation_after_ids = scheduled_ids

            if getattr(self, '_continuation_stop_requested', False):
                logging.info(f"Delayed continuation cancelled - explicit stop requested ({source})")
                with getattr(self, '_continuation_lock', _NULL_LOCK):
                    self._continuation_spawned = False
                return

            self._start_continuation_thread_claimed(target, source, preclaimed=True)

        def _schedule() -> None:
            nonlocal after_id
            try:
                after_id = self.after(int(delay_ms), _launch_delayed)
                self._continuation_after_ids.append(after_id)
            except Exception as error:
                with getattr(self, '_continuation_lock', _NULL_LOCK):
                    self._continuation_spawned = False
                logging.error(f"Failed to schedule delayed continuation ({source}): {error}")

        self._dispatch_to_ui_thread(_schedule)
        return True

    def _start_validation_repair_continuation(self: Any, followup_prompt: str, locked_target_file: str) -> bool:
        def _continue_validation_repair() -> None:
            try:
                if getattr(self, '_continuation_stop_requested', False):
                    logging.info("Validation repair followup cancelled - explicit stop requested")
                    return
                self._set_followup_locked_target_file(locked_target_file)
                reset_validation_read_state(self, keep_recovery_attempts=True)
                self.ai_engine.stop_event.clear()
                self._ai_chat_task(followup_prompt)
            except Exception as error:
                logging.error(f"Validation repair followup error: {error}")

        return self._start_delayed_continuation(_continue_validation_repair, "validation_repair", delay_ms=1000)

    def _get_validation_repair_blocker_strings(self: Any) -> list[str]:
        request_blockers = self._get_blocking_request_validation_issues()
        blocker_strings = [issue.to_display_string() for issue in request_blockers]
        if blocker_strings:
            return blocker_strings
        return [issue for issue in self._get_pending_validation_issues() if issue]

    def _sync_validation_repair_attempt_state(self: Any, blocker_strings: list[str]) -> tuple[str, int]:
        signature = "||".join(sorted(blocker_strings))
        validation_state = ensure_validation_repair_state(self)
        previous_signature = str(validation_state.last_issue_signature or '')
        previous_blocker_count = int(validation_state.last_blocker_count or 0)
        current_blocker_count = len(blocker_strings)

        if signature == previous_signature:
            validation_state.repair_attempts = int(validation_state.repair_attempts or 0) + 1
        else:
            validation_state.last_issue_signature = signature
            validation_state.repair_attempts = 1
            if previous_signature and current_blocker_count <= previous_blocker_count:
                with get_lock_or_nullcontext(self, '_followup_counters_lock'):
                    self._consecutive_followups = max(0, int(getattr(self, '_consecutive_followups', 0) or 0) - 8)

        if previous_blocker_count and current_blocker_count < previous_blocker_count:
            with get_lock_or_nullcontext(self, '_followup_counters_lock'):
                self._consecutive_followups = 0
            validation_state.repair_attempts = 1

        validation_state.last_blocker_count = current_blocker_count
        sync_validation_repair_state(self, validation_state)
        return signature, current_blocker_count

    def _should_stop_validation_repair_for_attempt_limit(self: Any, rewrite_target: str) -> bool:
        validation_state = ensure_validation_repair_state(self)
        if int(validation_state.repair_attempts or 0) <= 25 or rewrite_target:
            return False

        self.after(0, lambda: self._update_chat(
            "⚠️ Validation blockers could not be cleared after 25 attempts. Automatic repair stopped.\n",
            "warning",
        ))
        return True

    def _should_skip_validation_repair_followup(self: Any, full_response: str, blocker_strings: list[str]) -> bool:
        if getattr(self, '_is_orchestration_blocking_disabled', lambda: False)():
            return True

        state = object.__getattribute__(self, '__dict__')
        if state.get('_continuation_spawned', False):
            return True
        if state.get('_continuation_stop_requested', False):
            return True
        if not blocker_strings:
            return True

        completion_attempted = (
            extract_all_tasks_completed_message(full_response) is not None
            or self._has_all_todo_tasks_completed()
        )
        validation_followup_active = bool(self._is_validation_repair_followup_active())
        if self._should_defer_validation_repair() and not completion_attempted and not validation_followup_active:
            logging.info("Validation repair deferred until required multi-page files exist")
            return True

        if not completion_attempted and not validation_followup_active:
            logging.info(
                "Validation blockers detected but repair followup deferred until explicit completion attempt"
            )
            return True

        return False

    def _should_stop_validation_repair_for_combo_loop(
        self: Any,
        combo_repeat_count: int,
        locked_target_file: str,
    ) -> bool:
        if combo_repeat_count <= 3 or not locked_target_file:
            return False

        self.after(0, lambda f=locked_target_file: self._update_chat(
            f"⚠️ Validation repair keeps returning to '{f}' with the same blocker set. Automatic followup stopped to prevent loop.\n",
            "warning",
        ))
        return True

    def _build_validation_repair_followup_payload(
        self: Any,
        blocker_strings: list[str],
        should_repair_next_task: bool,
        next_task: dict,
        next_task_blockers: list[str],
    ) -> tuple[str, str, str]:
        validation_state = ensure_validation_repair_state(self)
        missing_required_files = self._get_missing_required_validation_files()
        rewrite_target = str(validation_state.rewrite_target or '').strip()

        extra_guidance = ""
        locked_target_file = ""
        if rewrite_target and self._get_blocking_validation_issues_for_file(rewrite_target):
            extra_guidance = (
                f"First, only create '{rewrite_target}' fix the blockers in this file. "
                "A SEARCH_REPLACE loop occurred in this file; do not move to another file this turn. "
                "If needed, rewrite only this blocker file from scratch with a full WRITE_FILE."
            )
            locked_target_file = rewrite_target.lower()
        elif missing_required_files:
            primary_missing = missing_required_files[0]
            extra_guidance = (
                f"First complete the missing required files: {', '.join(missing_required_files[:8])}. "
                f"The FIRST target should be only '{primary_missing}'. "
                "While these files are missing, skip secondary cleanup blockers on existing pages. "
                "For a missing file, use WRITE_FILE instead of READ_FILE."
            )
            locked_target_file = str(primary_missing or '').strip().lower()
        elif should_repair_next_task and next_task.get('file_path'):
            extra_guidance = (
                f"First fix the blockers in '{next_task['file_path']}'. "
                "The file is written but the task will not be considered complete until blockers are cleared. "
                "Do not return to READ_FILE to check if the file exists; apply the needed fix directly."
            )
            if next_task_blockers:
                preview_blockers = "\n".join(f"- {issue}" for issue in next_task_blockers[:6])
                extra_guidance += f"\nPriority blockers:\n{preview_blockers}"
            locked_target_file = str(next_task.get('file_path') or '').strip().lower()

        followup_prompt = self._build_validation_repair_prompt(extra_guidance)
        preview = (
            f"{missing_required_files[0]}: Required file is missing"
            if missing_required_files
            else blocker_strings[0] if blocker_strings else "Validation blocker present"
        )
        return followup_prompt, locked_target_file, preview

    def _process_atomic_fallback_parse_tail(
        self: Any,
        full_response: str,
        *,
        xml_calls: list[Any],
        xml_call_pattern: str,
        xml_param_pattern: str,
        decode_base64_content: Callable[[str], str],
        missing_calls: int,
        truncated: bool,
        blocked_actions_by_intent: list[tuple[str, str]],
        intent_policy: dict[str, Any],
        all_files: dict[str, str],
        search_replace_ops: list[dict[str, str]],
        terminal_commands: list[str],
        read_files: list[dict[str, Any]],
        todo_lists: list[str],
        completion_message: str | None = None,
    ) -> tuple[str, bool]:
        if completion_message is not None:
            return full_response, False

        intent = str(intent_policy.get('intent', '') or '').strip()
        intent_allows_legacy_action_parsing = intent in {'edit', 'create', 'debug_fix', 'test_run'}

        if missing_calls > 0 and not truncated:
            if not all_files and not search_replace_ops and not terminal_commands:
                full_response = full_response.rstrip() + ('</call>' * missing_calls)
                self.after(0, lambda n=missing_calls: self._update_chat(
                    f"[System] Auto-completed {n} incomplete XML tag(s).\n",
                    "system",
                ))

        has_tool_output_echo = bool(
            re.search(r'\[(?:READ_FILE|TERMINAL)_(?:RESULT|FAILURE)\]', full_response, re.IGNORECASE)
        )
        if (
            intent_allows_legacy_action_parsing
            and not all_files
            and not search_replace_ops
            and not terminal_commands
            and not read_files
            and not has_tool_output_echo
        ):
            has_write_file_marker = bool(re.search(r'\bWRITE_FILE\b', full_response))
            pattern1 = r'WRITE_FILE:\s*([^\n\s]+)\s*\n(?:---)?\n?(.*?)(?:\n---|\n(?=WRITE_FILE:|SEARCH_REPLACE:|READ_FILE:|$))'
            for match in re.finditer(pattern1, full_response, re.DOTALL):
                filename = re.sub(r'[\*\`\'\"]', '', match.group(1).strip())
                content = match.group(2).strip()
                if filename and content and len(content) > 10:
                    all_files[filename] = content

            pattern2 = r'WRITE_FILE\s*\n?\{\s*"file_path"\s*:\s*"([^"]+)"\s*,\s*"content"\s*:\s*"((?:[^"\\]|\\.)*)"\s*\}'
            for match in re.finditer(pattern2, full_response, re.DOTALL):
                filename = re.sub(r'[\*\`\'\"]', '', match.group(1).strip())
                content = match.group(2).replace('\\n', '\n').replace('\\"', '"').replace('\\\\', '\\')
                if filename and content and len(content) > 10:
                    all_files[filename] = content

            if has_write_file_marker:
                pattern_md = r'`([^`]+\.[a-z0-9]+)`\s*\n```(?:\w+)?\n(.*?)\n```'
                for match in re.finditer(pattern_md, full_response, re.DOTALL | re.IGNORECASE):
                    filename, content = match.groups()
                    if filename not in all_files:
                        all_files[filename] = content

                if not all_files:
                    code_blocks = list(re.finditer(r'```(?:\w+)?\n(.*?)\n```', full_response, re.DOTALL))
                    for block in code_blocks:
                        content = block.group(1).strip()
                        pos = block.start()
                        before_text = full_response[max(0, pos - 300):pos]
                        filename_matches = re.findall(
                            r'\b([a-zA-Z0-9_\-\.]+\.(?:html|css|js|py|json|md|txt|env))\b',
                            before_text,
                        )
                        if filename_matches:
                            filename = filename_matches[-1]
                            if filename not in all_files:
                                all_files[filename] = content
                                logging.info(f"🎯 Last Resort: Found {filename} before code block")

                if not all_files:
                    html_blocks = list(re.finditer(r'```html\s*\n(.*?)\n```', full_response, re.DOTALL | re.IGNORECASE))
                    if len(html_blocks) == 1:
                        html_content = html_blocks[0].group(1).strip()
                        if ("<!DOCTYPE html" in html_content or "<html" in html_content.lower()) and "</html>" in html_content.lower():
                            all_files["index.html"] = html_content

            todo_pattern = r'TODO_LIST\n(?:---)?\n?(.*?)(?:\n---|\n(?=WRITE_FILE:|SEARCH_REPLACE:|READ_FILE:)|$)'
            todo_match = re.search(todo_pattern, full_response, re.DOTALL)
            if todo_match:
                todo_lists.append(todo_match.group(1).strip())

        if all_files or search_replace_ops or terminal_commands or read_files or todo_lists:
            return full_response, False

        actionable = False
        try:
            actionable = bool(re.search(r'<(?:call|invoke)\s+name=["\'](?:WRITE_FILE|SEARCH_REPLACE|TERMINAL|run_command|PYTHON_SANDBOX|READ_FILE|BATCH_SEARCH_REPLACE|LIST_FILES|GIT_STATUS|GIT_DIFF|RUN_TESTS)["\']', full_response, re.IGNORECASE))
        except Exception:
            actionable = False
        logging.info(f"🔍 Actionable check: {actionable}, XML calls found: {len(xml_calls)}")

        # Strip TASK_COMPLETED tags so tool names inside their text don't false-trigger legacy parsing
        _response_for_legacy_check = re.sub(
            r'<TASK_COMPLETED\b[^>]*>.*?</TASK_COMPLETED>|<TASK_COMPLETED\b[^>]*/>|\[TASK_COMPLETED\].*?\[/TASK_COMPLETED\]',
            '',
            full_response,
            flags=re.DOTALL | re.IGNORECASE,
        )
        has_legacy_substring = (
            ("WRITE_FILE" in _response_for_legacy_check)
            or ("SEARCH_REPLACE" in _response_for_legacy_check)
            or ("run_command" in _response_for_legacy_check)
            or (bool(re.search(r'\bTERMINAL\b', _response_for_legacy_check)) and not has_tool_output_echo)
            or ("PYTHON_SANDBOX" in _response_for_legacy_check)
            or ("BATCH_SEARCH_REPLACE" in _response_for_legacy_check)
            or ("LIST_FILES" in _response_for_legacy_check)
            or ("GIT_STATUS" in _response_for_legacy_check)
            or ("GIT_DIFF" in _response_for_legacy_check)
            or ("RUN_TESTS" in _response_for_legacy_check)
        )
        if actionable or (intent_allows_legacy_action_parsing and has_legacy_substring and not has_tool_output_echo):
            if missing_calls > 0:
                logging.info("🔄 Retrying XML parsing after auto-completion...")
                xml_calls_retry = list(re.finditer(xml_call_pattern, full_response, re.DOTALL | re.IGNORECASE))
                if xml_calls_retry:
                    logging.info(f"✅ Found {len(xml_calls_retry)} XML calls after auto-completion")
                    for call_match in xml_calls_retry:
                        tool_name = call_match.group(1).upper()
                        inner_content = call_match.group(2)

                        params = {}
                        for param_match in re.finditer(xml_param_pattern, inner_content, re.DOTALL | re.IGNORECASE):
                            param_name = param_match.group(1)
                            param_value = decode_base64_content(param_match.group(2).strip())
                            params[param_name] = param_value

                        if tool_name == "WRITE_FILE" and "file_path" in params and "content" in params:
                            all_files[params["file_path"]] = params["content"]
                        elif tool_name == "SEARCH_REPLACE" and "file_path" in params and "search" in params and "replace" in params:
                            search_replace_ops.append(params)
                        elif tool_name in ("TERMINAL", "run_command") and "command" in params:
                            terminal_commands.append(params["command"])

            if all_files or search_replace_ops or terminal_commands or read_files or todo_lists:
                return full_response, False

            if blocked_actions_by_intent:
                blocked_tools = ", ".join(sorted({item[0] for item in blocked_actions_by_intent}))
                blocked_intent = str(intent_policy.get('intent', 'unknown') or 'unknown')
                self.after(0, lambda bt=blocked_tools, bi=blocked_intent: self._update_chat(
                    f"ℹ️ Action commands parsed but blocked by intent policy ({bi}): {bt}.\n",
                    "system",
                ))

                has_terminal_block = any(item[0] in {"TERMINAL", "RUN_COMMAND"} for item in blocked_actions_by_intent)
                if has_terminal_block and blocked_intent == 'analyze_explain':
                    recovery_prompt = self._build_task_followup_prompt(
                        "Terminal blocked by analyze intent.",
                        "Analyze mode active. Use READ_FILE on relevant project files and produce the analysis report instead of TERMINAL.",
                    )
                    self._start_continuation_thread(
                        lambda p=recovery_prompt: self._ai_chat_task(p),
                        "analyze_intent_terminal_block_recovery",
                    )
                return full_response, True

            # Guard: if all XML calls are complete and only for tools handled by the main parser,
            # don't emit an error — the main path already processed them.
            if xml_calls and missing_calls == 0:
                _main_only_tools = {
                    "PYTHON_SANDBOX", "READ_FILE", "BATCH_SEARCH_REPLACE", "SEARCH_SYMBOL",
                    "FIND_REFERENCES", "AST_QUERY", "SURPRISE_DETECTOR", "WHY_TOOL", "PROOF_TOOL", "SIDE_EFFECT_TRACKER",
                    "LIST_FILES", "GIT_STATUS", "GIT_DIFF", "RUN_TESTS",
                }
                _all_tool_names = [
                    call.group(1).upper() for call in xml_calls if call.group(1)
                ]
                _has_non_main_tool = any(t not in _main_only_tools for t in _all_tool_names)
                if not _has_non_main_tool:
                    return full_response, False

            self.after(0, lambda: self._update_chat(
                "\n[An action command was detected but could not be applied because the format is invalid/incomplete.]\n",
                "error",
            ))
            return full_response, True

        return full_response, False

    def _schedule_remaining_task_followup(self: Any, full_response: str) -> bool:
        """Schedule a follow-up when work progressed but unfinished TODO items remain."""
        if getattr(self, '_continuation_spawned', False):
            return False
        if getattr(self, '_continuation_stop_requested', False):
            return False
        # In pure chat intent, do not push task/reminder messages; let the
        # assistant respond conversationally.
        try:
            _intent_state = getattr(self, '_last_detected_intent', {}) or {}
            if str(_intent_state.get('primary_intent') or '').strip().lower() == 'chat':
                self._consecutive_prose_turns = 0
                return False
        except Exception:
            pass
        completion_state: CompletionTurnState | None = ensure_turn_runtime_state(self).completion_state
        blocked_completion_payload: dict[str, object] = {}
        completion_blocked_with_remaining = bool(
            completion_state is not None and completion_state.blocked_remaining_tasks
        )
        if extract_all_tasks_completed_message(full_response) is not None and not completion_blocked_with_remaining:
            return False
        if completion_blocked_with_remaining and completion_state is not None:
            blocked_completion_payload = completion_state.get_blocked_payload()
            completion_state.consume_blocked_signal()
            logging.info(
                "Remaining-task followup scheduling after blocked <ALL_TASKS_COMPLETED> signal"
            )
        if getattr(self, '_is_orchestration_blocking_disabled', lambda: False)():
            todo_widget = self._get_active_todo_widget()
            if not todo_widget or not getattr(todo_widget, 'current_list', None):
                return False

            tasks = todo_widget.current_list.get('items', []) or []
            remaining_tasks = [task for task in tasks if not task.get('completed', False)]
            if not remaining_tasks:
                return False

            followup_prompt = self._build_task_followup_prompt(
                "Continue.",
                "Experimental unblocked mode is active. Continue from the current state and apply the next necessary step.",
            )

            def _continue_remaining_tasks() -> None:
                try:
                    if getattr(self, '_continuation_stop_requested', False):
                        logging.info("Remaining-task followup cancelled - explicit stop requested")
                        return
                    self._clear_followup_locked_target_file()
                    self.ai_engine.stop_event.clear()
                    self._ai_chat_task(followup_prompt)
                except Exception as error:
                    logging.error(f"Remaining-task followup error: {error}")

            return self._start_delayed_continuation(_continue_remaining_tasks, "remaining_tasks", delay_ms=1000)

        stale_duplicate_retry = self._turn_has_stale_duplicate_retries()
        no_op_skip_files = sorted(
            {
                str(path or '').strip()
                for path in (getattr(self, '_no_op_skip_files_this_turn', set()) or set())
                if str(path or '').strip()
            }
        )
        search_replace_miss_files = sorted(
            {
                str(path or '').strip()
                for path in (getattr(self, '_search_replace_miss_files_this_turn', set()) or set())
                if str(path or '').strip()
            }
        )
        accepted_presynced_tasks = 0
        try:
            accepted_presynced_tasks = int(
                self._accept_supported_remaining_tasks_for_completion_signal(current_task_only=True) or 0
            )
        except Exception as sync_err:
            logging.debug(f"Remaining-task followup pre-sync skipped: {sync_err}")
        if accepted_presynced_tasks > 0:
            add_accepted_no_change_task_completions(self, accepted_presynced_tasks)
        recoverable_no_op_turn = bool(no_op_skip_files) and not self._is_system_followup_active()
        recoverable_search_replace_miss = bool(search_replace_miss_files)
        accepted_no_change = ensure_turn_runtime_state(self).accepted_no_change_task_completions > 0
        should_stop_validation_noop, validation_noop_reason = self._should_stop_validation_noop_followup()
        if should_stop_validation_noop:
            logging.warning(f"⛔ Validation no-op followup blocked: {validation_noop_reason}")
            self.after(0, lambda m=validation_noop_reason: self._update_chat(f"⛔ {m}\n", "warning"))
            self._continuation_stop_requested = True
            self.after(0, lambda: self._enable_chat_input())
            return False
        ai_had_tool_calls = bool(
            re.search(r'<invoke\s+name="(?:TERMINAL|READ_FILE|WRITE_FILE|SEARCH_REPLACE|PYTHON_SANDBOX|LIST_FILES|GIT_STATUS|GIT_DIFF|RUN_TESTS)"', str(full_response or ''), re.IGNORECASE)
        )
        ai_had_task_completions = bool(
            re.search(r'<TASK_COMPLETED\b', str(full_response or ''), re.IGNORECASE)
        )
        recoverable_read_result_echo = bool(
            not ai_had_tool_calls
            and not ai_had_task_completions
            and re.search(r'\[READ_FILE_RESULT\]', str(full_response or ''), re.IGNORECASE)
        )
        recoverable_terminal_result_echo = bool(
            not ai_had_tool_calls
            and not ai_had_task_completions
            and re.search(r'\[TERMINAL_RESULT\]', str(full_response or ''), re.IGNORECASE)
        )
        # Scan recent chat history because [PYTHON_SANDBOX_RESULT] is injected by the system after the AI response
        _recent_chat_text = ""
        try:
            _recent_chat_text = "\n".join(
                str(m.get("content", "")) for m in getattr(self, "chat_messages", [])[-8:]
            )
        except Exception:
            pass
        recoverable_sandbox_result_echo = bool(
            not ai_had_task_completions
            and "[PYTHON_SANDBOX_RESULT]" in _recent_chat_text
        )
        response_text = str(full_response or '')
        # Language-aware terminal-wait echo detection
        from core.i18n_task_keywords import detect_task_language, task_text_matches_category
        _wait_lang = detect_task_language(response_text)
        _has_terminal_wait_kw = task_text_matches_category(response_text, _wait_lang, "terminal_wait")
        _has_running_emoji = bool(re.search(r'✅\s*Running', response_text, re.IGNORECASE))
        terminal_wait_text = _has_terminal_wait_kw or _has_running_emoji
        recoverable_terminal_wait_echo = bool(
            not ai_had_tool_calls
            and not ai_had_task_completions
            and terminal_wait_text
        )
        metrics = getattr(self, '_turn_quality_metrics', {}) or {}
        had_any_progress = bool(
            metrics.get('actual_changes', 0)
            or metrics.get('read_operations', 0)
            or metrics.get('system_blocked_progress', 0)
            or ai_had_tool_calls
            or ai_had_task_completions
            or recoverable_terminal_result_echo
            or recoverable_read_result_echo
            or recoverable_terminal_wait_echo
            or recoverable_sandbox_result_echo
        )
        force_prose_recovery_followup = False
        if (
            not had_any_progress
            and not stale_duplicate_retry
            and not accepted_no_change
            and not recoverable_no_op_turn
            and not recoverable_search_replace_miss
            and not recoverable_read_result_echo
            and not recoverable_terminal_wait_echo
            and not recoverable_terminal_result_echo
            and not recoverable_sandbox_result_echo
        ):
            # Phase 6B: prose-to-tool recovery
            _is_prose = (
                len(response_text.strip()) > 20
                and not ai_had_tool_calls
                and not ai_had_task_completions
            )
            if _is_prose:
                _prose_count = getattr(self, '_consecutive_prose_turns', 0) + 1
                self._consecutive_prose_turns = _prose_count
                if _prose_count >= 2:
                    force_prose_recovery_followup = True
            else:
                self._consecutive_prose_turns = 0
            if not force_prose_recovery_followup:
                return False

        todo_widget = self._get_active_todo_widget()
        if not todo_widget or not getattr(todo_widget, 'current_list', None):
            return False

        tasks = todo_widget.current_list.get('items', []) or []
        if not tasks:
            return False

        remaining_task_entries = [
            (index, task)
            for index, task in enumerate(tasks, start=1)
            if not task.get('completed', False)
        ]
        if not remaining_task_entries:
            return False
        remaining_tasks = [task for _, task in remaining_task_entries]
        next_remaining_index, next_remaining_task = remaining_task_entries[0]

        progress_info = self._get_task_progress_info()
        if not progress_info:
            return False
        # Determine prompt language from the next incomplete task content
        from core.i18n_task_keywords import get_followup_template, detect_task_language
        _next_task_content = str(next_remaining_task.get('content', '')) if next_remaining_task else ''
        prompt_lang = detect_task_language(_next_task_content)
        blocked_final_verification = bool(
            blocked_completion_payload.get('is_verification_task')
            and len(remaining_task_entries) == 1
        )
        _blocked_index_raw = blocked_completion_payload.get('remaining_task_index')
        _blocked_index_candidate: int | str = next_remaining_index or 0
        if isinstance(_blocked_index_raw, (int, str)) and str(_blocked_index_raw).strip():
            _blocked_index_candidate = _blocked_index_raw
        try:
            blocked_verification_index = int(_blocked_index_candidate)
        except (TypeError, ValueError):
            blocked_verification_index = int(next_remaining_index or 0)
        blocked_verification_text = str(
            blocked_completion_payload.get('remaining_task_text') or _next_task_content or ''
        )

        if blocked_final_verification:
            followup_prompt = self._build_task_followup_prompt(
                "Continue executing remaining tasks.",
                get_followup_template(prompt_lang, "blocked_final_verification").format(
                    index=blocked_verification_index,
                    task=blocked_verification_text,
                ),
            )
        elif stale_duplicate_retry:
            duplicate_files = sorted(getattr(self, '_duplicate_write_skips_this_turn', set()) or set())
            _default_file_fallback = {
                "en": "previously completed file",
                "tr": "previously completed file",
                "de": "zuvor abgeschlossene datei",
                "fr": "fichier précédemment terminé",
            }
            duplicate_info = ", ".join(duplicate_files) if duplicate_files else _default_file_fallback.get(prompt_lang, _default_file_fallback["en"])
            followup_prompt = self._build_task_followup_prompt(
                "Proceed to the next task.",
                get_followup_template(prompt_lang, "stale_duplicate_retry").format(files=duplicate_info),
            )
        elif recoverable_no_op_turn:
            no_op_info = ", ".join(no_op_skip_files)
            followup_prompt = self._build_task_followup_prompt(
                "Proceed to the next task.",
                get_followup_template(prompt_lang, "recoverable_no_op_turn").format(files=no_op_info),
            )
        elif recoverable_search_replace_miss:
            miss_info = ", ".join(search_replace_miss_files)
            logging.info(f"Anchor recovery: scheduling re-read for missed SEARCH_REPLACE in {miss_info}")
            miss_anchor_texts_by_file = getattr(self, '_search_replace_miss_anchor_texts', {}) or {}
            miss_anchor_texts = []
            seen_anchor_texts = set()
            for miss_file in search_replace_miss_files:
                for anchor_text in (miss_anchor_texts_by_file.get(miss_file, []) or []):
                    normalized_anchor = re.sub(r'\s+', ' ', str(anchor_text or '').strip())
                    if normalized_anchor and normalized_anchor not in seen_anchor_texts:
                        seen_anchor_texts.add(normalized_anchor)
                        miss_anchor_texts.append(normalized_anchor)
            discovery_pattern = self._build_discovery_keyword_pattern(
                extra_texts=[*miss_anchor_texts, *search_replace_miss_files],
                prioritize_extra_texts=bool(miss_anchor_texts),
            )
            discovery_hint = ""
            if discovery_pattern:
                discovery_hint = (
                    f" If the target file becomes ambiguous again, first use TERMINAL discovery and set the Select-String pattern to \"{discovery_pattern}\"."
                )
                if miss_anchor_texts:
                    discovery_hint += " Derive the pattern from the real literals in the missed anchor text."
            followup_prompt = self._build_task_followup_prompt(
                "Proceed to the next task.",
                get_followup_template(prompt_lang, "recoverable_search_replace_miss").format(
                    files=miss_info, hint=discovery_hint
                ),
            )
        elif recoverable_read_result_echo:
            _recoverable_template = get_followup_template(prompt_lang, "recoverable_read_result_echo")
            if next_remaining_task is not None:
                _recoverable_template += (
                    f" Immediately emit <TASK_COMPLETED index=\"{next_remaining_index}\""
                    f">{next_remaining_task.get('content', '')}</TASK_COMPLETED>, then proceed."
                )
            followup_prompt = self._build_task_followup_prompt(
                "Proceed to the next task.",
                _recoverable_template,
            )
        elif recoverable_terminal_result_echo:
            followup_prompt = self._build_task_followup_prompt(
                "Proceed to the next task.",
                get_followup_template(prompt_lang, "recoverable_terminal_result_echo"),
            )
        elif recoverable_sandbox_result_echo:
            followup_prompt = self._build_task_followup_prompt(
                "Proceed to the next task.",
                get_followup_template(prompt_lang, "recoverable_sandbox_result_echo"),
            )
        elif recoverable_terminal_wait_echo:
            followup_prompt = self._build_task_followup_prompt(
                "Proceed to the next task.",
                get_followup_template(prompt_lang, "recoverable_terminal_wait_echo"),
            )
        elif accepted_no_change:
            followup_prompt = self._build_task_followup_prompt(
                "Proceed to the next task.",
                get_followup_template(prompt_lang, "accepted_no_change"),
            )
        else:
            followup_prompt = self._build_task_followup_prompt(
                "Continue executing remaining tasks.",
                get_followup_template(prompt_lang, "default_continue"),
            )

        def _continue_remaining_tasks() -> None:
            try:
                if getattr(self, '_continuation_stop_requested', False):
                    logging.info("Remaining-task followup cancelled - explicit stop requested")
                    return
                self._clear_followup_locked_target_file()
                self.ai_engine.stop_event.clear()
                self._ai_chat_task(followup_prompt)
            except Exception as error:
                logging.error(f"Remaining-task followup error: {error}")

        return self._start_delayed_continuation(_continue_remaining_tasks, "remaining_tasks", delay_ms=1000)
