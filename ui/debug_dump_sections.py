"""Debug dump section builders extracted from main_window._write_debug_dump.

Splitting these out fixes Pyright "code is too complex to analyze" on the
monolithic dump method and makes individual sections easier to maintain.
"""

from __future__ import annotations

import json
import os
import re
from collections.abc import Callable
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ui.main_window import MainWindow


def _get_lock_or_nullcontext(obj, attr_name: str):
    """Return the lock if it exists and is not None, else a no-op context manager."""
    lock = getattr(obj, attr_name, None)
    if lock is not None:
        return lock
    import contextlib
    return contextlib.nullcontext()


def _safe_append(lines: list[str], label: str, fn, default: str = "(error)") -> None:
    """Execute *fn* and append its result lines, catching errors gracefully."""
    try:
        result = fn()
        if isinstance(result, list):
            lines.extend(result)
        elif isinstance(result, str):
            lines.append(result)
    except Exception as exc:
        lines.append(f"  ({label} error: {exc})")


# ---------------------------------------------------------------------------
# Section builders – each returns a list[str] of lines for its heading.
# ---------------------------------------------------------------------------

def build_header(main: MainWindow) -> list[str]:
    from datetime import datetime
    from core.update_checker import UpdateChecker
    lines: list[str] = []
    lines.append("=" * 80)
    lines.append(f"VATO DEBUG DUMP — {datetime.now().isoformat()}")
    lines.append(f"Version: {UpdateChecker.CURRENT_VERSION}")
    lines.append("=" * 80)
    return lines


def build_active_request(main: MainWindow) -> list[str]:
    lines: list[str] = ["\n--- ACTIVE USER REQUEST ---"]
    orig = getattr(main, "_original_user_request", None)
    lines.append(f"  {orig if orig else '(none)'}")
    return lines


def build_attached_image(main: MainWindow) -> list[str]:
    lines: list[str] = ["\n--- ATTACHED IMAGE ---"]
    lines.append(f"  has_attached_image: {bool(getattr(main, 'attached_image_b64', None))}")
    preview = getattr(main, "attached_image_preview", None)
    lines.append(f"  has_preview: {bool(preview)}")
    return lines


def build_settings_snapshot(main: MainWindow) -> list[str]:
    lines: list[str] = ["\n--- SETTINGS SNAPSHOT ---"]
    try:
        from core.settings_manager import settings_manager
        sobj = getattr(settings_manager, "settings", None)
        chat_role = (
            main._get_selected_chat_role_selection()
            if hasattr(main, "_get_selected_chat_role_selection")
            else "?"
        )
        last_intent = getattr(main, "_last_detected_intent", {}) or {}
        intent_mode = last_intent.get("mode", "?")
        ae = getattr(main, "ai_engine", None)
        _stream_val = getattr(ae, "_last_stream_param", None) if ae else None
        is_streaming = "True" if _stream_val is True else "False" if _stream_val is False else "Unknown"
        lines.append(f"  chat_role: {chat_role}")
        lines.append(f"  intent_mode: {intent_mode}")
        _model = getattr(sobj, 'ai_model', '?') or '?'
        lines.append(f"  ai_model: {_model}")
        lines.append(f"  temperature: {getattr(sobj, 'ai_temperature', '?')}")
        lines.append(f"  streaming: {is_streaming}")
        _auto = getattr(sobj, 'remote_auto_model_enabled', False)
        lines.append(f"  auto_model: {_auto}")
        # Effective values: model-specific dict overrides generic setting
        _ctx_dict = getattr(sobj, 'model_context_lengths', {}) or {}
        _max_dict = getattr(sobj, 'model_max_tokens', {}) or {}
        _eff_ctx = _ctx_dict.get(_model) or _ctx_dict.get('Auto Model 1') or _ctx_dict.get('Auto Model') or getattr(sobj, 'ai_context_length', '?')
        _eff_max = _max_dict.get(_model) or _max_dict.get('Auto Model 1') or _max_dict.get('Auto Model') or getattr(sobj, 'ai_max_tokens', '?')
        lines.append(f"  context_length: {_eff_ctx} (effective)")
        lines.append(f"  max_tokens: {_eff_max} (effective)")
        lines.append("  workers: (runtime)")
        lines.append("  tool_concurrent: (runtime)")
        lines.append("  net_timeout: (runtime)")
        lines.append("  adaptive_mode: (runtime)")
    except Exception as exc:
        lines.append(f"  (error reading settings: {exc})")
    return lines


def build_remote_config(main: MainWindow) -> list[str]:
    lines: list[str] = ["\n--- REMOTE CONFIG ---"]
    try:
        from core.settings_manager import settings_manager
        sobj = getattr(settings_manager, "settings", None)
        ae = getattr(main, "ai_engine", None)
        _model = getattr(ae, 'model_name', '?') if ae else '?'
        _ctx_dict = getattr(sobj, 'model_context_lengths', {}) or {} if sobj else {}
        _max_dict = getattr(sobj, 'model_max_tokens', {}) or {} if sobj else {}
        _eff_ctx = _ctx_dict.get(_model) or _ctx_dict.get('Auto Model 1') or _ctx_dict.get('Auto Model')
        _eff_max = _max_dict.get(_model) or _max_dict.get('Auto Model 1') or _max_dict.get('Auto Model')
        _eff_temp = getattr(sobj, 'ai_temperature', None) if sobj else None
        if ae:
            rc = getattr(ae, "_remote_config_cache", None)
            if rc and isinstance(rc, dict):
                for k, v in rc.items():
                    lines.append(f"  {k}: {v}")
            else:
                lines.append("  (no persistent cache)")
                lines.append(f"  live_model: {_model}")
                lines.append(f"  live_context_length: {_eff_ctx if _eff_ctx else '(not set)'}")
                lines.append(f"  live_max_tokens: {_eff_max if _eff_max else '(not set)'}")
                lines.append(f"  live_temperature: {_eff_temp if _eff_temp else '(not set)'}")
        else:
            lines.append("  (no ai_engine)")
    except Exception as exc:
        lines.append(f"  (error: {exc})")
    return lines


def build_problems(main: MainWindow) -> list[str]:
    lines: list[str] = ["\n--- PROBLEMS / DIAGNOSTICS ---"]
    try:
        problems = getattr(main, "problems", []) or []
        lines.append(f"  active_problem_count: {len(problems)}")
        for p in problems[:20]:
            lines.append(f"  - {p}")
        if len(problems) > 20:
            lines.append(f"  ... ({len(problems) - 20} more)")
    except Exception as exc:
        lines.append(f"  (error: {exc})")
    return lines


def build_explorer(main: MainWindow) -> list[str]:
    lines: list[str] = ["\n--- EXPLORER ---"]
    try:
        sel = getattr(main, "_last_explorer_selection", None)
        lines.append(f"  selected_path: {sel or '(none)'}")
        fm = getattr(main, "file_manager", None)
        lines.append(f"  current_file: {getattr(fm, 'current_file', '?') if fm else '(no fm)'}")
    except Exception as exc:
        lines.append(f"  (error: {exc})")
    return lines


def build_ai_cache(main: MainWindow) -> list[str]:
    lines: list[str] = ["\n--- AI CACHE ---"]
    try:
        ae = getattr(main, "ai_engine", None)
        if ae:
            cache = getattr(ae, "cache", None)
            if cache:
                try:
                    csize = len(cache)
                    lines.append(f"  size: {csize}")
                    recent_keys = list(getattr(cache, "keys", lambda: [])())[-10:]
                    for k in recent_keys:
                        lines.append(f"  key: {k[:60]}...")
                except Exception:
                    lines.append(f"  cache: {type(cache)}")
            else:
                lines.append("  (no cache)")
        else:
            lines.append("  (no ai_engine)")
    except Exception as exc:
        lines.append(f"  (error: {exc})")
    return lines


def build_api_usage_metrics(main: MainWindow) -> list[str]:
    lines: list[str] = ["\n--- API USAGE METRICS (last request) ---"]
    try:
        ae = getattr(main, "ai_engine", None)
        if ae:
            usage = getattr(ae, "_last_api_usage", {}) or {}
            if usage:
                provider = usage.get("provider", "unknown")
                lines.append(f"  provider: {provider}")
                pt = usage.get("prompt_tokens")
                ct = usage.get("completion_tokens")
                tt = usage.get("total_tokens")
                if pt is not None:
                    lines.append(f"  prompt_tokens: {pt}")
                if ct is not None:
                    lines.append(f"  completion_tokens: {ct}")
                if tt is not None:
                    lines.append(f"  total_tokens: {tt}")
                hit = usage.get("prompt_cache_hit_tokens")
                miss = usage.get("prompt_cache_miss_tokens")
                ctotal = usage.get("prompt_cache_total_tokens")
                ratio = usage.get("cache_hit_ratio")
                if hit is not None or miss is not None:
                    lines.append(f"  prompt_cache_hit_tokens: {hit}")
                    lines.append(f"  prompt_cache_miss_tokens: {miss}")
                    lines.append(f"  prompt_cache_total_tokens: {ctotal}")
                    lines.append(f"  cache_hit_ratio: {ratio}%")
                reasoning = usage.get("reasoning_content")
                if reasoning is not None:
                    preview = reasoning[:200].replace("\n", " ")
                    lines.append(f"  reasoning_content_preview: {preview}...")
            else:
                lines.append("  (no usage data yet)")
        else:
            lines.append("  (no ai_engine)")
    except Exception as exc:
        lines.append(f"  (error: {exc})")
    return lines


def build_performance(main: MainWindow) -> list[str]:
    lines: list[str] = ["\n--- PERFORMANCE ---"]
    try:
        perf = getattr(main, "_last_performance_alert", None)
        lines.append(f"  last_alert: {perf if perf else '(none)'}")
        from core.settings_manager import get_setting as _get_setting
        threshold = int(_get_setting("response_time_threshold", 15000))
        lines.append(f"  threshold_ms: {threshold}")
    except Exception:
        pass
    return lines


def build_chat_history(main: MainWindow) -> list[str]:
    lines: list[str] = ["\n--- CHAT HISTORY ---"]
    for idx, msg in enumerate(getattr(main, "chat_messages", []) or []):
        role = msg.get("role", "?")
        content = str(msg.get("content", "") or "")[:3000]
        reasoning = msg.get("reasoning_content")
        if reasoning:
            content += f" | reasoning: {str(reasoning)[:200]}..."
        lines.append(
            f"[{idx}] {role}: {content[:500]}{'...' if len(content) > 500 else ''}"
        )
    return lines


def build_system_prompt(main: MainWindow) -> list[str]:
    lines: list[str] = ["\n--- SYSTEM PROMPT (what AI sees) ---"]
    try:
        if hasattr(main, "ai_engine") and main.ai_engine:
            sys_prompt = main.ai_engine.get_system_prompt()
            lines.append(str(sys_prompt or "")[:5000])
        else:
            lines.append("  (no ai_engine)")
    except Exception as exc:
        lines.append(f"  (error: {exc})")
    return lines


def build_prompt_bundle(main: MainWindow) -> list[str]:
    lines: list[str] = ["\n--- TASK RUN PROMPT BUNDLE ---"]
    bundle = getattr(main, "_last_prompt_bundle", None)
    prepended = getattr(main, "_last_prepended_prompts", None)
    if bundle is None:
        lines.append("  (no task run recorded yet)")
        return lines
    lines.append(f"  bundle_names: {bundle}")
    lines.append(
        f"  structured_adversarial_test_system active: {'yes' if 'structured_adversarial_test_system' in bundle else 'no'}"
    )
    lines.append(
        f"  prepended_prompts: {prepended if prepended else '(none)'}"
    )
    return lines


def build_ai_raw_response(main: MainWindow) -> list[str]:
    lines: list[str] = ["\n--- LAST AI RAW RESPONSE ---"]
    raw_resp = getattr(main, "_last_ai_raw_response", "")
    if raw_resp:
        lines.append(f"  length: {len(raw_resp)}")
        lines.append(f"  first_2000_chars: {raw_resp[:2000]!r}")
        lines.append(f"  last_1000_chars: {raw_resp[-1000:]!r}")
    else:
        lines.append("  (not captured this session)")
    return lines


def build_ai_sanitized_response(main: MainWindow) -> list[str]:
    lines: list[str] = ["\n--- LAST AI SANITIZED RESPONSE ---"]
    san_resp = getattr(main, "_last_ai_sanitized_response", "")
    if san_resp:
        lines.append(f"  length: {len(san_resp)}")
        lines.append(f"  first_2000_chars: {san_resp[:2000]!r}")
        lines.append(f"  last_1000_chars: {san_resp[-1000:]!r}")
    else:
        lines.append("  (not captured this session)")
    return lines


def build_xml_parsing(main: MainWindow) -> list[str]:
    lines: list[str] = ["\n--- XML PARSING RESULTS ---"]
    try:
        from core.atomic_response_parser import XML_CALL_RE
        san_resp = getattr(main, "_last_ai_sanitized_response", "")
        if san_resp:
            call_matches = XML_CALL_RE.findall(san_resp)
            lines.append(f"  call_matches: {len(call_matches)}")
            actionable = bool(call_matches)
            lines.append(f"  actionable_detected: {actionable}")
        else:
            lines.append("  (no sanitized response to parse)")
    except Exception as exc:
        lines.append(f"  (error parsing: {exc})")
    return lines


def build_intent(main: MainWindow) -> list[str]:
    lines: list[str] = ["\n--- LAST DETECTED INTENT ---"]
    intent = getattr(main, "_last_detected_intent", None)
    if intent:
        for k, v in intent.items():
            lines.append(f"  {k}: {v}")
    else:
        lines.append("  (none)")
    return lines


def build_request_spec(main: MainWindow) -> list[str]:
    lines: list[str] = ["\n--- REQUEST SPEC ---"]
    spec = getattr(main, "_active_request_spec", None)
    if spec:
        try:
            for k, v in vars(spec).items():
                lines.append(f"  {k}: {v}")
        except Exception:
            lines.append(f"  {spec}")
    else:
        lines.append("  (none)")
    return lines


def build_orchestration(main: MainWindow) -> list[str]:
    lines: list[str] = ["\n--- ORCHESTRATION ---"]
    lines.append(f"  _current_orchestration_mode: {getattr(main, '_current_orchestration_mode', '?')}")
    lines.append(f"  _orchestration_turn_index: {getattr(main, '_orchestration_turn_index', 0)}")
    mode = getattr(main, "_current_orchestration_mode", "?")
    lines.append(f"  mode: {mode}")
    # Phase 5: adaptive orchestrator state
    try:
        ao = getattr(main, "_adaptive_orchestrator", None)
        if ao:
            adj = ao.get_prompt_adjustments()
            lines.append(f"  adaptive_guidance_style: {adj.get('guidance_style', 'none')}")
            lines.append(f"  adaptive_preferred_tool: {adj.get('preferred_edit_tool', 'none')}")
            lines.append(f"  adaptive_repair_focus: {adj.get('repair_focus', 'none')}")
    except Exception:
        pass
    return lines


def build_followup_state(main: MainWindow) -> list[str]:
    lines: list[str] = ["\n--- FOLLOWUP STATE ---"]
    try:
        from ui.main_window_followups_mixin import ensure_followup_state
        fs = ensure_followup_state(main)
        lines.append(f"  is_system: {getattr(fs, 'is_system', False)}")
        lines.append(f"  followup_type: {getattr(fs, 'followup_type', '')}")
        lines.append(f"  continuation_reason: {getattr(fs, 'continuation_reason', '')}")
        lines.append(f"  locked_target_file: {getattr(fs, 'locked_target_file', '')}")
        crf = list(getattr(fs, "carried_read_files", []) or [])
        lines.append(f"  carried_read_files_count: {len(crf)}")
        if crf:
            for f in crf[:10]:
                lines.append(f"    {f}")
        crr = list(getattr(fs, "carried_read_ranges", []) or [])
        lines.append(f"  carried_read_ranges_count: {len(crr)}")
    except Exception as exc:
        lines.append(f"  (error: {exc})")
    return lines


def build_todo_tracker(main: MainWindow) -> list[str]:
    lines: list[str] = ["\n--- TODO / TASK TRACKER ---"]
    todo_widget = getattr(main, "chat_todo_widget", None) or getattr(main, "todo_widget", None)
    if todo_widget and hasattr(todo_widget, "current_list") and todo_widget.current_list:
        try:
            tlist = todo_widget.current_list
            if isinstance(tlist, dict):
                title = str(tlist.get("title", "") or "?")
                tasks = list(tlist.get("items", []) or [])
            else:
                title = str(getattr(tlist, "title", "") or "?")
                tasks = list(getattr(tlist, "items", []) or [])
            lines.append(f"  list_name: {title}")
            lines.append(f"  total_tasks: {len(tasks)}")
            for i, t in enumerate(tasks):
                if isinstance(t, dict):
                    done = bool(t.get("completed", False))
                    text = str(t.get("content", "?"))[:80]
                    lifecycle = t.get("lifecycle") or {}
                else:
                    done = getattr(t, "completed", False)
                    text = str(getattr(t, "content", getattr(t, "text", "?")))[:80]
                    lifecycle = getattr(t, "lifecycle", None) or {}
                phase = lifecycle.get("phase", "N/A") if lifecycle else "N/A"
                has_mut = lifecycle.get("_has_seen_mutation", False) if lifecycle else False
                mut_flag = "M" if has_mut else "."
                lines.append(f"    [{i}] {'[x]' if done else '[ ]'} {text}  (phase={phase} mut={mut_flag})")
        except Exception as exc:
            lines.append(f"  (error reading todo: {exc})")
    else:
        lines.append("  (no active todo list)")
    return lines


def build_session_memory(main: MainWindow) -> list[str]:
    lines: list[str] = ["\n--- SESSION MEMORY ---"]
    try:
        sm = getattr(main, "ai_engine", None)
        session_mem = getattr(sm, "session_memory", None) if sm else None
        if session_mem:
            entries = getattr(session_mem, "entries", []) or []
            lines.append(f"  entry_count: {len(entries)}")
            _sml = getattr(session_mem, "_lock", None)
            lines.append(
                f"  lock_status: {'ACQUIRED' if _sml and _sml.locked() else 'released'}"
            )
            for e in entries[-5:]:
                # Try common attributes; if all empty, fall back to __dict__ or repr
                etype = str(getattr(e, "type", "") or "")
                etarget = str(getattr(e, "target", "") or "")
                estatus = str(getattr(e, "status", "") or "")
                enote = str(getattr(e, "note", "") or "")
                if not any((etype, etarget, estatus, enote)):
                    # Fallback: show the object's __dict__ or repr
                    d = getattr(e, "__dict__", None)
                    if d:
                        summary = " ".join(f"{k}={str(v)[:30]}" for k, v in d.items())
                    else:
                        summary = repr(e)[:120]
                    lines.append(f"    {summary}")
                else:
                    lines.append(
                        f"    [{etype or '?'}] target={etarget[:60]} status={estatus[:40]} note={enote[:60]}"
                    )
        else:
            lines.append("  (no session_memory)")
    except Exception as exc:
        lines.append(f"  (error: {exc})")
    return lines


def build_task_written_files(main: MainWindow) -> list[str]:
    lines: list[str] = ["\n--- TASK WRITTEN FILES ---"]
    written = sorted(getattr(main, "_task_written_files", set()) or set())
    if written:
        for wf in written:
            lines.append(f"  {wf}")
    else:
        lines.append("  (none)")
    lines.append("\n--- LAST TURN WRITTEN FILES ---")
    last_written = sorted(getattr(main, "_last_turn_written_files", set()) or set())
    if last_written:
        for wf in last_written:
            lines.append(f"  {wf}")
    else:
        lines.append("  (none)")
    lines.append("\n--- TASK WRITTEN FILE CONTENT HASHES ---")
    try:
        _hash_store = getattr(main, "_task_written_file_hashes", None)
        _items = list(_hash_store.items()) if _hash_store is not None else []
    except Exception:
        _items = []
    if _items:
        for _path, _hash in sorted(_items):
            lines.append(f"  {_path}: {_hash[:8]}...")
    else:
        lines.append("  (none)")
    lines.append("\n--- LAST TURN WRITTEN FILE CONTENT HASHES ---")
    try:
        _last_hash_store = getattr(main, "_last_turn_written_file_hashes", None)
        _last_hashes = dict(_last_hash_store) if _last_hash_store is not None else {}
    except Exception:
        _last_hashes = {}
    if _last_hashes:
        for _path, _hash in sorted(_last_hashes.items()):
            lines.append(f"  {_path}: {_hash[:8]}...")
    else:
        lines.append("  (none)")
    return lines


def build_read_history(main: MainWindow) -> list[str]:
    lines: list[str] = ["\n--- RECENT READ HISTORY (cross-turn) ---"]
    rh = getattr(main, "_debug_read_history", []) or []
    if rh:
        for sig, files in rh[-30:]:
            files_str = ", ".join(files) if files else "(none)"
            lines.append(f"  sig={sig} files=[{files_str}]")
    else:
        lines.append("  (none)")
    return lines


def build_terminal_history(main: MainWindow) -> list[str]:
    lines: list[str] = ["\n--- RECENT TERMINAL HISTORY (cross-turn) ---"]
    with _get_lock_or_nullcontext(main, "_terminal_history_lock"):
        th = list(getattr(main, "_debug_terminal_history", []) or [])
    if th:
        for sig, cmd in th[-30:]:
            lines.append(f"  sig={sig} cmd={cmd[:80]}")
    else:
        lines.append("  (none)")
    return lines


def build_terminal_loop_signatures(main: MainWindow) -> list[str]:
    lines: list[str] = ["\n--- TERMINAL LOOP SIGNATURES ---"]
    with _get_lock_or_nullcontext(main, "_terminal_history_lock"):
        th_sig = list(getattr(main, "_recent_terminal_history", []) or [])
    lines.append(f"  history_length: {len(th_sig)}")
    if th_sig:
        for sig in th_sig[-6:]:
            lines.append(f"    {sig}")
        loop_detected = len(th_sig) >= 3 and len(set(th_sig[-3:])) == 1
        lines.append(f"  loop_detected: {loop_detected}")
    else:
        lines.append("  (none)")
    return lines


def build_terminal_mechanical_block(main: MainWindow) -> list[str]:
    lines: list[str] = ["\n--- TERMINAL MECHANICAL BLOCK ---"]
    cmds = list(getattr(main, '_recent_submitted_terminal_commands', []) or [])
    lines.append(f"  tracked_commands: {len(cmds)}")
    if cmds:
        for c in cmds[-10:]:
            lines.append(f"    {c[:80]}")
    else:
        lines.append("  (none)")
    return lines


def build_read_files_this_turn(main: MainWindow) -> list[str]:
    lines: list[str] = ["\n--- READ FILES THIS TURN ---"]
    rft = sorted(getattr(main, "_read_files_this_turn", set()) or set())
    if rft:
        for rf in rft:
            lines.append(f"  {rf}")
    else:
        lines.append("  (none)")
    return lines


def build_read_ranges_this_turn(main: MainWindow) -> list[str]:
    lines: list[str] = ["\n--- READ RANGES THIS TURN ---"]
    rrt = getattr(main, "_read_ranges_this_turn", {}) or {}
    if rrt:
        for k, v in rrt.items():
            lines.append(f"  {k}: {v}")
    else:
        lines.append("  (none)")
    return lines


def build_last_read_turn_by_file(main: MainWindow) -> list[str]:
    lines: list[str] = ["\n--- LAST READ TURN BY FILE ---"]
    lrbf = getattr(main, "_last_read_turn_by_file", {}) or {}
    if lrbf:
        for k, v in sorted(lrbf.items())[:30]:
            lines.append(f"  {k}: turn={v}")
    else:
        lines.append("  (none)")
    return lines


def build_exact_path_aliases(main: MainWindow) -> list[str]:
    lines: list[str] = ["\n--- EXACT PATH ALIASES ---"]
    epa = getattr(main, "_exact_path_aliases", {}) or {}
    if epa:
        for k, v in sorted(epa.items())[:30]:
            lines.append(f"  {k} -> {v}")
    else:
        lines.append("  (none)")
    return lines


def build_skip_trackers(main: MainWindow) -> list[str]:
    lines: list[str] = ["\n--- SKIP TRACKERS ---"]
    dws = sorted(getattr(main, "_duplicate_write_skips_this_turn", set()) or set())
    lines.append(f"  duplicate_write_skips: {dws or '(none)'}")
    nos = sorted(getattr(main, "_no_op_skip_files_this_turn", set()) or set())
    lines.append(f"  no_op_skip_files: {nos or '(none)'}")
    srm = sorted(getattr(main, "_search_replace_miss_files_this_turn", set()) or set())
    lines.append(f"  search_replace_miss_files: {srm or '(none)'}")
    return lines


def build_block_stall_state(main: MainWindow) -> list[str]:
    lines: list[str] = ["\n--- BLOCK / STALL STATE ---"]
    lines.append(f"  _last_blocked_write_file: {getattr(main, '_last_blocked_write_file', '') or '(none)'}")
    lines.append(f"  _last_blocked_write_reason: {getattr(main, '_last_blocked_write_reason', '') or '(none)'}")
    lines.append(f"  _last_blocked_search_replace_file: {getattr(main, '_last_blocked_search_replace_file', '') or '(none)'}")
    lines.append(f"  _last_blocked_search_replace_reason: {getattr(main, '_last_blocked_search_replace_reason', '') or '(none)'}")
    return lines


def build_file_change_generation(main: MainWindow) -> list[str]:
    lines: list[str] = ["\n--- FILE CHANGE GENERATION ---"]
    with _get_lock_or_nullcontext(main, "_file_change_generation_lock"):
        _fchg = int(getattr(main, "_file_change_generation", 0) or 0)
    lines.append(f"  _file_change_generation: {_fchg}")
    return lines


def build_placeholder_state(main: MainWindow) -> list[str]:
    lines: list[str] = ["\n--- PLACEHOLDER / GAP4 STATE ---"]
    lines.append(f"  _placeholder_followup_state: {getattr(main, '_placeholder_followup_state', None)}")
    lines.append(f"  _placeholder_block_state: {getattr(main, '_placeholder_block_state', {}) or {}}")
    return lines


def build_truncated_attempts(main: MainWindow) -> list[str]:
    lines: list[str] = ["\n--- TRUNCATED FILE ATTEMPTS ---"]
    with _get_lock_or_nullcontext(main, "_truncated_file_attempts_lock"):
        tfa = dict(getattr(main, "_truncated_file_attempts", {}) or {})
    if tfa:
        for k, v in sorted(tfa.items())[:20]:
            lines.append(f"  {k}: {v}")
    else:
        lines.append("  (none)")
    return lines


def build_html_validation_issues(main: MainWindow) -> list[str]:
    lines: list[str] = ["\n--- HTML VALIDATION ISSUES ---"]
    hvi = getattr(main, "_html_validation_issues", []) or []
    if hvi:
        for issue in hvi[:20]:
            lines.append(f"  {issue}")
    else:
        lines.append("  (none)")
    hvibf = getattr(main, "_html_validation_issues_by_file", {}) or {}
    if hvibf:
        lines.append("  by_file:")
        for k, v in sorted(hvibf.items())[:20]:
            lines.append(f"    {k}: {v}")
    return lines


def build_file_manager(main: MainWindow) -> list[str]:
    lines: list[str] = ["\n--- FILE MANAGER ---"]
    fm = getattr(main, "file_manager", None)
    if fm:
        lines.append(f"  root_path: {getattr(fm, 'root_path', '?')}")
        lines.append(f"  current_file: {getattr(fm, 'current_file', '?')}")
        try:
            all_files = fm.list_files(recursive=True) or []
            lines.append(f"  total_files: {len(all_files)}")
            for fpath in all_files[:50]:
                lines.append(f"    {fpath}")
            if len(all_files) > 50:
                lines.append(f"    ... ({len(all_files) - 50} more)")
        except Exception as exc:
            lines.append(f"  (error listing files: {exc})")
    else:
        lines.append("  (none)")
    return lines


def build_ai_engine(main: MainWindow) -> list[str]:
    lines: list[str] = ["\n--- AI ENGINE ---"]
    ae = getattr(main, "ai_engine", None)
    if ae:
        lines.append(f"  model_name: {getattr(ae, 'model_name', '?')}")
        lines.append(f"  current_state: {getattr(ae, 'current_state', '?')}")
        lines.append(f"  stop_event.is_set: {getattr(ae, 'stop_event', None) and ae.stop_event.is_set()}")
        lines.append(f"  failed_reads_cache: {sorted(ae.get_failed_reads())}")
        try:
            from core.settings_manager import settings_manager as _sm
            _s = getattr(_sm, "settings", None)
        except Exception:
            _s = None
        lines.append(f"  use_remote: {getattr(_s, 'remote_proxy_enabled', '?') if _s else '(no settings)'}")
        _model_ae = getattr(ae, 'model_name', '?') or '?'
        _ctx_dict_ae = getattr(_s, 'model_context_lengths', {}) or {} if _s else {}
        _max_dict_ae = getattr(_s, 'model_max_tokens', {}) or {} if _s else {}
        _eff_ctx_ae = _ctx_dict_ae.get(_model_ae) or _ctx_dict_ae.get('Auto Model 1') or _ctx_dict_ae.get('Auto Model') or getattr(_s, 'ai_context_length', '?') if _s else '?'
        _eff_max_ae = _max_dict_ae.get(_model_ae) or _max_dict_ae.get('Auto Model 1') or _max_dict_ae.get('Auto Model') or getattr(_s, 'ai_max_tokens', '?') if _s else '?'
        lines.append(f"  context_length: {_eff_ctx_ae} (effective)")
        lines.append(f"  max_tokens: {_eff_max_ae} (effective)")
        lines.append(f"  temperature: {getattr(_s, 'ai_temperature', '?') if _s else '(no settings)'}")
        _stream_val = getattr(ae, "_last_stream_param", None)
        is_streaming = "True" if _stream_val is True else "False" if _stream_val is False else "Unknown"
        lines.append(f"  is_streaming: {is_streaming}")
        lines.append(f"  remote_config_url: {getattr(_s, 'remote_api_url', '?') if _s else '(no settings)'}")
        try:
            rc = getattr(ae, "_remote_config_cache", None)
            if rc and isinstance(rc, dict):
                lines.append(f"  _remote_config_cache: dict({len(rc)} keys)")
            else:
                lines.append(f"  _remote_config_cache: {type(rc).__name__ if rc else 'None'}")
        except Exception:
            pass
        try:
            se = getattr(main, "_streaming_call_extractor", None)
            lines.append(f"  streaming_call_extractor: {se is not None}")
        except Exception:
            pass
    else:
        lines.append("  (none)")
    return lines


def build_turn_runtime_state(main: MainWindow) -> list[str]:
    lines: list[str] = ["\n--- TURN RUNTIME STATE ---"]
    trs = getattr(main, "_turn_runtime_state", None)
    if trs:
        try:
            lines.append(f"  verification_generation: {getattr(trs, 'verification_generation', 0)}")
            lines.append(f"  verification_status: {getattr(trs, 'verification_status', '')}")
            lines.append(f"  verification_command: {getattr(trs, 'verification_command', '')}")
            lines.append(f"  accepted_no_change_task_completions: {getattr(trs, 'accepted_no_change_task_completions', 0)}")
            lines.append(f"  completion_signal_presync_active: {getattr(trs, 'completion_signal_presync_active', False)}")
            cts = getattr(trs, "completion_state", None)
            if cts:
                lines.append(f"  completion_state.turn_started: {getattr(cts, 'turn_started', False)}")
                lines.append(f"  completion_state.turn_finalized: {getattr(cts, 'turn_finalized', False)}")
                lines.append(f"  completion_state.finalization_blocked: {getattr(cts, 'finalization_blocked', False)}")
                lines.append(f"  completion_state.blocked_reason: {getattr(cts, 'blocked_reason', '')}")
            else:
                lines.append("  completion_state: (none)")
            _adapter = getattr(main, '_verification_gate_adapter', None)
            try:
                _pending = _adapter._pending_verification_reads if _adapter is not None else set()
            except Exception:
                _pending = set()
            lines.append(f"  _pending_verification_reads: {sorted(_pending) if _pending else '(none)'}")
            _ig = getattr(main, '_idempotency_guard', None)
            try:
                _ig_snap = _ig.snapshot() if _ig is not None else {}
            except Exception:
                _ig_snap = {}
            lines.append(f"  IdempotencyGuard writes: {len(_ig_snap)}")
        except Exception as exc:
            lines.append(f"  (error expanding: {exc})")
    else:
        lines.append("  (none)")
    return lines


def build_validation_state(main: MainWindow) -> list[str]:
    lines: list[str] = ["\n--- VALIDATION STATE ---"]
    vgi = getattr(main, "_request_validation_global_issues", []) or []
    lines.append(f"  global_issues: {vgi or '(none)'}")
    vbf = getattr(main, "_request_validation_issues_by_file", {}) or {}
    if vbf:
        for fname, issues in sorted(vbf.items()):
            lines.append(f"  {fname}:")
            if isinstance(issues, list):
                for iss in issues[:10]:
                    lines.append(f"    - {iss}")
            else:
                lines.append(f"    {issues}")
    else:
        lines.append("  issues_by_file: (none)")
    return lines


def build_validation_repair_state(main: MainWindow) -> list[str]:
    lines: list[str] = ["\n--- VALIDATION REPAIR STATE ---"]
    try:
        from ui.main_window_followups_mixin import ensure_validation_repair_state
        vrs = ensure_validation_repair_state(main)
        lines.append(f"  repair_attempts: {getattr(vrs, 'repair_attempts', 0)}")
        lines.append(f"  last_issue_signature: {getattr(vrs, 'last_issue_signature', '')}")
        lines.append(f"  last_blocker_count: {getattr(vrs, 'last_blocker_count', 0)}")
        srf = dict(getattr(vrs, "search_replace_failure_counts", {}) or {})
        lines.append(f"  search_replace_failure_counts: {srf or '(none)'}")
        lines.append(f"  rewrite_target: {getattr(vrs, 'rewrite_target', '')}")
        lines.append(f"  repair_combo_key: {getattr(vrs, 'repair_combo_key', '')}")
        lines.append(f"  repair_combo_repeats: {getattr(vrs, 'repair_combo_repeats', 0)}")
        lines.append(f"  read_only_turns: {getattr(vrs, 'read_only_turns', 0)}")
        lines.append(f"  read_files_seen_count: {len(getattr(vrs, 'read_files_seen', set()) or set())}")
        lines.append(f"  last_read_block_reason: {getattr(vrs, 'last_read_block_reason', '')}")
        lines.append(f"  read_block_recovery_attempts: {getattr(vrs, 'read_block_recovery_attempts', 0)}")
    except Exception as exc:
        lines.append(f"  (error: {exc})")
    return lines


def build_counters(main: MainWindow) -> list[str]:
    lines: list[str] = ["\n--- COUNTERS ---"]
    lines.append(f"  _continuation_count: {getattr(main, '_continuation_count', 0)}")
    with _get_lock_or_nullcontext(main, "_followup_counters_lock"):
        lines.append(f"  _consecutive_followups: {getattr(main, '_consecutive_followups', 0)}")
    lines.append(f"  _continuation_no_progress: {getattr(main, '_continuation_no_progress', 0)}")
    lines.append(f"  _consecutive_stall_turns: {getattr(main, '_consecutive_stall_turns', 0)}")
    lines.append(f"  _gap4_actual_changes: {getattr(main, '_gap4_actual_changes', 0)}")
    # Phase 5: adaptive orchestration counters
    tqm = getattr(main, "_turn_quality_metrics", {}) or {}
    for key in ("search_replace_attempts", "search_replace_misses", "search_replace_preflight_triggers", "search_replace_preflight_hints", "verification_attempts", "verification_failures", "no_op_skips", "actual_changes", "bulk_completion_count", "tool_requests", "ptve_interventions", "deduped_reads"):
        val = tqm.get(key, 0)
        if val:
            lines.append(f"  {key}: {val}")
    # Phase PTVE: current predictive score (always shown for visibility)
    try:
        _ptve = getattr(main, '_predictive_turn_value', 70)
        lines.append(f"  ptve_score: {_ptve}")
    except Exception:
        pass
    return lines


def build_thread_safety(main: MainWindow) -> list[str]:
    lines: list[str] = ["\n--- THREAD SAFETY STATE ---"]
    _cml = getattr(main, "_chat_messages_lock", None)
    _fcl = getattr(main, "_followup_counters_lock", None)
    _rpl = getattr(main, "_realtime_parser_lock", None)
    _asl = getattr(main, "_ai_stream_lock", None)
    lines.append(f"  _chat_messages_lock:  {'ACQUIRED' if _cml and _cml.locked() else 'released'}  (type=RLock)")
    lines.append(f"  _followup_counters_lock: {'ACQUIRED' if _fcl and _fcl.locked() else 'released'}")
    lines.append(f"  _realtime_parser_lock: {'ACQUIRED' if _rpl and _rpl.locked() else 'released'}")
    lines.append(f"  _ai_stream_lock: {'ACQUIRED' if _asl and _asl.locked() else 'released'}")
    _uiq = getattr(main, "_ui_dispatch_queue", None)
    try:
        _ui_qsize = _uiq.qsize() if _uiq else 0
    except Exception:
        _ui_qsize = "?"
    lines.append(f"  _ui_dispatch_queue depth: {_ui_qsize}")
    lines.append(f"  _ui_sync_timeouts: {getattr(main, '_ui_sync_timeouts', 0)}")
    return lines


def build_log_tail(main: MainWindow) -> list[str]:
    lines: list[str] = ["\n--- LOG TAIL (last 500 lines) ---"]
    try:
        from core.settings_manager import get_app_dir
        log_path = os.path.join(get_app_dir(), "logs", "app.log")
        with open(log_path, encoding="utf-8", errors="replace") as lf:
            log_lines = lf.readlines()
            for ll in log_lines[-500:]:
                lines.append(ll.rstrip("\n"))
    except Exception as exc:
        lines.append(f"  (could not read log: {exc})")
    return lines


def build_audit_log(main: MainWindow) -> list[str]:
    lines: list[str] = ["\n--- AUDIT LOG SUMMARY (last 20 file-write events) ---"]
    try:
        from core.audit_logger import _audit_logger
        recent_events = _audit_logger.query_logs(event_type="file_access", limit=20)
        if recent_events:
            for evt in recent_events:
                ts = getattr(evt, "timestamp", "?")
                actor = getattr(evt, "actor", "?")
                action = getattr(evt, "action", "?")
                resource = getattr(evt, "resource", "?")
                status = getattr(evt, "status", "?")
                ch = getattr(evt, "content_hash", None)
                ch_str = f"  hash={ch[:16]}..." if ch else "  hash=(none)"
                lines.append(f"  [{ts}] {actor}/{action} → {resource} ({status}){ch_str}")
        else:
            lines.append("  (no recent file-write audit events)")
    except Exception as exc:
        lines.append(f"  (error querying audit logs: {exc})")
    return lines


def build_footer(main: MainWindow | None = None) -> list[str]:
    return [
        "",
        "=" * 80,
        "END DEBUG DUMP",
        "=" * 80 + "\n",
    ]


# ---------------------------------------------------------------------------
# New component sections (must appear before SECTIONS registry).
# ---------------------------------------------------------------------------

def build_state_machine(main: MainWindow) -> list[str]:
    lines: list[str] = ["\n--- STATE MACHINE ---"]
    try:
        sm = getattr(main, "_orchestration_sm", None)
        if sm is None:
            lines.append("  (not initialized)")
            return lines
        lines.append(f"  state: {sm.state.value}")
        obs = sm.get_observations()
        lines.append(f"  current_observations: {sorted(obs) if obs else '(none)'}")
        hist = sm.get_history()
        lines.append(f"  history_entries: {len(hist)}")
        if hist:
            last = hist[-1]
            lines.append(f"  last_transition: {last.get('from')} -> {last.get('to')}")
            # Show recent transitions with their metadata for debugging observation timing
            recent = hist[-5:]
            lines.append("  recent_transition_history:")
            for entry in recent:
                ts = entry.get("timestamp", 0)
                from_st = entry.get("from", "?")
                to_st = entry.get("to", "?")
                meta = entry.get("metadata", {})
                meta_str = " ".join(f"{k}={v}" for k, v in meta.items())
                lines.append(
                    f"    {from_st} -> {to_st}  (ts={ts:.3f}{' ' + meta_str if meta_str else ''})"
                )
        from core.orchestration_state_machine import State
        for st in State:
            if st != sm.state:
                can = sm.can_transition(st)
                if can:
                    lines.append(f"  can_transition_to: {st.value}")
        lines.append("  event_acceptance:")
        for ev in ("todo_list", "task_completed", "all_tasks_completed"):
            ok = sm.is_acceptable_event(ev)
            lines.append(f"    {ev}: {'✅' if ok else '❌'}")
    except Exception as exc:
        lines.append(f"  (error: {exc})")
    return lines


def build_turn_latency(main: MainWindow) -> list[str]:
    lines: list[str] = ["\n--- TURN LATENCY ---"]
    try:
        tlt = getattr(main, "_turn_latency_tracker", None)
        if tlt is None:
            lines.append("  (not initialized)")
            return lines
        summary = tlt.get_summary(last_n=5)
        lines.append(f"  recent_turns: {summary.get('count', 0)}")
        if summary.get("count"):
            lines.append(f"  avg_latency_ms: {summary.get('avg_ms', 0):.1f}")
            lines.append(f"  max_latency_ms: {summary.get('max_ms', 0):.1f}")
        recs = tlt.get_session_records()
        if recs:
            lines.append("  last_records:")
            for r in recs[:5]:
                lines.append(
                    f"    turn={r.turn_index} latency={r.latency_ms:.0f}ms "
                    f"tools={r.tool_count} writes={r.file_op_count} sr={r.search_replace_count} "
                    f"reads={r.read_file_count} terminal={r.terminal_count} "
                    f"start_state={r.start_state or '(?)'} end_state={r.end_state or '(?)'}"
                )
                extras = []
                for label, value in (
                    ("SS", r.search_symbol_count),
                    ("FR", r.find_references_count),
                    ("AQ", r.ast_query_count),
                    ("SD", r.surprise_detector_count),
                    ("WY", r.why_tool_count),
                    ("PR", r.proof_tool_count),
                    ("SE", r.side_effect_tracker_count),
                    ("PS", r.python_sandbox_count),
                    ("LF", r.list_files_count),
                    ("GS", r.git_status_count),
                    ("GD", r.git_diff_count),
                    ("RT", r.run_tests_count),
                ):
                    if value:
                        extras.append(f"{label}={value}")
                if extras:
                    lines.append(f"      other tools: {' '.join(extras)}")
    except Exception as exc:
        lines.append(f"  (error: {exc})")
    return lines


def build_agent_memory(main: MainWindow) -> list[str]:
    lines: list[str] = ["\n--- AGENT MEMORY ---"]
    try:
        mem = main._get_agent_memory() if hasattr(main, "_get_agent_memory") else None
        if mem is None:
            lines.append("  (not initialized)")
            return lines
        stats = mem.get_stats()
        lines.append(f"  db_path: {getattr(mem, '_db_path', '?')}")
        lines.append(f"  total_entries: {stats.get('entries', 0)}")
        lines.append(f"  workspace: {stats.get('workspace', '?')}")
        lines.append("  (recall requires prompt context)")
    except Exception as exc:
        lines.append(f"  (error: {exc})")
    return lines


def build_content_security(main: MainWindow) -> list[str]:
    lines: list[str] = ["\n--- CONTENT SECURITY ---"]
    try:
        blocks = getattr(main, "_content_security_blocks", None) or {}
        last = getattr(main, "_content_security_last_blocked", ("", "", ""))
        lines.append(f"  WRITE_FILE blocks: {blocks.get('WRITE_FILE', 0)}")
        lines.append(f"  SEARCH_REPLACE blocks: {blocks.get('SEARCH_REPLACE', 0)}")
        lines.append(f"  POST_WRITE_VERIFY blocks: {blocks.get('POST_WRITE_VERIFY', 0)}")
        if last and last[0]:
            lines.append(f"  last_blocked: tool={last[0]} file={last[1]} pattern={last[2]}")
        else:
            lines.append("  last_blocked: (none)")
    except Exception as exc:
        lines.append(f"  (error: {exc})")
    return lines


def build_atomic_isolation(main: MainWindow) -> list[str]:
    lines: list[str] = ["\n--- ATOMIC ISOLATION (Phase 39) ---"]
    try:
        crashes = getattr(main, "_atomic_crash_counts", None) or {}
        last = getattr(main, "_atomic_last_crash", ("", ""))
        for phase in ("WRITE_FILE", "SEARCH_REPLACE", "TERMINAL", "READ_FILE"):
            lines.append(f"  {phase} crashes: {crashes.get(phase, 0)}")
        if last and last[0]:
            lines.append(f"  last_crash: phase={last[0]} error={last[1][:120]}")
        else:
            lines.append("  last_crash: (none)")
    except Exception as exc:
        lines.append(f"  (error: {exc})")
    return lines


def build_turn_memory(main: MainWindow) -> list[str]:
    lines: list[str] = ["\n--- TURN MEMORY (Phase 4.1) ---"]
    try:
        ae = getattr(main, "ai_engine", None)
        tm = getattr(ae, "turn_memory", None) if ae else None
        if tm is None:
            lines.append("  (not initialized)")
            return lines
        summary = tm.get_summary(max_chars=600)
        if summary:
            for sline in summary.splitlines():
                lines.append(f"  {sline}")
        else:
            lines.append("  (empty summary)")
    except Exception as exc:
        lines.append(f"  (error: {exc})")
    return lines


def build_adaptive_orchestrator(main: MainWindow) -> list[str]:
    lines: list[str] = ["\n--- ADAPTIVE ORCHESTRATOR (Phase 5) ---"]
    try:
        ao = getattr(main, "_adaptive_orchestrator", None)
        if ao is None:
            lines.append("  (not initialized)")
            return lines
        adj = ao.get_prompt_adjustments()
        lines.append(f"  no_progress_streak: {getattr(ao, 'no_progress_streak', 0)}")
        lines.append(f"  search_replace_miss_rate: {getattr(ao, 'search_replace_miss_rate', 0.0):.2f}")
        lines.append(f"  verification_fail_rate: {getattr(ao, 'verification_fail_rate', 0.0):.2f}")
        lines.append(f"  guidance_style: {adj.get('guidance_style', 'none')}")
        lines.append(f"  preferred_edit_tool: {adj.get('preferred_edit_tool', 'none')}")
        lines.append(f"  repair_focus: {adj.get('repair_focus', 'none')}")
        adj_text = ao.get_adjustment_text()
        if adj_text:
            lines.append(f"  adjustment_text: {adj_text[:200]}")
    except Exception as exc:
        lines.append(f"  (error: {exc})")
    return lines


def build_dependency_graph(main: MainWindow) -> list[str]:
    lines: list[str] = ["\n--- DEPENDENCY GRAPH (Phase 2.1) ---"]
    try:
        dg = getattr(main, "_dependency_graph", None)
        if dg is None:
            lines.append("  (not initialized)")
            return lines
        files = getattr(dg, "_files", {}) or {}
        lines.append(f"  tracked_files: {len(files)}")
        if files:
            for fname in sorted(files.keys())[:15]:
                deps = files.get(fname, {}).get("deps", [])
                lines.append(f"    {fname}: deps={len(deps)}")
    except Exception as exc:
        lines.append(f"  (error: {exc})")
    return lines


def build_session_snapshot(main: MainWindow) -> list[str]:
    lines: list[str] = ["\n--- SESSION SNAPSHOT (Phase 4.3) ---"]
    try:
        snap_path = os.path.join(getattr(main, "snapshots_dir", ""), "session_snapshot.json")
        if os.path.exists(snap_path):
            with open(snap_path, encoding="utf-8") as f:
                snap = json.load(f)
            lines.append("  snapshot_exists: True")
            lines.append(f"  version: {snap.get('version', '?')}")
            lines.append(f"  timestamp: {snap.get('timestamp', '?')}")
            lines.append(f"  chat_messages_count: {len(snap.get('chat_messages', []))}")
            lines.append(f"  has_todo_state: {snap.get('todo_state') is not None}")
            lines.append(f"  has_turn_memory: {snap.get('turn_memory') is not None}")
            lines.append(f"  has_dependency_graph: {snap.get('dependency_graph') is not None}")
            lines.append(f"  has_adaptive_orchestrator: {snap.get('adaptive_orchestrator') is not None}")
            lines.append(f"  file_generation_entries: {len(snap.get('file_generation_map', {}))}")
        else:
            lines.append("  snapshot_exists: False")
    except Exception as exc:
        lines.append(f"  (error: {exc})")
    return lines


def build_smart_context_compression(main: MainWindow) -> list[str]:
    lines: list[str] = ["\n--- SMART CONTEXT COMPRESSION (Phase 4.2) ---"]
    try:
        ae = getattr(main, "ai_engine", None)
        if ae is None:
            lines.append("  (no ai_engine)")
            return lines
        has_scorer = callable(getattr(ae, "_score_message_importance", None))
        lines.append(f"  _score_message_importance: {'available' if has_scorer else 'missing'}")
        msgs = list(getattr(main, "chat_messages", []) or [])[-5:]
        if has_scorer and msgs:
            lines.append("  last_message_scores:")
            for m in msgs:
                score = ae._score_message_importance(m)
                role = m.get("role", "?")
                preview = str(m.get("content", ""))[:40].replace("\n", " ")
                lines.append(f"    [{role}] score={score} {preview}...")
    except Exception as exc:
        lines.append(f"  (error: {exc})")
    return lines


def build_turn_quality_metrics(main: MainWindow) -> list[str]:
    lines: list[str] = ["\n--- TURN QUALITY METRICS ---"]
    try:
        tqm = getattr(main, "_turn_quality_metrics", None) or {}
        if not tqm:
            lines.append("  (no metrics recorded)")
            return lines
        for k, v in sorted(tqm.items()):
            lines.append(f"  {k}: {v}")
    except Exception as exc:
        lines.append(f"  (error: {exc})")
    return lines


def build_i18n_task_keywords(main: MainWindow) -> list[str]:
    lines: list[str] = ["\n--- I18N TASK KEYWORDS (Phase 3.2) ---"]
    try:
        from core.i18n_task_keywords import detect_task_language
        test_text = getattr(main, "_original_user_request", "") or ""
        if test_text:
            lang = detect_task_language(str(test_text).lower())
            lines.append(f"  detected_language: {lang}")
        else:
            lines.append("  detected_language: (no active request)")
    except Exception as exc:
        lines.append(f"  (error: {exc})")
    return lines


# ---------------------------------------------------------------------------
# Decision & Observability Summary Sections
# ---------------------------------------------------------------------------

def build_ai_decision_state(main: MainWindow) -> list[str]:
    lines: list[str] = ["\n🧠 AI DECISION STATE"]
    try:
        # Waiting states
        tp = getattr(main, "_terminal_pending_followup", None)
        lines.append(f"  Waiting terminal result : {'Yes' if tp else 'No'}")

        _adapter = getattr(main, '_verification_gate_adapter', None)
        try:
            pvr = _adapter._pending_verification_reads if _adapter is not None else set()
        except Exception:
            pvr = set()
        _pending_files = sorted(pvr)
        _pending_detail = f"Yes ({len(pvr)})"
        if _pending_files:
            _pending_detail += f" — {', '.join(_pending_files[:3])}{'...' if len(_pending_files) > 3 else ''}"
        lines.append(f"  Waiting read verification : {_pending_detail if pvr else 'No'}")

        # Waiting followup heuristic
        cf = getattr(main, "_consecutive_followups", 0)
        cc = getattr(main, "_continuation_count", 0)
        waiting_followup = cf > 0 or cc > 0
        lines.append(f"  Waiting followup : {'Yes (cf=' + str(cf) + ' cc=' + str(cc) + ')' if waiting_followup else 'No'}")

        # Pending task
        from core.task_tracker import get_task_tracker
        tracker = get_task_tracker()
        if tracker.active_tasks:
            total = len(tracker.active_tasks)
            done = sum(1 for t in tracker.active_tasks if t["completed"])
            next_task = None
            for t in tracker.active_tasks:
                if not t["completed"]:
                    next_task = t
                    break
            if next_task:
                lines.append(f"  Pending task : #{done + 1} / {total} — {next_task['content'][:60]}")
            else:
                lines.append(f"  Pending task : (none — {done}/{total} done)")
            lines.append(f"  Can emit TASK_COMPLETED : {'Yes' if done < total else 'No (all done)'}")
            lines.append(f"  Can emit ALL_TASKS_COMPLETED : {'Yes' if done == total and total > 0 else 'No'}")
        else:
            lines.append("  Pending task : (no active tracker)")
            lines.append("  Can emit TASK_COMPLETED : No")
            lines.append("  Can emit ALL_TASKS_COMPLETED : No")

        # Continuation / followup state
        cc = getattr(main, "_continuation_count", 0)
        cf = getattr(main, "_consecutive_followups", 0)
        cs = getattr(main, "_consecutive_stall_turns", 0)
        lines.append(f"  Continuation count : {cc}")
        lines.append(f"  Consecutive followups : {cf}")
        lines.append(f"  Consecutive stall turns : {cs}")

        # Block / stall reason
        blocked_reason = ""
        if getattr(main, "_last_blocked_write_file", None):
            blocked_reason = f"write blocked ({main._last_blocked_write_file})"
        elif getattr(main, "_last_blocked_search_replace_file", None):
            blocked_reason = f"search_replace blocked ({main._last_blocked_search_replace_file})"
        elif cs >= 2:
            blocked_reason = "stall detected"
        elif cf > 10:
            blocked_reason = "followup storm"
        lines.append(f"  Block reason : {blocked_reason or '(none)'}")
    except Exception as exc:
        lines.append(f"  (error: {exc})")
    return lines


def build_latest_system_message(main: MainWindow) -> list[str]:
    lines: list[str] = ["\n📢 LATEST SYSTEM MESSAGE"]
    try:
        msgs = list(getattr(main, "chat_messages", []) or [])
        # Find the last system message (from end to start)
        latest = None
        for m in reversed(msgs):
            if m.get("role") == "system":
                latest = m
                break
        if latest:
            content = str(latest.get("content", "") or "")
            lines.append(f"  length: {len(content)} chars")
            # Show first 800 chars, but try to preserve structure
            preview = content[:800].replace("\n", "\n    ")
            lines.append(f"  content:\n    {preview}")
            if len(content) > 800:
                lines.append(f"    ... ({len(content) - 800} chars more)")
        else:
            lines.append("  (none)")
    except Exception as exc:
        lines.append(f"  (error: {exc})")
    return lines


def build_last_assistant_output(main: MainWindow) -> list[str]:
    lines: list[str] = ["\n🤖 LAST ASSISTANT OUTPUT"]
    try:
        raw = getattr(main, "_last_ai_raw_response", "")
        san = getattr(main, "_last_ai_sanitized_response", "")
        lines.append(f"  raw_length: {len(raw)} chars")
        lines.append(f"  sanitized_length: {len(san)} chars")
        if san:
            # Show the first 1000 chars of sanitized response
            preview = san[:1000].replace("\n", "\n    ")
            lines.append(f"  sanitized_preview:\n    {preview}")
            if len(san) > 1000:
                lines.append(f"    ... ({len(san) - 1000} chars more)")
        elif raw:
            preview = raw[:1000].replace("\n", "\n    ")
            lines.append(f"  raw_preview:\n    {preview}")
            if len(raw) > 1000:
                lines.append(f"    ... ({len(raw) - 1000} chars more)")
        else:
            lines.append("  (not captured)")

        # Quick actionable check
        try:
            from core.atomic_response_parser import XML_CALL_RE
            if san:
                call_matches = XML_CALL_RE.findall(san)
                lines.append(f"  xml_calls_found: {len(call_matches)}")
                actionable = bool(call_matches)
                lines.append(f"  actionable_detected: {actionable}")
                # Check for completion signals
                has_task_comp = bool(re.search(r'<TASK_COMPLETED[\s/>]', san, re.IGNORECASE))
                has_all_comp = bool(re.search(r'<ALL_TASKS_COMPLETED[\s/>]', san, re.IGNORECASE))
                lines.append(f"  has_TASK_COMPLETED: {has_task_comp}")
                lines.append(f"  has_ALL_TASKS_COMPLETED: {has_all_comp}")
            else:
                lines.append("  xml_calls_found: 0")
        except Exception:
            pass
    except Exception as exc:
        lines.append(f"  (error: {exc})")
    return lines


def build_context_usage(main: MainWindow) -> list[str]:
    lines: list[str] = ["\n📏 CONTEXT USAGE"]
    try:
        # System prompt size
        sys_len = 0
        if hasattr(main, "ai_engine") and main.ai_engine:
            try:
                sys_prompt = main.ai_engine.get_system_prompt()
                sys_len = len(str(sys_prompt or ""))
            except Exception:
                pass
        lines.append(f"  System Prompt : {sys_len} chars")

        # Chat history size
        msgs = list(getattr(main, "chat_messages", []) or [])
        chat_len = sum(len(str(m.get("content", "") or "")) for m in msgs)
        lines.append(f"  Chat History : {chat_len} chars")

        # Cache sizes from ai_engine
        cache_len = 0
        ae = getattr(main, "ai_engine", None)
        if ae:
            cache = getattr(ae, "cache", None)
            if cache:
                try:
                    cache_len = len(cache)
                except Exception:
                    pass
        lines.append(f"  Cache entries : {cache_len}")

        # Total approximate
        total_chars = sys_len + chat_len
        lines.append(f"  Total chars (approx) : {total_chars}")

        # Compression / overhead ratios
        if total_chars > 0:
            sys_ratio = sys_len / total_chars * 100
            hist_ratio = chat_len / total_chars * 100
            lines.append(f"  System Prompt overhead : {sys_ratio:.1f}%")
            lines.append(f"  Chat History ratio : {hist_ratio:.1f}%")

        # Model limit from settings
        try:
            from core.settings_manager import settings_manager
            sobj = getattr(settings_manager, "settings", None)
            _model = getattr(ae, 'model_name', '?') if ae else '?'
            _ctx_dict = getattr(sobj, 'model_context_lengths', {}) or {} if sobj else {}
            _eff_ctx = _ctx_dict.get(_model) or _ctx_dict.get('Auto Model 1') or _ctx_dict.get('Auto Model') or getattr(sobj, 'ai_context_length', '?') if sobj else '?'
            if _eff_ctx and str(_eff_ctx).isdigit():
                eff_ctx_int = int(_eff_ctx)
                # Rough chars-to-tokens heuristic: ~4 chars per token
                approx_tokens = total_chars // 4
                limit_tokens = eff_ctx_int
                pct = (approx_tokens / limit_tokens * 100) if limit_tokens else 0
                lines.append(f"  Approx Tokens : {approx_tokens} / {limit_tokens}")
                lines.append(f"  Context usage : {pct:.1f}%")
                if pct > 90:
                    lines.append("  ⚠️ WARNING: Approaching context limit!")
                elif pct > 75:
                    lines.append("  ⚡ Caution: Context usage elevated")
            else:
                lines.append(f"  Context limit : {_eff_ctx} (unable to calculate %)")
        except Exception:
            pass

        # History window cleanup info
        try:
            from core.settings_manager import settings_manager
            sobj = getattr(settings_manager, "settings", None)
            hist_limit = getattr(sobj, 'history_limit', None)
            if hist_limit:
                original = len(msgs)
                remaining = min(original, hist_limit)
                removed = max(0, original - hist_limit)
                if removed > 0:
                    lines.append(f"  History cleanup : Original {original} → Removed {removed} → Remaining {remaining}")
                    lines.append(f"  Reason : History limit exceeded ({hist_limit})")
                else:
                    lines.append(f"  History cleanup : {original} messages (under limit {hist_limit})")
        except Exception:
            pass
    except Exception as exc:
        lines.append(f"  (error: {exc})")
    return lines


def build_tool_state(main: MainWindow) -> list[str]:
    lines: list[str] = ["\n🔧 TOOL STATE"]
    try:
        # Terminal
        tp = getattr(main, "_terminal_pending_followup", None)
        tdead = getattr(main, "_terminal_followup_deadline_after_id", None)
        if tp:
            lines.append("  Terminal : 🟡 waiting for result")
        elif tdead:
            lines.append("  Terminal : 🟡 followup deadline active")
        else:
            lines.append("  Terminal : 🟢 idle")

        # ReadFile
        rft = getattr(main, "_read_files_this_turn", set()) or set()
        if rft:
            lines.append(f"  ReadFile : 🔵 {len(rft)} file(s) this turn")
        else:
            lines.append("  ReadFile : 🟢 idle")

        # WriteFile / SEARCH_REPLACE
        wft = getattr(main, "_task_written_files", set()) or set()
        if wft:
            lines.append(f"  WriteFile : 🟢 {len(wft)} total this task")
        else:
            lines.append("  WriteFile : 🟢 idle")

        # Pending continuation
        cont_lock = getattr(main, "_continuation_lock", None)
        cont_locked = cont_lock.locked() if cont_lock else False
        lines.append(f"  Pending continuation : {'Yes (lock held)' if cont_locked else 'No'}")

        # Terminal awaiting result
        lines.append(f"  Terminal awaiting result : {'Yes' if tp else 'No'}")

        # Atomic crash state
        crashes = getattr(main, "_atomic_crash_counts", None) or {}
        total_crashes = sum(crashes.values()) if crashes else 0
        if total_crashes:
            lines.append(f"  Atomic crashes this session : {total_crashes}")
    except Exception as exc:
        lines.append(f"  (error: {exc})")
    return lines


def build_task_tracker_compact(main: MainWindow) -> list[str]:
    lines: list[str] = ["\n📋 TASK TRACKER"]
    try:
        from core.task_tracker import get_task_tracker
        tracker = get_task_tracker()
        if tracker.active_tasks:
            total = len(tracker.active_tasks)
            done = sum(1 for t in tracker.active_tasks if t["completed"])
            lines.append(f"  Completed : {done}/{total}")
            lines.append(f"  Active : {'Yes' if tracker.is_active else 'No (all done)'}")
            for i, t in enumerate(tracker.active_tasks, 1):
                status = "✅" if t["completed"] else "⏳"
                text = str(t.get("content", "?"))[:50]
                lines.append(f"    {status} {i}. {text}")
        else:
            lines.append("  (no active tasks)")
    except Exception as exc:
        lines.append(f"  (error: {exc})")
    return lines


def build_risk_analysis(main: MainWindow) -> list[str]:
    lines: list[str] = ["\n⚠️ RISK ANALYSIS"]
    try:
        # Context usage (reuse approximate logic)
        msgs = list(getattr(main, "chat_messages", []) or [])
        chat_len = sum(len(str(m.get("content", "") or "")) for m in msgs)
        sys_len = 0
        if hasattr(main, "ai_engine") and main.ai_engine:
            try:
                sys_len = len(str(main.ai_engine.get_system_prompt() or ""))
            except Exception:
                pass
        total_chars = sys_len + chat_len
        try:
            from core.settings_manager import settings_manager
            sobj = getattr(settings_manager, "settings", None)
            ae = getattr(main, "ai_engine", None)
            _model = getattr(ae, 'model_name', '?') if ae else '?'
            _ctx_dict = getattr(sobj, 'model_context_lengths', {}) or {} if sobj else {}
            _eff_ctx = _ctx_dict.get(_model) or _ctx_dict.get('Auto Model 1') or _ctx_dict.get('Auto Model') or getattr(sobj, 'ai_context_length', '?') if sobj else '?'
            if _eff_ctx and str(_eff_ctx).isdigit():
                approx_tokens = total_chars // 4
                limit_tokens = int(_eff_ctx)
                pct = (approx_tokens / limit_tokens * 100) if limit_tokens else 0
                bar_len = 10
                filled = int(bar_len * pct / 100)
                bar = "█" * filled + "░" * (bar_len - filled)
                lines.append(f"  Context usage : {bar} {pct:.0f}%")
            else:
                lines.append(f"  Context usage : {total_chars} chars (limit unknown)")
        except Exception:
            lines.append(f"  Context usage : {total_chars} chars (limit unknown)")

        # Repeated READs
        rh = getattr(main, "_debug_read_history", []) or []
        read_counts: dict[str, int] = {}
        for _, files in rh:
            for f in (files or ()):
                read_counts[f] = read_counts.get(f, 0) + 1
        repeats = sum(1 for c in read_counts.values() if c > 1)
        lines.append(f"  Repeated READs : {repeats}")

        # Repeated WRITEs (same file written multiple times this task)
        wft = list(getattr(main, "_task_written_files", set()) or set())
        last_wft = getattr(main, "_last_turn_written_files", set()) or set()
        rewrite_count = len([f for f in wft if f in last_wft])
        lines.append(f"  Repeated WRITEs : {rewrite_count}")

        # Pending verifications
        _adapter = getattr(main, '_verification_gate_adapter', None)
        try:
            pvr = _adapter._pending_verification_reads if _adapter is not None else set()
        except Exception:
            pvr = set()
        lines.append(f"  Pending verifications : {len(pvr)}")

        # Loop probability heuristic
        cs = getattr(main, "_consecutive_stall_turns", 0)
        cf = getattr(main, "_consecutive_followups", 0)
        th = getattr(main, "_recent_terminal_history", []) or []
        loop_prob = 0
        if len(th) >= 3 and len(set(th[-3:])) == 1:
            loop_prob = 95
        elif cs >= 3:
            loop_prob = 70
        elif cf > 15:
            loop_prob = 50
        elif cs >= 1:
            loop_prob = 25
        lines.append(f"  Loop probability : {loop_prob}%")

        # Completion confidence
        try:
            from core.task_tracker import get_task_tracker
            tracker = get_task_tracker()
            if tracker.active_tasks:
                total = len(tracker.active_tasks)
                done = sum(1 for t in tracker.active_tasks if t["completed"])
                if total > 0:
                    conf = (done / total) * 100
                    lines.append(f"  Completion confidence : {conf:.0f}%")
                else:
                    lines.append("  Completion confidence : N/A")
            else:
                lines.append("  Completion confidence : N/A")
        except Exception:
            lines.append("  Completion confidence : N/A")
    except Exception as exc:
        lines.append(f"  (error: {exc})")
    return lines


def build_invariant_status(main: MainWindow) -> list[str]:
    lines: list[str] = ["\n🛡️ INVARIANT STATUS"]
    try:
        # Verification before trust
        _adapter = getattr(main, '_verification_gate_adapter', None)
        try:
            pvr = _adapter._pending_verification_reads if _adapter is not None else set()
        except Exception:
            pvr = set()
        lines.append(f"  Verification before trust : {'✔' if not pvr else '✖ (pending: ' + str(len(pvr)) + ')'}")

        # No stale cache (check if reads are current)
        lrbf = getattr(main, "_last_read_turn_by_file", {}) or {}
        rft = getattr(main, "_read_files_this_turn", set()) or set()
        stale = 0
        if lrbf and rft:
            # Simple heuristic: if a file was read this turn but also exists in older turn map
            # and there have been file changes since, it might be stale.
            fchg = getattr(main, "_file_change_generation", 0)
            for f, turn in lrbf.items():
                if f in rft and turn < fchg:
                    stale += 1
        lines.append(f"  No stale cache : {'✔' if stale == 0 else '✖ (' + str(stale) + ' potentially stale)'}")

        # Minimum write respected (heuristic: if many writes but few reads)
        wcount = len(getattr(main, "_task_written_files", set()) or set())
        rcount = len(getattr(main, "_read_files_this_turn", set()) or set())
        if wcount > 0 and rcount == 0:
            lines.append(f"  Minimum write respected : ⚠ (wrote {wcount} files without read this turn)")
        else:
            lines.append("  Minimum write respected : ✔")

        # Read-only rule respected
        vrs = None
        try:
            from ui.main_window_followups_mixin import ensure_validation_repair_state
            vrs = ensure_validation_repair_state(main)
            rot = getattr(vrs, "read_only_turns", 0)
            lines.append(f"  Read-only rule respected : {'✔' if rot < 3 else '⚠ (' + str(rot) + ' consecutive read-only turns)'}")
        except Exception:
            lines.append("  Read-only rule respected : ?")

        # Completion gate satisfied
        try:
            from core.task_tracker import get_task_tracker
            tracker = get_task_tracker()
            if tracker.active_tasks:
                total = len(tracker.active_tasks)
                done = sum(1 for t in tracker.active_tasks if t["completed"])
                if done == total and total > 0:
                    lines.append("  Completion gate satisfied : ✔")
                else:
                    lines.append(f"  Completion gate satisfied : ✖ ({done}/{total} done)")
                    if pvr:
                        lines.append("    Reason: semantic verification missing")
                    else:
                        lines.append("    Reason: tasks incomplete")
            else:
                lines.append("  Completion gate satisfied : N/A (no tracker)")
        except Exception:
            lines.append("  Completion gate satisfied : ?")
    except Exception as exc:
        lines.append(f"  (error: {exc})")
    return lines


def build_decision_trace(main: MainWindow) -> list[str]:
    lines: list[str] = ["\n🔍 DECISION TRACE"]
    try:
        # Static pipeline representation with runtime pass/fail heuristics
        trace_steps = []

        # 1. User Request
        req = getattr(main, "_original_user_request", None)
        trace_steps.append(("User Request", "✔" if req else "✖"))

        # 2. Intent Detection
        intent = getattr(main, "_last_detected_intent", None)
        trace_steps.append(("Intent Detection", "✔" if intent else "⚠"))

        # 3. Planner (request spec)
        spec = getattr(main, "_active_request_spec", None)
        trace_steps.append(("Planner", "✔" if spec else "⚠"))

        # 4. Verification Gate
        _adapter = getattr(main, '_verification_gate_adapter', None)
        try:
            pvr = _adapter._pending_verification_reads if _adapter is not None else set()
        except Exception:
            pvr = set()
        trace_steps.append(("Verification Gate", "✔ passed" if not pvr else "✖ blocked"))

        # 5. State Machine
        sm = getattr(main, "_orchestration_sm", None)
        if sm:
            trace_steps.append(("State Machine", f"✔ {sm.state.value}"))
        else:
            trace_steps.append(("State Machine", "⚠ not initialized"))

        # 6. Tool Selection
        rft = getattr(main, "_read_files_this_turn", set()) or set()
        wft = getattr(main, "_task_written_files", set()) or set()
        tp = getattr(main, "_terminal_pending_followup", None)
        has_tools = bool(rft or wft or tp)
        if not has_tools:
            try:
                from core.atomic_response_parser import XML_CALL_RE
                san_resp = getattr(main, "_last_ai_sanitized_response", "")
                has_tools = bool(XML_CALL_RE.findall(san_resp))
            except Exception:
                pass
        trace_steps.append(("Tool Selection", "✔" if has_tools else "⚠ no tools yet"))

        # 7. Completion Gate
        try:
            from core.task_tracker import get_task_tracker
            tracker = get_task_tracker()
            if tracker.active_tasks:
                total = len(tracker.active_tasks)
                done = sum(1 for t in tracker.active_tasks if t["completed"])
                if done == total:
                    trace_steps.append(("Completion Gate", "✔ ready"))
                else:
                    trace_steps.append(("Completion Gate", f"⚠ {done}/{total}"))
            else:
                trace_steps.append(("Completion Gate", "⚠ no tracker"))
        except Exception:
            trace_steps.append(("Completion Gate", "?"))

        for step, status in trace_steps:
            lines.append(f"  {step:25s} {status}")
    except Exception as exc:
        lines.append(f"  (error: {exc})")
    return lines


def build_turn_timeline(main: MainWindow) -> list[str]:
    lines: list[str] = ["\n📜 DECISION TIMELINE (last turns)"]
    try:
        tlt = getattr(main, "_turn_latency_tracker", None)
        if tlt is None:
            lines.append("  (not initialized)")
            return lines
        recs = tlt.get_session_records(limit=10)
        if not recs:
            lines.append("  (no turn records yet)")
            return lines
        # Show oldest first for timeline feel
        for r in reversed(recs):
            status_emoji = "🟢" if r.end_state else "🟡"
            tools_summary = []
            if r.read_file_count:
                tools_summary.append(f"{r.read_file_count}R")
            if r.file_op_count:
                tools_summary.append(f"{r.file_op_count}W")
            if r.search_replace_count:
                tools_summary.append(f"{r.search_replace_count}SR")
            if r.terminal_count:
                tools_summary.append(f"{r.terminal_count}T")
            if r.search_symbol_count:
                tools_summary.append(f"{r.search_symbol_count}SS")
            if r.find_references_count:
                tools_summary.append(f"{r.find_references_count}FR")
            if r.ast_query_count:
                tools_summary.append(f"{r.ast_query_count}AQ")
            if r.surprise_detector_count:
                tools_summary.append(f"{r.surprise_detector_count}SD")
            if r.why_tool_count:
                tools_summary.append(f"{r.why_tool_count}WY")
            if r.proof_tool_count:
                tools_summary.append(f"{r.proof_tool_count}PR")
            if r.side_effect_tracker_count:
                tools_summary.append(f"{r.side_effect_tracker_count}SE")
            if r.python_sandbox_count:
                tools_summary.append(f"{r.python_sandbox_count}PS")
            if r.list_files_count:
                tools_summary.append(f"{r.list_files_count}LF")
            if r.git_status_count:
                tools_summary.append(f"{r.git_status_count}GS")
            if r.git_diff_count:
                tools_summary.append(f"{r.git_diff_count}GD")
            if r.run_tests_count:
                tools_summary.append(f"{r.run_tests_count}RT")
            tools_str = " ".join(tools_summary) if tools_summary else "idle"
            state_str = f"{r.start_state or '?'}{'→' + r.end_state if r.end_state else ''}"
            lines.append(
                f"  Turn {r.turn_index:3d} {status_emoji} {state_str:20s} "
                f"tools=[{tools_str}] latency={r.latency_ms:.0f}ms"
            )
    except Exception as exc:
        lines.append(f"  (error: {exc})")
    return lines


# ---------------------------------------------------------------------------
# Ordered registry of all sections (used by _write_debug_dump).
# ---------------------------------------------------------------------------

SECTIONS: list[tuple[str, Callable]] = [
    ("header", build_header),
    # ── Observability summary panels (high diagnostic value) ──
    ("ai_decision_state", build_ai_decision_state),
    ("risk_analysis", build_risk_analysis),
    ("invariant_status", build_invariant_status),
    ("decision_trace", build_decision_trace),
    ("turn_timeline", build_turn_timeline),
    ("tool_state", build_tool_state),
    ("task_tracker_compact", build_task_tracker_compact),
    ("context_usage", build_context_usage),
    ("latest_system_message", build_latest_system_message),
    ("last_assistant_output", build_last_assistant_output),
    # ── Legacy raw-dump sections ──
    ("active_request", build_active_request),
    ("attached_image", build_attached_image),
    ("settings_snapshot", build_settings_snapshot),
    ("i18n_task_keywords", build_i18n_task_keywords),
    ("remote_config", build_remote_config),
    ("problems", build_problems),
    ("explorer", build_explorer),
    ("ai_cache", build_ai_cache),
    ("api_usage_metrics", build_api_usage_metrics),
    ("performance", build_performance),
    ("chat_history", build_chat_history),
    ("system_prompt", build_system_prompt),
    ("prompt_bundle", build_prompt_bundle),
    ("ai_raw_response", build_ai_raw_response),
    ("ai_sanitized_response", build_ai_sanitized_response),
    ("xml_parsing", build_xml_parsing),
    ("intent", build_intent),
    ("request_spec", build_request_spec),
    ("orchestration", build_orchestration),
    ("adaptive_orchestrator", build_adaptive_orchestrator),
    ("followup_state", build_followup_state),
    ("todo_tracker", build_todo_tracker),
    ("session_memory", build_session_memory),
    ("turn_memory", build_turn_memory),
    ("task_written_files", build_task_written_files),
    ("read_history", build_read_history),
    ("terminal_history", build_terminal_history),
    ("terminal_loop_signatures", build_terminal_loop_signatures),
    ("terminal_mechanical_block", build_terminal_mechanical_block),
    ("read_files_this_turn", build_read_files_this_turn),
    ("read_ranges_this_turn", build_read_ranges_this_turn),
    ("last_read_turn_by_file", build_last_read_turn_by_file),
    ("exact_path_aliases", build_exact_path_aliases),
    ("skip_trackers", build_skip_trackers),
    ("block_stall_state", build_block_stall_state),
    ("file_change_generation", build_file_change_generation),
    ("placeholder_state", build_placeholder_state),
    ("truncated_attempts", build_truncated_attempts),
    ("html_validation_issues", build_html_validation_issues),
    ("file_manager", build_file_manager),
    ("dependency_graph", build_dependency_graph),
    ("ai_engine", build_ai_engine),
    ("smart_context_compression", build_smart_context_compression),
    ("turn_runtime_state", build_turn_runtime_state),
    ("validation_state", build_validation_state),
    ("validation_repair_state", build_validation_repair_state),
    ("counters", build_counters),
    ("turn_quality_metrics", build_turn_quality_metrics),
    ("content_security", build_content_security),
    ("atomic_isolation", build_atomic_isolation),
    ("thread_safety", build_thread_safety),
    ("log_tail", build_log_tail),
    ("audit_log", build_audit_log),
    ("state_machine", build_state_machine),
    ("turn_latency", build_turn_latency),
    ("agent_memory", build_agent_memory),
    ("session_snapshot", build_session_snapshot),
    ("footer", build_footer),
]
