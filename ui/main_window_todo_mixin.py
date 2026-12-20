from __future__ import annotations

import logging
import os
import re
from collections import Counter
from typing import Any, Optional

from core.continuation_utils import (
    _extract_emit_artifact,
    _response_contains_artifact,
    detect_implicit_task_completion_records,
    detect_state_based_task_completion_records,
    extract_all_tasks_completed_message,
    extract_explicit_task_completion_records,
)
from ui.completion_turn_state import FinalizeResult
from ui.orchestration_runtime_state import (
    ensure_turn_runtime_state,
    reset_turn_completion_tracking,
)
from ui.todo_list_widget import TodoListWidget
from utils.thread_safe_collections import get_lock_or_nullcontext


_TODO_WIDGET_RETRY_DELAY_MS = 500
_TODO_WIDGET_MAX_RETRIES = 20

# AI'ın TODO satırlarına gomdugu tamamlandı işaretleri. Bunlardan biri varsa
# görevi completed=True olarak parse ediyoruz ve işaretin kendisini içerikten atıyoruz.
# Tamamlanma emojileri: ✅ U+2705, ✔ U+2714, ☑ U+2611, ✓ U+2713, 🗸 U+1F5F8.
_COMPLETION_MARKER_RE = re.compile(
    r'(?:\s*(?:\u2705|\u2714|\u2713|\u2611|\U0001F5F8'
    r'|\[(?:x|X|\u2713|\u2714|\u2705|\u2611|done|DONE)\]'
    r'|\(done\)|\(DONE\)|\*\*done\*\*|\*\*DONE\*\*))+\s*$'
)

_LEADING_DONE_RE = re.compile(
    r'^\s*(?:'
    r'\[(?:x|X|\u2713|\u2714|\u2705|\u2611|done|DONE|tamam|TAMAM)\]'
    r'|\[\s*(?:\u2705|\u2714|\u2713|\u2611)\s*\]'
    r'|(?:\u2705|\u2714|\u2713|\u2611)'
    r'|\(done\)|\(DONE\)'
    r'|\*\*done\*\*|\*\*DONE\*\*'
    r'|(?:DONE|done|TAMAM|tamam):'
    r')\s*[-\u2014\u2013]?\s*',
)
_LEADING_TODO_RE = re.compile(
    r'^\s*(?:'
    r'\[\s*\]'
    r'|\[(?:todo|TODO|pending|PENDING|wip|WIP|bekliyor|BEKLIYOR)\]'
    r'|\[\s*(?:\u23F3|\u231B|\U0001F504|\u2B1C|\u25A2|\u25CB)\s*\]'
    r'|(?:\u23F3|\u231B|\U0001F504)'
    r'|(?:TODO|todo|pending|PENDING|WIP|wip):'
    r')\s*[-\u2014\u2013]?\s*',
)
_LEADING_SYMBOL_BRACKET_RE = re.compile(
    r'^\s*\[([^\]\w]{1,6})\]\s*[-\u2014\u2013]?\s*'
)


def _strip_completion_marker(task_text: str) -> tuple[str, bool]:
    if not task_text:
        return task_text, False
    original = task_text
    completed = False
    stripped = _LEADING_DONE_RE.sub('', original, count=1)
    if stripped != original:
        completed = True
        original = stripped
    else:
        stripped = _LEADING_TODO_RE.sub('', original, count=1)
        if stripped != original:
            original = stripped
        else:
            fallback_stripped = _LEADING_SYMBOL_BRACKET_RE.sub('', original, count=1)
            if fallback_stripped != original:
                original = fallback_stripped
    tail_cleaned = _COMPLETION_MARKER_RE.sub('', original).rstrip()
    if tail_cleaned != original.rstrip():
        completed = True
        original = tail_cleaned
    cleaned = original.strip()
    return cleaned, completed


class MainWindowTodoMixin:
    """Todo widget and task-tracker helpers for MainWindow."""

    # Generic read/verify phrases such as "read all 3 files" or "verify every
    # file". When a task uses one of these, any files read in the current turn
    # (or remembered across turns) count as satisfying the verification.
    _ALL_FILES_COUNT_RE = re.compile(
        r'(?:all|every|tüm|her)\s+(\d+)\s+(?:files?|dosya|dosyaları)',
        re.IGNORECASE,
    )
    _ALL_FILES_GENERIC_RE = re.compile(
        r'\b(?:all|every|tüm|her)\s+(?:\d+\s+)?(?:files?|dosya|dosyaları)\b',
        re.IGNORECASE,
    )

    def _infer_required_read_basenames_for_todo_task(self: Any, task_content: str) -> set[str]:
        text = str(task_content or "")
        required: set[str] = set()
        try:
            folded = text.translate(str.maketrans({
                'ç': 'c', 'Ç': 'c',
                'ğ': 'g', 'Ğ': 'g',
                'ı': 'i', 'İ': 'i',
                'ö': 'o', 'Ö': 'o',
                'ş': 's', 'Ş': 's',
                'ü': 'u', 'Ü': 'u',
            })).lower()
            from core.i18n_task_keywords import detect_task_language, task_text_matches_category

            lang = detect_task_language(folded)
            has_explicit_read = task_text_matches_category(folded, lang, "read")
            has_edit_create = (
                task_text_matches_category(folded, lang, "edit")
                or task_text_matches_category(folded, lang, "create")
            )
            has_ambiguous_read = task_text_matches_category(folded, lang, "verify")
            # Pure read/verify verbs make the read itself the deliverable.
            # Ambiguous words (kontrol/check/incele) only count as a read task
            # when no edit/create verb is present, since reading a file does not
            # prove that an edit was actually applied.
            has_read_semantics = has_explicit_read or (has_ambiguous_read and not has_edit_create)
            all_files_phrase = bool(MainWindowTodoMixin._ALL_FILES_GENERIC_RE.search(text))
            if not has_read_semantics and not all_files_phrase:
                return set()

            extractor = getattr(self, "_extract_todo_task_filenames", None)

            def _collect_basenames(chunk: str) -> set[str]:
                collected: set[str] = set()
                candidates: set[str] = set()
                if callable(extractor):
                    raw_candidates = extractor(chunk)
                    if isinstance(raw_candidates, (set, list, tuple)):
                        candidates = {
                            str(value).strip()
                            for value in raw_candidates
                            if str(value or "").strip()
                        }
                if not candidates:
                    candidates = set(re.findall(r'[\w./-]+\.\w{1,8}', chunk))
                for candidate in candidates:
                    base = os.path.basename(str(candidate)).strip().casefold()
                    if base:
                        collected.add(base)
                return collected

            groups = [str(group or "") for group in re.findall(r'\(([^)]{2,400})\)', text)]
            for chunk in (chunk for chunk in groups if chunk.strip()):
                required.update(_collect_basenames(chunk))

            # Fall back to the full task text only when parenthesized
            # extraction found nothing, so non-parenthesized filenames are
            # still detected without polluting clean parenthesized results.
            if not required and text.strip():
                required.update(_collect_basenames(text))

            # If the task refers to all/every files generically (e.g. "read all 3
            # files"), return a sentinel value so the caller can accept any files
            # that have been read. The caller decides the actual threshold.
            if not required and MainWindowTodoMixin._ALL_FILES_GENERIC_RE.search(text):
                return {"__ALL_FILES__"}
        except Exception:
            return set()
        return required

    def _auto_complete_todo_tasks_from_read_files(self: Any, read_paths: set[str]) -> int:
        todo_widget = self._get_active_todo_widget()
        if not todo_widget or not getattr(todo_widget, "current_list", None):
            return 0

        items = list(todo_widget.current_list.get("items", []) or [])
        if not items:
            return 0

        # Include files read in the current turn AND files read in any previous turn
        # so that multi-turn verification tasks (e.g. "cross-verify X with Y") can
        # auto-complete once all required files have been read across turns.
        cross_turn_reads = set(getattr(self, '_last_read_turn_by_file', {}).keys())
        all_read_paths = (read_paths or set()) | cross_turn_reads
        read_basenames = {
            os.path.basename(str(path)).strip().casefold()
            for path in all_read_paths
            if str(path or "").strip()
        }
        if not read_basenames:
            return 0

        # Proximity guard: only auto-complete tasks near the current active task
        # so reads performed for an early phase cannot complete far-future phases.
        first_todo_idx = next(
            (i for i, item in enumerate(items, start=1) if not item.get("completed", False)),
            None,
        )

        completed_indices: list[int] = []
        for idx, item in enumerate(items, start=1):
            try:
                if item.get("completed", False):
                    continue
                content = str(item.get("content", "") or "").strip()
            except Exception:
                continue
            if not content:
                continue

            # Skip tasks that are too far ahead of the current active task
            if first_todo_idx is not None and idx > first_todo_idx + 3:
                continue

            required = self._infer_required_read_basenames_for_todo_task(content)
            if not required:
                continue

            all_files_mode = "__ALL_FILES__" in required
            if all_files_mode:
                count_match = MainWindowTodoMixin._ALL_FILES_COUNT_RE.search(content)
                if not count_match:
                    # Generic "read all files" without an explicit count is
                    # ambiguous — a single (possibly empty) read must not
                    # auto-complete the task. Let the AI declare it explicitly.
                    continue
                expected_count = int(count_match.group(1))
                # Count distinct read paths, not unique basenames, so that
                # v1/config.json and v2/config.json are counted as two files.
                satisfied = len(all_read_paths) >= expected_count
            else:
                satisfied = required.issubset(read_basenames)
            if not satisfied:
                continue

            # Phase 1.1: record reads in lifecycle before attempting completion
            try:
                from core.task_lifecycle import TaskLifecycle
                lifecycle_dict = item.get("lifecycle")
                if lifecycle_dict:
                    lifecycle = TaskLifecycle.from_dict(lifecycle_dict)
                    for path in (read_paths or set()):
                        lifecycle.mark_read_done(str(path))
                    item["lifecycle"] = lifecycle.to_dict()
            except Exception:
                pass

            try:
                if self.mark_todo_task_completed(content, task_index=idx):
                    completed_indices.append(idx)
            except Exception:
                continue

        if completed_indices:
            count = len(completed_indices)
            preview = ", ".join(f"#{i}" for i in completed_indices[:4])
            if len(completed_indices) > 4:
                preview += ", ..."
            self.after(0, lambda n=count, p=preview: self._update_chat(
                f"✅ {n} tasks auto-completed based on read files ({p}).\n",
                "system",
            ))
            return count

        return 0

    def _auto_complete_todo_tasks_from_written_files(self: Any, written_paths: set[str]) -> int:
        """Auto-complete TODO tasks that have write/create/edit semantics
        and reference a file that was just written or modified.
        """
        todo_widget = self._get_active_todo_widget()
        if not todo_widget or not getattr(todo_widget, "current_list", None):
            return 0

        items = list(todo_widget.current_list.get("items", []) or [])
        if not items:
            return 0

        written_basenames = {
            os.path.basename(str(path)).strip().casefold()
            for path in (written_paths or set())
            if str(path or "").strip()
        }
        if not written_basenames:
            return 0

        # Proximity guard: only auto-complete tasks near the current active task
        first_todo_idx = next(
            (i for i, item in enumerate(items, start=1) if not item.get("completed", False)),
            None,
        )

        completed_indices: list[int] = []
        for idx, item in enumerate(items, start=1):
            try:
                if item.get("completed", False):
                    continue
                content = str(item.get("content", "") or "").strip()
            except Exception:
                continue
            if not content:
                continue

            # Skip tasks that are too far ahead of the current active task
            if first_todo_idx is not None and idx > first_todo_idx + 3:
                continue

            # Only auto-complete tasks with write/create/edit semantics
            try:
                from core.i18n_task_keywords import (
                    detect_task_language,
                    task_text_is_compound_action,
                    task_text_matches_category,
                )
                folded = content.translate(str.maketrans({
                    'ç': 'c', 'Ç': 'c', 'ğ': 'g', 'Ğ': 'g', 'ı': 'i', 'İ': 'i',
                    'ö': 'o', 'Ö': 'o', 'ş': 's', 'Ş': 's', 'ü': 'u', 'Ü': 'u',
                })).lower()
                lang = detect_task_language(folded)
                has_write_semantics = (
                    task_text_matches_category(folded, lang, "create")
                    or task_text_matches_category(folded, lang, "edit")
                )
                if not has_write_semantics:
                    continue

                # Compound task guard: tasks that mix multiple action categories
                # (e.g. "add X, detect Y, report Z, fix W") must not be completed
                # by the first file write. Let the AI finish all sub-actions and
                # explicitly mark the task complete.
                if task_text_is_compound_action(content):
                    continue
            except Exception:
                continue

            # Check if any written file basename appears in the task content
            task_filenames = self._extract_todo_task_filenames(content)
            task_basenames = {
                os.path.basename(str(f)).strip().casefold()
                for f in task_filenames
            }
            matched_basenames = task_basenames & written_basenames
            if not matched_basenames:
                continue

            # Earlier-pending guard: if a pending task BEFORE this one also
            # references any of the matched files, the write most plausibly
            # belongs to that earlier task (e.g. Phase 4 "corrupt posts.json"
            # must not auto-complete Phase 7 "fix posts.json").
            earlier_claims = False
            for e_idx in range(1, idx):
                e_item = items[e_idx - 1]
                if e_item.get("completed", False):
                    continue
                e_content = str(e_item.get("content", "") or "").strip()
                if not e_content:
                    continue
                e_basenames = {
                    os.path.basename(str(f)).strip().casefold()
                    for f in self._extract_todo_task_filenames(e_content)
                }
                if e_basenames & matched_basenames:
                    earlier_claims = True
                    break
            if earlier_claims:
                continue

            # Phase 1.1: record action in lifecycle before attempting completion
            try:
                from core.task_lifecycle import TaskLifecycle
                lifecycle_dict = item.get("lifecycle")
                if lifecycle_dict:
                    lifecycle = TaskLifecycle.from_dict(lifecycle_dict)
                    lifecycle.mark_action_done()
                    item["lifecycle"] = lifecycle.to_dict()
            except Exception:
                pass

            try:
                if self.mark_todo_task_completed(content, task_index=idx):
                    completed_indices.append(idx)
            except Exception:
                continue

        if completed_indices:
            count = len(completed_indices)
            preview = ", ".join(f"#{i}" for i in completed_indices[:4])
            if len(completed_indices) > 4:
                preview += ", ..."
            self.after(0, lambda n=count, p=preview: self._update_chat(
                f"✅ {n} tasks auto-completed based on written files ({p}).\n",
                "system",
            ))
            return count

        return 0

    def _parse_todo_content_to_title_and_tasks(self: Any, todo_content: str) -> tuple[str, list]:
        task_contents: list[str] = []
        task_completed: list[bool] = []

        title = "Task List"
        for line in str(todo_content or '').split('\n'):
            line = line.strip()
            if not line:
                continue
            raw_task: Optional[str] = None
            forced_completed = False
            if line.startswith('## '):
                title = line[3:].strip()
                continue
            if line.startswith('# '):
                title = line[2:].strip()
                continue
            if ':' in line and not line.startswith('-') and not line.startswith('•') and not line.startswith('[ ]') and not line.startswith('[x]') and not line.startswith('[X]') and not re.match(r'^\d+\.', line):
                potential_title = line.split(':')[0].strip()
                if len(potential_title) < 50:
                    title = potential_title
                continue
            if line.startswith('- [ ]'):
                raw_task = line[5:].strip()
            elif line.startswith('- [x]') or line.startswith('- [X]'):
                raw_task = line[5:].strip()
                forced_completed = True
            elif line.startswith('[ ]'):
                raw_task = line[3:].strip()
                raw_task = re.sub(r'^\d+\.\s*', '', raw_task)
            elif line.startswith('[x]') or line.startswith('[X]'):
                raw_task = line[3:].strip()
                raw_task = re.sub(r'^\d+\.\s*', '', raw_task)
                forced_completed = True
            elif line.startswith('-') or line.startswith('•'):
                raw_task = line[1:].strip()
            elif re.match(r'^\d+\.', line):
                raw_task = re.sub(r'^\d+\.', '', line).strip()

            if not raw_task:
                continue
            clean, inline_completed = _strip_completion_marker(raw_task)
            if not clean:
                continue
            task_contents.append(clean)
            task_completed.append(forced_completed or inline_completed)

        if not task_contents:
            return title, []

        if len(task_contents) > 50 and not getattr(self, '_is_orchestration_blocking_disabled', lambda: False)():
            task_count_limit = len(task_contents)
            dropped_tasks = task_contents[50:]
            dropped_text = "; ".join(dropped_tasks)
            logging.warning(
                f"TODO_LIST truncated from {task_count_limit} to 50 tasks. Dropped tasks: {dropped_text}"
            )
            self.after(
                0,
                lambda n=task_count_limit, dropped=dropped_text: self._update_chat(
                    f"⚠️ Warning: TODO_LIST has {n} tasks (max 50). AI should keep TODO_LIST focused. Dropped tasks: {dropped}\n",
                    "warning",
                ),
            )
            task_contents = task_contents[:50]
            task_completed = task_completed[:50]

        task_contents = self._normalize_tasks_for_request(task_contents)
        if len(task_completed) > len(task_contents):
            task_completed = task_completed[: len(task_contents)]
        elif len(task_completed) < len(task_contents):
            task_completed.extend([False] * (len(task_contents) - len(task_completed)))

        todo_widget = self._get_active_todo_widget()
        existing_items = []
        if todo_widget and getattr(todo_widget, 'current_list', None):
            existing_items = list(todo_widget.current_list.get('items', []) or [])
        is_system_followup = bool(getattr(self, '_is_system_followup_active', lambda: False)())
        if (
            task_contents
            and len(task_contents) > 1
            and task_completed
            and all(task_completed)
            and not existing_items
            and not is_system_followup
        ):
            logging.info(
                "Initial TODO_LIST arrived fully completed; downgrading to pending plan state"
            )
            task_completed = [False] * len(task_contents)

        if any(task_completed):
            tasks: list = [
                {"content": content, "completed": bool(done)}
                for content, done in zip(task_contents, task_completed)
            ]
        else:
            tasks = list(task_contents)
        return title, tasks

    def _normalize_todo_task_key(self: Any, task_content: str) -> str:
        return re.sub(r'\s+', ' ', str(task_content or '').strip()).casefold()

    def _merge_preserved_todo_completion_state(self: Any, tasks: list) -> list[dict[str, Any]]:
        normalized_tasks: list[dict[str, Any]] = []
        for entry in tasks or []:
            if isinstance(entry, dict):
                content = str(entry.get('content', '') or '').strip()
                completed = bool(entry.get('completed', False))
            else:
                content = str(entry or '').strip()
                completed = False
            if not content:
                continue
            normalized_tasks.append({'content': content, 'completed': completed})

        todo_widget = self._get_active_todo_widget()
        existing_items = list((getattr(todo_widget, 'current_list', {}) or {}).get('items', []) or [])
        if not normalized_tasks or not existing_items:
            return normalized_tasks

        completed_counts: Counter[str] = Counter()
        existing_keys: list[str] = []
        for item in existing_items:
            key = self._normalize_todo_task_key(item.get('content', ''))
            if not key:
                continue
            existing_keys.append(key)
            if item.get('completed', False):
                completed_counts[key] += 1

        incoming_keys = [self._normalize_todo_task_key(task['content']) for task in normalized_tasks if task.get('content')]
        overlap = sum(1 for key in incoming_keys if key and key in existing_keys)
        overlap_threshold = max(1, min(len(incoming_keys), len(existing_keys)) // 2)
        should_preserve = bool(
            overlap and (
                bool(getattr(self, '_is_system_followup_active', lambda: False)())
                or overlap >= overlap_threshold
            )
        )
        if not should_preserve:
            return normalized_tasks

        merged_tasks: list[dict[str, Any]] = []
        for task in normalized_tasks:
            key = self._normalize_todo_task_key(task.get('content', ''))
            completed = bool(task.get('completed', False))
            if key and not completed and completed_counts.get(key, 0) > 0:
                completed = True
                completed_counts[key] -= 1
            merged_tasks.append({'content': task['content'], 'completed': completed})
        return merged_tasks

    def _restore_todo_state_from_chat_messages(self: Any, messages: Optional[list[dict[str, Any]]] = None) -> None:
        source_messages = messages if isinstance(messages, list) else list(getattr(self, 'chat_messages', []) or [])
        self.clear_todo_list()
        if not source_messages:
            return

        restored_any_todo = False
        for message in source_messages:
            if not isinstance(message, dict):
                continue
            if str(message.get('role') or '').strip().lower() != 'assistant':
                continue
            content = str(message.get('content', '') or '')
            if not content:
                continue

            todo_matches = re.findall(r'<TODO_LIST>(.*?)</TODO_LIST>', content, re.DOTALL | re.IGNORECASE)
            for todo_content in todo_matches:
                title, tasks = self._parse_todo_content_to_title_and_tasks(todo_content)
                if tasks:
                    self.update_todo_list_from_ai(title, tasks)
                    restored_any_todo = True

            completion_records = extract_explicit_task_completion_records(content)
            if completion_records:
                self._process_task_completions_from_ai(completion_records)

            if restored_any_todo and extract_all_tasks_completed_message(content) is not None:
                todo_widget = self._get_active_todo_widget()
                if todo_widget and getattr(todo_widget, 'current_list', None):
                    for item in list(todo_widget.current_list.get('items', []) or []):
                        item['completed'] = True
                    todo_widget.update_display()
                    self._sync_restored_todo_task_tracker(todo_widget.current_list)

        if not restored_any_todo:
            self.clear_todo_list()

    def _process_todo_lists_from_ai(self: Any, todo_lists: list[str]) -> None:
        for todo_content in list(todo_lists or []):
            try:
                # State machine gating: TODO_LIST only acceptable in idle/planning
                try:
                    sm = getattr(self, '_orchestration_sm', None)
                    if sm is not None and not sm.is_acceptable_event("todo_list"):
                        logging.warning(
                            "[orchestration_sm] TODO_LIST rejected in state %s; skipping.",
                            sm.state.value,
                        )
                        continue
                except Exception as sm_err:
                    logging.debug(f"[orchestration_sm] TODO_LIST gating error: {sm_err}")

                self._update_chat(f"\n[AI Task Plan]:\n{todo_content}\n", "system")

                title, tasks = self._parse_todo_content_to_title_and_tasks(todo_content)
                if not tasks:
                    continue

                self.update_todo_list_from_ai(title, tasks)
                object.__getattribute__(self, "__dict__")["_todo_list_updated_this_turn"] = True
                updated_task_count = len(tasks)
                self.after(0, lambda t=title, n=updated_task_count: self._update_chat(f"✅ Todo list updated: {t} with {n} tasks\n", "system"))

                # Historical note: this branch used to rewrite the just-parsed
                # assistant turn's `<TODO_LIST>...</TODO_LIST>` block in
                # chat_messages to `[TODO: tek görev normalize edildi …]` as a
                # context-compression step. In practice this had two harmful
                # side effects and zero upside:
                #   1. The model saw its own prior assistant turn with the
                #      task list wiped out, so after a terminal verification
                #      step it had no memory of which tasks remained and
                #      looped on the same terminal command until the
                #      repeat-detector stopped it (observed 2026-04-26 on the
                #      "premium UO site" session).
                #   2. The UI re-renders from chat_messages and surfaced the
                #      misleading stub as an assistant message — users saw
                #      an "AI: [TODO: tek görev normalize edildi …]" line
                #      with no real content.
                # `_normalize_tasks_for_request` has been a no-op for a while
                # (it just returns the input), so the stub's claim of
                # normalization was false to begin with. Keep the parsed
                # TODO_LIST in history verbatim; the token cost is minor and
                # the model needs that self-context to continue correctly.
            except Exception as error:
                logging.error(f"Error parsing TODO_LIST: {error}")
                self.after(0, lambda err=error: self._update_chat(f"❌ Error processing todo list: {err}\n", "error"))

    def _process_task_completions_from_ai(
        self: Any, task_completions: list, response_text: Optional[str] = None
    ) -> None:
        """AI'dan gelen `<TASK_COMPLETED>` kayıtlarını tracker + widget'a yansıt.

        `task_completions` artık iki formatta olabilir:
          - `List[str]`: backward-compat, sadece text-based match
          - `List[Dict]`: `{"text": str, "index": Optional[int]}` — `index`
            varsa kanonik pozisyon bazlı eşleme denenir, bulunmazsa text'e düşer.

        `response_text` verilirse, explicit tag'ler işlendikten sonra emit/print/
        output tipindeki mevcut pending task'in beklenen artifact'ı yanıt içinde
        bulunuyorsa implicit tamamlama olarak işlenir. Bu, model `<TASK_COMPLETED>`
        tag'ini unuttuğunda ancak görevin çıktısını ürettiğinde son task'ı
        takılı kalmaktan kurtarır.

        Eşleme başarısız olan her kayıt `task_completions_ignored` turn-quality
        sayacını artırır ve app.log'a WARNING düşürür; böylece sessiz drop
        gözlenebilir olur.
        """
        if not task_completions and not response_text:
            return

        try:
            logging.info(f"🔄 Processing {len(task_completions)} task completions")
            any_success = False
            successful_completion_count = 0
            for entry in task_completions:
                if isinstance(entry, dict):
                    task_description = str(entry.get("text") or "").strip()
                    task_index = entry.get("index")
                else:
                    task_description = str(entry or "").strip()
                    task_index = None
                if not task_description:
                    continue

                # Verification-class completion gate: refuse hallucinated
                # "Both verification scripts passed" markers when the last
                # verification command actually failed on the current file
                # generation. See `is_verification_task_completion_blocked`
                # in `core.request_manager` for the exact predicate.
                verification_block_reason = ""
                blocked_status_label = ""
                try:
                    from core.request_manager import is_verification_task_completion_blocked

                    turn_state = ensure_turn_runtime_state(self)
                    blocked_status_label = str(turn_state.verification_status or "")
                    with get_lock_or_nullcontext(self, '_file_change_generation_lock'):
                        _fchg = int(getattr(self, '_file_change_generation', 0) or 0)
                    verification_block_reason = is_verification_task_completion_blocked(
                        task_description,
                        turn_state.verification_status,
                        turn_state.verification_generation,
                        _fchg,
                    )
                except Exception as gate_err:
                    logging.debug(f"Verification completion gate skipped: {gate_err}")

                if verification_block_reason:
                    logging.warning(
                        "⛔ Verification-class TASK_COMPLETED refused "
                        f"(index={task_index!r}, status={blocked_status_label!r}, "
                        f"text={task_description[:80]!r})"
                    )
                    self.after(
                        0,
                        lambda desc=task_description, reason=verification_block_reason: self._update_chat(
                            f"⛔ Task completion refused: {desc}\n→ {reason}\n",
                            "warning",
                        ),
                    )
                    try:
                        self._bump_turn_quality_metric('task_completions_refused_verification_failed')
                    except Exception:
                        pass
                    continue

                # State machine gating: TASK_COMPLETED only in executing/verifying/completing
                try:
                    sm = getattr(self, '_orchestration_sm', None)
                    if sm is not None and not sm.is_acceptable_event("task_completed"):
                        logging.warning(
                            "[orchestration_sm] TASK_COMPLETED rejected in state %s; skipping.",
                            sm.state.value,
                        )
                        continue
                except Exception as sm_err:
                    logging.debug(f"[orchestration_sm] TASK_COMPLETED gating error: {sm_err}")

                # Emit/print/output tasks require the actual artifact to appear in
                # the response text OUTSIDE of the formal <TASK_COMPLETED> tag.
                # A bare tag with the task description inside is not enough.
                artifact = _extract_emit_artifact(task_description)
                if artifact and response_text:
                    _response_without_tags = re.sub(
                        r'<TASK_COMPLETED\b[^>]*>.*?</TASK_COMPLETED>', '', response_text, flags=re.DOTALL | re.IGNORECASE
                    )
                    if not _response_contains_artifact(_response_without_tags, artifact):
                        logging.info(
                            "TASK_COMPLETED ignored for emit task (artifact not in response): "
                            f"{task_description[:80]!r}"
                        )
                        try:
                            self._bump_turn_quality_metric('task_completions_ignored')
                        except Exception:
                            pass
                        continue

                if task_index is None:
                    marked = self.mark_todo_task_completed(task_description)
                else:
                    marked = self.mark_todo_task_completed(task_description, task_index=task_index)
                if marked:
                    any_success = True
                    successful_completion_count += 1
                    self._gap4_actual_changes = getattr(self, '_gap4_actual_changes', 0) + 1
                    # Reset loop guard: a completed task means new task context.
                    # Prevents false positive when read-only verification commands
                    # (e.g. Get-Content) repeat across different tasks.
                    self._recent_terminal_history = []
                    logging.info(f"✅ Marked task as completed: {task_description}")
                    self.after(0, lambda desc=task_description: self._update_chat(f"✅ Task completed: {desc}\n", "system"))
                elif self._is_todo_task_already_completed(task_description, task_index=task_index):
                    logging.info(
                        "Duplicate <TASK_COMPLETED> tag for already-completed task "
                        f"(index={task_index!r}, text={task_description[:80]!r})"
                    )
                else:
                    logging.info(
                        "TASK_COMPLETED could not be applied "
                        f"(index={task_index!r}, text={task_description[:80]!r}) — "
                        "not found, already completed, or blocked by lifecycle/validation gate"
                    )
                    try:
                        self._bump_turn_quality_metric('task_completions_ignored')
                    except Exception:
                        pass

            # Implicit completion fallback: after explicit tags are applied, if a
            # pending emit/print/output task's expected artifact appears in the
            # response, mark it complete without requiring a formal tag.
            if response_text:
                try:
                    from core.task_tracker import get_task_tracker

                    tracker = get_task_tracker()
                    if tracker.is_active and tracker.get_remaining_count() > 0:
                        for implicit in detect_implicit_task_completion_records(
                            response_text, tracker.get_pending_tasks()
                        ):
                            task_description = str(implicit.get("text") or "").strip()
                            if not task_description:
                                continue
                            if self._is_todo_task_already_completed(task_description):
                                logging.info(
                                    "Implicit task completion already completed explicitly: %s",
                                    task_description[:80],
                                )
                                continue
                            marked = self.mark_todo_task_completed(task_description)
                            if marked:
                                any_success = True
                                successful_completion_count += 1
                                self._gap4_actual_changes = getattr(self, '_gap4_actual_changes', 0) + 1
                                self._recent_terminal_history = []
                                logging.info(f"✅ Marked task as implicitly completed: {task_description}")
                                self.after(
                                    0,
                                    lambda desc=task_description: self._update_chat(
                                        f"✅ Auto-completed: {desc}\n", "system"
                                    ),
                                )
                            else:
                                logging.info(
                                    "Implicit task completion could not be applied: %s",
                                    task_description[:80],
                                )
                                try:
                                    self._bump_turn_quality_metric('task_completions_ignored')
                                except Exception:
                                    pass
                except Exception as implicit_err:
                    logging.debug("Implicit task completion detection skipped: %s", implicit_err)

                # State-based implicit completion: verify pending tasks against
                # actual file contents when the model performed the work but
                # forgot to emit the formal tag. This covers deterministic
                # patterns like SEARCH_REPLACE X: A → B and WRITE_FILE X.
                try:
                    from core.task_tracker import get_task_tracker

                    tracker = get_task_tracker()
                    read_file_fn = getattr(self, 'file_manager', None)
                    if read_file_fn is not None:
                        read_file_fn = getattr(read_file_fn, 'read_file', None)
                    if read_file_fn and response_text and tracker.is_active and tracker.get_remaining_count() > 0:
                        for implicit in detect_state_based_task_completion_records(
                            response_text, tracker.get_pending_tasks(), read_file_fn
                        ):
                            task_description = str(implicit.get("text") or "").strip()
                            if not task_description:
                                continue
                            if self._is_todo_task_already_completed(task_description):
                                logging.info(
                                    "State-based task completion already completed: %s",
                                    task_description[:80],
                                )
                                continue
                            marked = self.mark_todo_task_completed(task_description)
                            if marked:
                                any_success = True
                                successful_completion_count += 1
                                self._gap4_actual_changes = getattr(self, '_gap4_actual_changes', 0) + 1
                                self._recent_terminal_history = []
                                logging.info(f"✅ Marked task as state-completed: {task_description}")
                                self.after(
                                    0,
                                    lambda desc=task_description: self._update_chat(
                                        f"✅ Auto-completed from state: {desc}\n", "system"
                                    ),
                                )
                            else:
                                logging.info(
                                    "State-based task completion could not be applied: %s",
                                    task_description[:80],
                                )
                                try:
                                    self._bump_turn_quality_metric('task_completions_ignored')
                                except Exception:
                                    pass
                except Exception as state_err:
                    logging.debug("State-based task completion detection skipped: %s", state_err)

            if successful_completion_count > 0:
                try:
                    self._bump_turn_quality_metric('bulk_completion_count', successful_completion_count)
                except Exception:
                    pass

            if any_success:
                reset_turn_completion_tracking(self)
        except Exception as error:
            logging.error(f"Error processing task completions: {error}")
            self.after(0, lambda err=error: self._update_chat(f"❌ Error marking task as completed: {err}\n", "error"))

    def _announce_completed_todo_state(self: Any) -> None:
        todo_widget = self._get_active_todo_widget()
        if not todo_widget or not getattr(todo_widget, 'current_list', None):
            return

        tasks = todo_widget.current_list.get('items', []) or []
        if not tasks:
            return

        completed_tasks = [task for task in tasks if task.get('completed', False)]
        if len(completed_tasks) != len(tasks):
            return

        can_finish, blockers, _ = self._can_finalize_todo_completion()
        if not can_finish or blockers:
            return

        # Only announce when the shared completion gate has actually accepted the
        # signal, and only once per turn to avoid duplicate banners when both the
        # TaskTracker callback and the explicit <ALL_TASKS_COMPLETED> tag fire.
        completion_state = ensure_turn_runtime_state(self).completion_state
        if not completion_state.finalized:
            return
        if completion_state.completion_announced:
            return
        completion_state.completion_announced = True

        logging.info("🎉 All tasks completed!")
        self.after(0, lambda: self._update_chat("\n🎉 **ALL TASKS COMPLETED!**\n", "success"))
        self.after(0, lambda: self._update_chat("✅ AI has finished all tasks from the initial TODO_LIST.\n", "system"))
        self.after(0, lambda: self._update_chat("📋 AI should now STOP and not create new tasks.\n", "system"))

    def refresh_todo_widget(self: Any) -> None:
        try:
            if hasattr(self, 'chat_todo_widget'):
                if not self.chat_todo_widget.auto_load:
                    logging.debug("🔄 Skipping todo widget refresh - auto_load is disabled")
                    return
                self.chat_todo_widget.refresh_data()
        except Exception as error:
            logging.error(f"Error refreshing todo widget: {error}")

    def update_todo_progress(self: Any, task_id: Optional[str] = None) -> None:
        try:
            if hasattr(self, 'chat_todo_widget'):
                if task_id:
                    self.chat_todo_widget.mark_task_completed(task_id)
                else:
                    if not self.chat_todo_widget.auto_load:
                        logging.debug("🔄 Skipping todo progress refresh - auto_load is disabled")
                        return
                    self.chat_todo_widget.refresh_data()
        except Exception as error:
            logging.error(f"Error updating todo progress: {error}")

    def update_todo_list_from_ai(self: Any, title: str, tasks: list) -> None:
        try:
            if hasattr(self, 'chat_todo_widget'):
                merged_tasks = self._merge_preserved_todo_completion_state(tasks)
                widget_tasks: list = []
                for entry in merged_tasks:
                    if entry.get('completed'):
                        widget_tasks.append({
                            'content': entry.get('content', ''),
                            'completed': True,
                        })
                    else:
                        widget_tasks.append(entry.get('content', ''))

                self.chat_todo_widget.update_todo_list_from_ai(title, widget_tasks)

                from core.task_tracker import get_task_tracker

                task_tracker = get_task_tracker()
                tracker_contents: list[str] = []
                pre_completed: list[str] = []
                for entry in merged_tasks:
                    content = str(entry.get("content", "") or "").strip()
                    if not content:
                        continue
                    tracker_contents.append(content)
                    if entry.get("completed"):
                        pre_completed.append(content)
                task_tracker.set_tasks(tracker_contents, title)
                for content in pre_completed:
                    try:
                        task_tracker.mark_completed(content)
                    except Exception:
                        pass

                def on_all_completed() -> None:
                    can_finish, unfilled, _ = self._can_accept_completion_signal()
                    if not can_finish:
                        logging.info(f"TaskTracker completion ignored; placeholders remain: {unfilled}")
                        return
                    logging.info("TaskTracker reported all tasks completed; invoking shared finalization gate")
                    result = self._finalize_all_tasks_completed_signal("TaskTracker completion")
                    match result:
                        case FinalizeResult.FINALIZED:
                            logging.info("TaskTracker completion finalized by shared gate")
                        case FinalizeResult.ALREADY_FINALIZED:
                            logging.info(
                                "TaskTracker completion callback fired after explicit "
                                "<ALL_TASKS_COMPLETED>; duplicate signal ignored"
                            )
                        case FinalizeResult.BLOCKED:
                            logging.info(
                                "TaskTracker completion re-rejected at finalize gate; "
                                "remaining-task followup will handle next turn"
                            )

                task_tracker.on_all_completed(on_all_completed)

                logging.info(f"✅ Todo list and TaskTracker synchronized: {title} with {len(merged_tasks)} tasks")

        except Exception as error:
            logging.error(f"Error updating todo list from AI: {error}")

    def clear_todo_list(self: Any) -> None:
        try:
            if hasattr(self, '_set_pending_restored_todo_state'):
                self._set_pending_restored_todo_state(None)
            if hasattr(self, 'chat_todo_widget'):
                logging.info("🧹 Clearing todo list for new chat")
                self.chat_todo_widget.clear_todo_list()
                logging.info(
                    f"✅ Todo list cleared. auto_load={self.chat_todo_widget.auto_load}, "
                    f"current_list={self.chat_todo_widget.current_list}"
                )

            try:
                from core.task_tracker import reset_task_tracker

                reset_task_tracker()
                logging.info("🧹 TaskTracker reset")
            except Exception as error:
                logging.debug(f"Error resetting TaskTracker: {error}")
        except Exception as error:
            logging.error(f"Error clearing todo list: {error}")

    def _get_active_todo_widget(self: Any):
        return getattr(self, 'chat_todo_widget', None) or getattr(self, 'todo_widget', None)

    def _has_completed_todo_list_state(self: Any) -> bool:
        todo_widget = self._get_active_todo_widget()
        if not todo_widget or not getattr(todo_widget, 'current_list', None):
            return False

        tasks = todo_widget.current_list.get('items', []) or []
        if not tasks:
            return False

        return all(task.get('completed', False) for task in tasks)

    def _sync_restored_todo_task_tracker(self: Any, todo_list: Optional[dict[str, Any]]) -> None:
        try:
            from core.task_tracker import get_task_tracker, reset_task_tracker

            items = list((todo_list or {}).get('items', []) or [])
            all_tasks = [
                str(item.get('content', '') or '').strip()
                for item in items
                if str(item.get('content', '') or '').strip()
            ]
            pre_completed = [
                str(item.get('content', '') or '').strip()
                for item in items
                if item.get('completed', False) and str(item.get('content', '') or '').strip()
            ]
            if not all_tasks:
                reset_task_tracker()
                logging.info("✅ TaskTracker reset for restored todo list with no active tasks")
                return

            task_tracker = get_task_tracker()
            task_tracker.set_tasks(all_tasks, (todo_list or {}).get('title', 'Task List'), (todo_list or {}).get('id'))
            for content in pre_completed:
                try:
                    task_tracker.mark_completed(content)
                except Exception:
                    pass
            logging.info(
                f"✅ TaskTracker synced with restored todo list: {len(all_tasks)} total tasks, "
                f"{len(pre_completed)} pre-completed"
            )
        except Exception as error:
            logging.debug(f"Error syncing TaskTracker with restored todo list: {error}")

    def _set_pending_restored_todo_state(self: Any, todo_data: Optional[dict[str, Any]]) -> None:
        self._pending_restored_todo_data = todo_data

    def _restore_todo_widget_state(self: Any, todo_data: Optional[dict[str, Any]], announce: bool = True) -> bool:
        if todo_data is not None and not isinstance(todo_data, dict):
            todo_data = None

        if not todo_data:
            self._set_pending_restored_todo_state(None)
            todo_widget = getattr(self, 'chat_todo_widget', None)
            if todo_widget:
                try:
                    if hasattr(todo_widget, 'clear_todo_list'):
                        todo_widget.clear_todo_list()
                    else:
                        todo_widget.current_list = None
                        todo_widget.update_display()
                except Exception as error:
                    logging.debug(f"Error clearing restored todo widget state: {error}")
            try:
                self._sync_restored_todo_task_tracker(None)
            except Exception:
                pass
            return False

        todo_widget = getattr(self, 'chat_todo_widget', None)
        if not todo_widget:
            self._set_pending_restored_todo_state(todo_data)
            return False

        try:
            todo_widget.current_list = todo_data
            todo_widget.update_display()
            self._set_pending_restored_todo_state(None)
            if announce and hasattr(self, '_update_chat'):
                self._update_chat("Todo list restored.\n", "system")
            self._sync_restored_todo_task_tracker(todo_data)
            return True
        except Exception as error:
            if announce and hasattr(self, '_update_chat'):
                self._update_chat(f"[WARNING] Todo list restore failed: {error}\n", "warning")
            logging.error(f"Error restoring todo widget state: {error}")
            return False

    def _schedule_todo_widget_retry(self: Any, delay_ms: int = _TODO_WIDGET_RETRY_DELAY_MS) -> bool:
        pending_after_id = getattr(self, '_todo_widget_ensure_after_id', None)
        if pending_after_id is not None:
            return True

        retry_count = int(getattr(self, '_todo_widget_ensure_retry_count', 0) or 0)
        if retry_count >= _TODO_WIDGET_MAX_RETRIES:
            logging.warning("Todo widget ensure retries exceeded; leaving widget creation idle")
            return False

        self._todo_widget_ensure_retry_count = retry_count + 1

        def retry() -> None:
            self._todo_widget_ensure_after_id = None
            self._ensure_todo_widget()

        try:
            self._todo_widget_ensure_after_id = self.after(delay_ms, retry)
            return True
        except Exception as error:
            self._todo_widget_ensure_after_id = None
            logging.error(f"Error scheduling todo widget retry: {error}")
            return False

    def _ensure_todo_widget(self: Any) -> None:
        try:
            if not hasattr(self, 'chat_middle_frame'):
                self._schedule_todo_widget_retry()
                return

            if not self.chat_middle_frame.winfo_exists():
                self._schedule_todo_widget_retry()
                return

            self._todo_widget_ensure_retry_count = 0

            todo_widget = getattr(self, 'chat_todo_widget', None)
            if todo_widget is not None and hasattr(todo_widget, 'winfo_exists'):
                try:
                    if not todo_widget.winfo_exists():
                        self.chat_todo_widget = None
                        todo_widget = None
                except Exception:
                    self.chat_todo_widget = None
                    todo_widget = None

            if todo_widget is None:
                self._add_todo_widget_if_needed()
                todo_widget = getattr(self, 'chat_todo_widget', None)

            pending_todo = getattr(self, '_pending_restored_todo_data', None)
            if pending_todo and todo_widget is not None:
                self._restore_todo_widget_state(pending_todo)
        except Exception as error:
            logging.error(f"Error ensuring todo widget: {error}")

    def _add_todo_widget_if_needed(self: Any) -> None:
        try:
            if hasattr(self, 'chat_todo_widget') and self.chat_todo_widget is not None:
                return

            self.chat_todo_widget = TodoListWidget(self.chat_middle_frame)
            self.chat_todo_widget.grid(row=0, column=0, columnspan=2, sticky="ew", padx=10, pady=(0, 10))

            # Use workspace-scoped persistence if a project root is known.
            _workspace_root = getattr(self, 'file_manager', None)
            _workspace_root = getattr(_workspace_root, 'root_path', None) or getattr(self, 'project_path', None)
            if _workspace_root:
                self.chat_todo_widget.todo_file = os.path.join(
                    os.path.normpath(_workspace_root), ".vato_index", "todo_state.json"
                )
            self.chat_todo_widget.load_todo_data()

            pending_todo = getattr(self, '_pending_restored_todo_data', None)
            if pending_todo:
                self._restore_todo_widget_state(pending_todo)

            logging.info("Todo widget added to chat container")
        except Exception as error:
            logging.error(f"Error adding todo widget: {error}")
