from __future__ import annotations

import json
import logging
import os
import re
import tkinter as tk
from typing import Any

from core.file_write_audit import log_write_file_result


class MainWindowEditorMixin:
    """Editor state and current-file helpers for MainWindow."""

    def _try_html_element_replace_fallback(self: Any, current_content: str, candidate: str):
        current_text = str(current_content or '')
        candidate_text = str(candidate or '').strip()
        if not current_text or not candidate_text:
            return False, '', ''

        lower = current_text.lower()
        match_tag = re.search(r'<\s*([a-zA-Z][a-zA-Z0-9:-]*)\b', candidate_text)
        tag_name = match_tag.group(1) if match_tag else ""
        match_id = re.search(r'\bid\s*=\s*["\']([^"\']+)["\']', candidate_text, re.IGNORECASE)
        match_class = re.search(r'\bclass\s*=\s*["\']([^"\']+)["\']', candidate_text, re.IGNORECASE)

        def find_tag_range(text: str, open_tag_start: int, resolved_tag_name: str):
            if open_tag_start is None or open_tag_start < 0:
                return None
            if not resolved_tag_name:
                return None
            tag_re = re.compile(rf'</?{re.escape(resolved_tag_name)}\b[^>]*>', re.IGNORECASE)
            depth = 0
            started = False
            start_pos = None
            for match in tag_re.finditer(text, open_tag_start):
                tag = match.group(0)
                if tag.lower().startswith(f"<{resolved_tag_name.lower()}"):
                    if not started:
                        started = True
                        start_pos = match.start()
                    depth += 1
                else:
                    if started:
                        depth -= 1
                        if depth <= 0:
                            return (start_pos, match.end())
            return None

        def replace_at_open(open_idx: int):
            lt = current_text.rfind("<", 0, open_idx + 1)
            if lt == -1:
                return False, '', ''
            match_open = re.match(r'<\s*([a-zA-Z][a-zA-Z0-9:-]*)\b', current_text[lt:])
            resolved_tag_name = match_open.group(1) if match_open else tag_name
            tag_range = find_tag_range(current_text, lt, resolved_tag_name)
            if not tag_range:
                return False, '', ''
            block = candidate_text
            if not block.endswith("\n"):
                block += "\n"
            return True, current_text[:tag_range[0]] + block + current_text[tag_range[1]:], "html:element_replace"

        if match_id:
            id_value = match_id.group(1)
            id_pos = lower.find(f'id="{id_value.lower()}"')
            if id_pos != -1:
                return replace_at_open(id_pos)

        if match_class:
            class_name = match_class.group(1).strip().split()[0] if match_class.group(1).strip() else ""
            if class_name:
                class_pos = lower.find(f'class="{class_name.lower()}"')
                if class_pos != -1:
                    return replace_at_open(class_pos)

        return False, '', ''

    def _try_html_append_before_body_fallback(
        self: Any,
        current_content: str,
        candidate: str,
        *,
        validation_rewrite_active: bool = False,
    ):
        current_text = str(current_content or '')
        candidate_text = str(candidate or '')
        stripped_candidate = candidate_text.strip()
        if not current_text or not stripped_candidate or validation_rewrite_active:
            return False, '', ''

        safe_append_html = bool(
            re.match(r'^<\s*(section|article|div|aside|nav|footer)\b', stripped_candidate, re.IGNORECASE)
        )
        if re.search(r'<\s*/?\s*(html|head|body|title|meta|link|script|main|header)\b', stripped_candidate.lower(), re.IGNORECASE):
            safe_append_html = False
        body_close = re.search(r'</body\s*>', current_text, re.IGNORECASE)
        if not body_close or not safe_append_html:
            return False, '', ''

        block = candidate_text
        if not block.endswith("\n"):
            block += "\n"
        insert_pos = body_close.start()
        return True, current_text[:insert_pos] + "\n" + block + current_text[insert_pos:], "html:append_before_body"

    def _try_html_js_named_block_replace_fallback(self: Any, current_content: str, replace_text: str):
        applied, new_content, _strategy = self._try_js_named_block_replace_fallback(current_content, replace_text)
        if not applied:
            return False, '', ''
        return True, new_content, "html:js_named_block_replace"

    def _try_html_move_profile_to_hero_fallback(self: Any, current_content: str, replace_text: str):
        current_text = str(current_content or '')
        block_text = str(replace_text or '')
        if not current_text or not block_text.strip():
            return '', '', ''

        lower_current = current_text.lower()
        lower_block = block_text.lower()
        if 'class="hero-image"' not in lower_block or 'class="profile-placeholder"' not in lower_block:
            return '', '', ''

        def find_div_range(text: str, start_idx: int) -> tuple[int, int] | None:
            if start_idx is None or start_idx < 0:
                return None
            tag_re = re.compile(r'</?div\b[^>]*>', re.IGNORECASE)
            depth = 0
            started = False
            start_pos: int | None = None
            for match in tag_re.finditer(text, start_idx):
                tag = match.group(0)
                if tag.lower().startswith("<div"):
                    if not started:
                        started = True
                        start_pos = match.start()
                    depth += 1
                else:
                    if started:
                        depth -= 1
                        if depth <= 0 and start_pos is not None:
                            return (start_pos, match.end())
            return None

        hero_start = lower_current.find('<div class="hero-image"')
        placeholder_start = lower_current.find('<div class="profile-placeholder"')
        hero_range = find_div_range(current_text, hero_start)
        placeholder_range = find_div_range(current_text, placeholder_start)
        if hero_range is None or placeholder_range is None:
            return '', '', ''

        hero_start_pos, hero_end_pos = hero_range
        placeholder_start_pos, placeholder_end_pos = placeholder_range
        if hero_start_pos <= placeholder_start_pos and placeholder_end_pos <= hero_end_pos:
            return 'noop', '', ''

        placeholder_html = current_text[placeholder_start_pos:placeholder_end_pos].strip("\n")
        without_placeholder = current_text[:placeholder_start_pos] + current_text[placeholder_end_pos:]

        hero_start2 = without_placeholder.lower().find('<div class="hero-image"')
        hero_range2 = find_div_range(without_placeholder, hero_start2)
        if hero_range2 is None:
            return '', '', ''

        hero_block = without_placeholder[hero_range2[0]:hero_range2[1]]
        hero_block_clean = re.sub(r'<!--\s*profil\s+fotoğrafı.*?-->\s*', '', hero_block, flags=re.IGNORECASE | re.DOTALL)
        open_end = hero_block_clean.find(">")
        if open_end == -1:
            return '', '', ''

        open_end += 1
        inserted = hero_block_clean[:open_end] + "\n" + placeholder_html + "\n" + hero_block_clean[open_end:]
        new_content = without_placeholder[:hero_range2[0]] + inserted + without_placeholder[hero_range2[1]:]
        return 'applied', new_content, "html:move_profile_to_hero"

    def _is_html_candidate_normalized_noop(self: Any, current_content: str, search_text: str, candidate: str) -> bool:
        current_text = str(current_content or '')
        search_value = str(search_text or '')
        candidate_text = str(candidate or '').strip()
        if not current_text or not search_value.strip() or not candidate_text:
            return False

        try:
            is_htmlish = bool(re.search(r'<\s*/?\s*[a-zA-Z]', candidate_text))
        except Exception:
            return False
        if not is_htmlish:
            return False

        normalized_search = re.sub(r'\s+', ' ', search_value.strip())
        normalized_current = re.sub(r'\s+', ' ', current_text)
        return bool(normalized_search and normalized_search in normalized_current)

    def _try_html_candidate_dispatch_fallback(
        self: Any,
        current_content: str,
        search_text: str,
        replace_text: str,
        *,
        validation_rewrite_active: bool = False,
    ):
        current_text = str(current_content or '')
        candidate = str(replace_text or '').strip()
        if not current_text or not candidate:
            return '', '', ''

        if self._is_html_candidate_normalized_noop(current_text, search_text, candidate):
            return 'noop', '', ''

        is_htmlish = False
        try:
            is_htmlish = bool(re.search(r'<\s*/?\s*[a-zA-Z]', candidate))
        except Exception:
            is_htmlish = False
        if not is_htmlish:
            return '', '', ''

        applied, html_element_content, html_element_strategy = self._try_html_element_replace_fallback(
            current_text,
            candidate,
        )
        if applied:
            return 'applied', html_element_content, html_element_strategy

        applied, html_append_content, html_append_strategy = self._try_html_append_before_body_fallback(
            current_text,
            candidate,
            validation_rewrite_active=validation_rewrite_active,
        )
        if applied:
            return 'applied', html_append_content, html_append_strategy

        return '', '', ''

    def _try_placeholder_replacement_fallback(
        self: Any,
        current_content: str,
        search_text: str,
        replace_text: str,
        *,
        filename: str = "",
        validation_rewrite_active: bool = False,
    ):
        current_text = str(current_content or '')
        search_value = str(search_text or '')
        replace_value = str(replace_text or '')
        normalized_file = str(filename or '')
        if not current_text or not search_value.strip():
            return False, '', ''

        ph_match = re.search(r'/\*\s*(\w+_PLACEHOLDER)\s*\*/', search_value)
        if ph_match:
            ph_name = ph_match.group(1)
            ph_in_file = re.search(r'/\*\s*' + re.escape(ph_name) + r'\s*\*/', current_text)
            if ph_in_file:
                before_ph = current_text[:ph_in_file.start()]
                tag_open = re.search(r'<(style|script)\b[^>]*>\s*$', before_ph, re.IGNORECASE | re.DOTALL)
                if tag_open:
                    tag_name_ph = tag_open.group(1).lower()
                    after_ph = current_text[ph_in_file.end():]
                    tag_close = re.search(r'^\s*</\s*' + re.escape(tag_name_ph) + r'\s*>', after_ph, re.IGNORECASE)
                    if tag_close:
                        full_start = tag_open.start()
                        full_end = ph_in_file.end() + tag_close.end()
                        new_content = current_text[:full_start] + replace_value.strip() + current_text[full_end:]
                        return True, new_content, "placeholder_tag_replace"

                if validation_rewrite_active and normalized_file.lower().endswith((".html", ".htm")):
                    logging.info(
                        f"Validation rewrite target active; skipping inline placeholder fallback for {normalized_file}:{ph_name}"
                    )
                    return False, '', ''

                inner = replace_value
                inner_match = re.match(
                    r'\s*<(style|script)\b[^>]*>(.*)</\1\s*>\s*$',
                    replace_value,
                    re.DOTALL | re.IGNORECASE,
                )
                if inner_match:
                    inner = inner_match.group(2)
                new_content = current_text[:ph_in_file.start()] + inner + current_text[ph_in_file.end():]
                return True, new_content, "placeholder_inline_replace"

        html_ph_match = re.search(r'<!--\s*([\w]+_(?:CONTENT|PLACEHOLDER))\s*-->', search_value, re.IGNORECASE)
        if html_ph_match:
            html_ph_name = html_ph_match.group(1)
            html_ph_in_file = re.search(r'<!--\s*' + re.escape(html_ph_name) + r'\s*-->', current_text, re.IGNORECASE)
            if html_ph_in_file:
                if validation_rewrite_active:
                    logging.info(
                        f"Validation rewrite target active; skipping html comment placeholder fallback for {normalized_file}:{html_ph_name}"
                    )
                    return False, '', ''

                new_content = (
                    current_text[:html_ph_in_file.start()]
                    + replace_value.strip()
                    + current_text[html_ph_in_file.end():]
                )
                logging.info(f" HTML comment placeholder replaced: {html_ph_name}")
                return True, new_content, "html_comment_placeholder_replace"

        return False, '', ''

    def _try_php_dispatch_fallback(
        self: Any,
        filename: str,
        current_content: str,
        search_text: str,
        replace_text: str,
    ):
        if not str(filename or '').lower().endswith('.php'):
            return False, '', ''
        if not str(search_text or '').strip() or not str(replace_text or '').strip():
            return False, '', ''
        return self._try_php_inner_block_replace_fallback(current_content, search_text, replace_text)

    def _try_python_dispatch_fallback(
        self: Any,
        filename: str,
        current_content: str,
        replace_text: str,
    ):
        if not str(filename or '').lower().endswith('.py'):
            return False, '', ''
        if not str(replace_text or '').strip():
            return False, '', ''

        applied, py_content, py_strategy = self._try_python_def_replace_fallback(
            current_content,
            replace_text,
        )
        if applied:
            return True, py_content, py_strategy

        return self._try_python_insert_fallback(current_content, replace_text)

    def _try_html_dispatch_fallback(
        self: Any,
        filename: str,
        current_content: str,
        search_text: str,
        replace_text: str,
        *,
        validation_rewrite_active: bool = False,
    ):
        if not str(filename or '').lower().endswith((".html", ".htm", ".php", ".jsp", ".asp", ".aspx", ".vue", ".svelte")):
            return '', '', ''
        if not str(replace_text or '').strip():
            return '', '', ''

        move_profile_status, move_profile_content, move_profile_strategy = self._try_html_move_profile_to_hero_fallback(
            current_content,
            replace_text,
        )
        if move_profile_status == "noop":
            no_op_files = object.__getattribute__(self, '__dict__').setdefault('_no_op_skip_files_this_turn', set())
            if filename:
                no_op_files.add(filename)
            self.after(0, lambda f=filename: self._update_chat(f" {f} already looks up to date (profile-placeholder is already inside hero-image).\n", "system"))
            self._bump_turn_quality_metric('no_op_skips')
            return 'continue', '', ''
        if move_profile_status == "applied":
            return 'applied', move_profile_content, move_profile_strategy

        applied, html_js_content, html_js_strategy = self._try_html_js_named_block_replace_fallback(
            current_content,
            replace_text,
        )
        if applied:
            return 'applied', html_js_content, html_js_strategy

        html_candidate_status, html_candidate_content, html_candidate_strategy = self._try_html_candidate_dispatch_fallback(
            current_content,
            search_text,
            replace_text,
            validation_rewrite_active=validation_rewrite_active,
        )
        if html_candidate_status == 'noop':
            self._record_search_replace_no_op_skip(
                filename,
                f" {filename} already looks up to date (target HTML content exists).\n",
            )
            return 'continue', '', ''
        if html_candidate_status == 'applied':
            return 'applied', html_candidate_content, html_candidate_strategy

        return '', '', ''

    def _try_css_dispatch_fallback(
        self: Any,
        filename: str,
        current_content: str,
        replace_text: str,
    ):
        if not str(filename or '').lower().endswith('.css'):
            return False, '', ''
        block_text = str(replace_text or '')
        if not block_text.strip():
            return False, '', ''

        header = None
        try:
            brace_idx = block_text.find("{")
            if brace_idx != -1:
                header = block_text[:brace_idx].strip()
                if "\n" in header:
                    for line in reversed(header.splitlines()):
                        if line.strip():
                            header = line.strip()
                            break
        except Exception:
            header = None

        if not header:
            return False, '', ''

        applied, css_content, css_strategy = self._try_css_selector_block_replace_fallback(
            current_content,
            block_text,
        )
        if applied:
            return True, css_content, css_strategy

        return self._try_css_append_block_fallback(current_content, block_text)

    def _try_json_dispatch_fallback(
        self: Any,
        filename: str,
        current_content: str,
        replace_text: str,
    ):
        if not str(filename or '').lower().endswith('.json'):
            return False, '', ''
        if not str(replace_text or '').strip():
            return False, '', ''

        try:
            current_json = json.loads(current_content)
        except Exception:
            current_json = None

        if not isinstance(current_json, dict):
            return False, '', ''

        try:
            applied, json_content, json_strategy = self._try_json_overwrite_merge_fallback(
                current_content,
                replace_text,
            )
            if applied:
                return True, json_content, json_strategy
            return self._try_json_merge_scripts_fallback(current_content, replace_text)
        except Exception:
            return False, '', ''

    def _try_js_dispatch_fallback(
        self: Any,
        filename: str,
        current_content: str,
        replace_text: str,
    ):
        if not str(filename or '').lower().endswith((".js", ".ts", ".jsx", ".tsx")):
            return False, '', ''
        if not str(replace_text or '').strip():
            return False, '', ''

        applied, js_content, js_strategy = self._try_js_named_block_replace_fallback(
            current_content,
            replace_text,
        )
        if applied:
            return True, js_content, js_strategy

        return self._try_js_append_block_fallback(current_content, replace_text)

    def _try_direct_search_replace_outcome(
        self: Any,
        filename: str,
        current_content: str,
        search_text: str,
        replace_text: str,
    ):
        current_text = str(current_content or '')
        replace_value = str(replace_text or '')
        normalized_replace = replace_value.strip()
        collapsed_current = re.sub(r'\s+', ' ', current_text).strip()
        collapsed_replace = re.sub(r'\s+', ' ', normalized_replace).strip() if normalized_replace else ""

        # Guard: skip if the exact same (filename, search, replace) was applied very recently
        _recent_sr = getattr(self, '_recent_search_replace_ops', None) or []
        _op_key = (str(filename or ''), str(search_text or ''), str(replace_text or ''))
        if _op_key in _recent_sr:
            self._record_search_replace_no_op_skip(
                filename,
                f" {filename} already looks up to date (duplicate recent op).\n",
            )
            return 'continue', '', ''

        if collapsed_replace and collapsed_replace in collapsed_current:
            # If the exact search_text exists in the file, a real replacement is
            # needed. The substring match alone is not enough: e.g. "A=alpha" is
            # a substring of "A=alpha_v2", but the task wants "alpha_v2".
            if search_text and search_text in current_text:
                return 'applied', current_text.replace(search_text, replace_value, 1), 'exact_replace'
            self._record_search_replace_no_op_skip(
                filename,
                f" {filename} already looks up to date (target content exists).\n",
            )
            return 'continue', '', ''

        if search_text and search_text in current_text:
            return 'applied', current_text.replace(search_text, replace_value, 1), 'exact_replace'

        trimmed_search = str(search_text or '').strip()
        if trimmed_search and trimmed_search in current_text:
            self.after(0, lambda f=filename: self._update_chat(f" Exact match not found in {f}, trying trimmed match...\n", "system"))
            return 'applied', current_text.replace(trimmed_search, replace_value.strip(), 1), 'strip_replace'

        if normalized_replace and normalized_replace in current_text:
            self._record_search_replace_no_op_skip(
                filename,
                f" {filename} already looks up to date (target content exists).\n",
            )
            return 'continue', '', ''

        return '', '', ''

    def _finalize_search_replace_write_result(
        self: Any,
        filename: str,
        current_content: str,
        new_content: str | None,
        *,
        requested_filename: str = "",
        target_placeholder: str = "",
        sr_strategy: str | None = None,
    ) -> str:
        if new_content is None or new_content == current_content:
            return ""

        cleaned_content = self._cleanup_stale_code_placeholders(filename, new_content)
        request_spec_block_reason = self._get_request_spec_write_block_reason(filename, cleaned_content)
        if request_spec_block_reason:
            self._bump_turn_quality_metric('placeholder_skips')
            self._record_blocked_write_request(filename, request_spec_block_reason)
            return ""

        write_metadata: dict[str, Any] = {}
        success = self.file_manager.write_file(filename, cleaned_content, metadata_out=write_metadata)
        if not success:
            self._record_atomic_file_operation_failure(
                filename,
                status_message=f"❌ File write failed (SR): {filename}\n",
                write_metadata=write_metadata,
                actor='ai',
                action='search_replace_apply',
                operation_kind='search_replace_apply',
                executor='main_window_editor_mixin',
                extra_details={'requested_filename': requested_filename or filename},
            )
            return ""

        self._record_atomic_file_operation_success(
            filename,
            cleaned_content,
            status_message=f" File updated (SR): {filename}\n",
            alias_source=requested_filename,
            clear_search_replace_miss=True,
            clear_placeholder_name=target_placeholder or "",
            read_backed_search_replace_strategy=str(sr_strategy or ""),
            write_metadata=write_metadata,
            actor='ai',
            action='search_replace_apply',
            operation_kind='search_replace_apply',
            executor='main_window_editor_mixin',
            extra_details={'requested_filename': requested_filename or filename},
        )

        if filename.lower().endswith('.html'):
            self._apply_post_write_html_quality_checks(filename, cleaned_content)

        return str(filename or '')

    def _try_php_inner_block_replace_fallback(self: Any, current_content: str, search_text: str, replace_text: str):
        current_text = str(current_content or '')
        search_value = str(search_text or '')
        replace_value = str(replace_text or '')
        if not current_text or not search_value.strip() or not replace_value.strip():
            return False, '', ''

        search_php_block = re.match(r'^\s*<\?php\s*(.*?)\s*\?>\s*$', search_value, re.DOTALL)
        replace_php_block = re.match(r'^\s*<\?php\s*(.*?)\s*\?>\s*$', replace_value, re.DOTALL)
        if not search_php_block or not replace_php_block:
            return False, '', ''

        inner_search = str(search_php_block.group(1) or '').strip()
        inner_replace = str(replace_php_block.group(1) or '').strip()
        if not inner_search or inner_search not in current_text:
            return False, '', ''

        replacement = inner_replace
        if replacement and not replacement.endswith("\n"):
            replacement += "\n"
        return True, current_text.replace(inner_search, replacement, 1), "php:inner_block_replace"

    def _try_js_named_block_replace_fallback(self: Any, current_content: str, replace_text: str):
        current_text = str(current_content or '')
        block_text = str(replace_text or '')
        if not current_text or not block_text.strip():
            return False, '', ''

        fn_name = None
        try:
            function_match = re.search(r'^\s*function\s+([A-Za-z_$][\w$]*)\s*\(', block_text, re.MULTILINE)
            arrow_match = re.search(r'^\s*(?:export\s+)?(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*(?:async\s*)?\(?[^\n]*?\)?\s*=>\s*\{', block_text, re.MULTILINE)
            class_match = re.search(r'^\s*(?:export\s+)?class\s+([A-Za-z_$][\w$]*)\b', block_text, re.MULTILINE)
            fn_name = (
                (function_match.group(1) if function_match else None)
                or (arrow_match.group(1) if arrow_match else None)
                or (class_match.group(1) if class_match else None)
            )
        except Exception:
            fn_name = None

        if not fn_name:
            return False, '', ''

        patterns = [
            rf'(^|\n)\s*function\s+{re.escape(fn_name)}\s*\(',
            rf'(^|\n)\s*(?:export\s+)?(?:const|let|var)\s+{re.escape(fn_name)}\s*=',
            rf'(^|\n)\s*(?:export\s+)?class\s+{re.escape(fn_name)}\b',
        ]
        match = None
        for pattern in patterns:
            match = re.search(pattern, current_text)
            if match:
                break
        if not match:
            return False, '', ''

        start_pos = match.start() + len(match.group(1))
        brace_pos = current_text.find("{", match.start())
        end_pos = None
        if brace_pos != -1:
            depth = 0
            for idx in range(brace_pos, len(current_text)):
                char = current_text[idx]
                if char == "{":
                    depth += 1
                elif char == "}":
                    depth -= 1
                    if depth == 0:
                        end_pos = idx + 1
                        break
        if end_pos is None:
            return False, '', ''

        block = block_text.strip()
        if not block.endswith("\n"):
            block += "\n"
        return True, current_text[:start_pos] + block + current_text[end_pos:], "js:named_block_replace"

    def _try_js_append_block_fallback(self: Any, current_content: str, replace_text: str):
        current_text = str(current_content or '')
        block_text = str(replace_text or '').strip()
        if not current_text or not block_text:
            return False, '', ''

        new_current = current_text
        if not new_current.endswith("\n"):
            new_current += "\n"
        if not block_text.endswith("\n"):
            block_text += "\n"
        return True, new_current + "\n" + block_text, "js:append_block"

    def _try_css_selector_block_replace_fallback(self: Any, current_content: str, replace_text: str):
        current_text = str(current_content or '')
        block_text = str(replace_text or '')
        if not current_text or not block_text.strip():
            return False, '', ''

        header = None
        try:
            brace_idx = block_text.find("{")
            if brace_idx != -1:
                header = block_text[:brace_idx].strip()
                if "\n" in header:
                    for line in reversed(header.splitlines()):
                        if line.strip():
                            header = line.strip()
                            break
        except Exception:
            header = None

        if not header:
            return False, '', ''

        match = re.search(rf'(^|\n)\s*{re.escape(header)}\s*\{{', current_text, re.IGNORECASE)
        if not match:
            return False, '', ''

        start_pos = match.start() + len(match.group(1))
        open_pos = current_text.find("{", match.start())
        if open_pos == -1:
            return False, '', ''

        depth = 0
        end_pos = None
        for idx in range(open_pos, len(current_text)):
            char = current_text[idx]
            if char == "{":
                depth += 1
            elif char == "}":
                depth -= 1
                if depth == 0:
                    end_pos = idx + 1
                    break
        if end_pos is None:
            return False, '', ''

        block = block_text.strip()
        if not block.endswith("\n"):
            block += "\n"
        return True, current_text[:start_pos] + block + current_text[end_pos:], "css:selector_block_replace"

    def _try_css_append_block_fallback(self: Any, current_content: str, replace_text: str):
        current_text = str(current_content or '')
        block_text = str(replace_text or '').strip()
        if not current_text or not block_text:
            return False, '', ''

        new_current = current_text
        if not new_current.endswith("\n"):
            new_current += "\n"
        if not block_text.endswith("\n"):
            block_text += "\n"
        return True, new_current + "\n" + block_text, "css:append_block"

    def _try_json_overwrite_merge_fallback(self: Any, current_content: str, replace_text: str):
        current_text = str(current_content or '')
        candidate = str(replace_text or '').strip()
        if not current_text or not candidate:
            return False, '', ''
        if not (candidate.startswith("{") and candidate.endswith("}")):
            return False, '', ''

        current_json = json.loads(current_text)
        replace_json = json.loads(candidate)
        if not isinstance(current_json, dict) or not isinstance(replace_json, dict) or not replace_json:
            return False, '', ''

        merged_json = dict(current_json)
        merged_json.update(replace_json)
        return True, json.dumps(merged_json, ensure_ascii=False, indent=2) + "\n", "json:overwrite_merge"

    def _try_json_merge_scripts_fallback(self: Any, current_content: str, replace_text: str):
        current_text = str(current_content or '')
        replace_value = str(replace_text or '')
        if not current_text or not replace_value.strip():
            return False, '', ''

        current_json = json.loads(current_text)
        if not isinstance(current_json, dict):
            return False, '', ''

        script_pairs = re.findall(r'"([^"]+)"\s*:\s*"([^"]+)"', replace_value)
        gui_cmd = None
        for key, value in script_pairs:
            if key == "gui":
                gui_cmd = value
                break
        if not gui_cmd:
            return False, '', ''

        merged_json = dict(current_json)
        scripts = merged_json.get("scripts")
        if not isinstance(scripts, dict):
            scripts = {}
        else:
            scripts = dict(scripts)
        scripts["gui"] = gui_cmd
        merged_json["scripts"] = scripts
        return True, json.dumps(merged_json, ensure_ascii=False, indent=2) + "\n", "json:merge_scripts"

    def _try_python_def_replace_fallback(self: Any, current_content: str, replace_text: str):
        current_text = str(current_content or '')
        block_text = str(replace_text or '')
        if not current_text or not block_text.strip():
            return False, '', ''

        method_match = re.search(r'^\s*def\s+([a-zA-Z_]\w*)\s*\(', block_text, re.MULTILINE)
        method_name = method_match.group(1) if method_match else None
        if not method_name:
            return False, '', ''

        lines = current_text.splitlines(True)
        def_re = re.compile(rf'^(\s*)def\s+{re.escape(method_name)}\s*\(', re.MULTILINE)
        match = def_re.search(current_text)
        if not match:
            return False, '', ''

        indent = match.group(1)
        start = match.start()
        start_line = current_text.count("\n", 0, start)
        index = start_line + 1
        while index < len(lines):
            line = lines[index]
            if not line.strip():
                index += 1
                continue
            if line.startswith(indent) and re.match(rf'^{re.escape(indent)}(def|class)\s+', line):
                break
            if len(line) - len(line.lstrip()) < len(indent) and line.lstrip():
                break
            index += 1

        before = "".join(lines[:start_line])
        after = "".join(lines[index:])
        block = block_text
        if not block.endswith("\n"):
            block += "\n"
        return True, before + block + after, "py:def_replace"

    def _try_python_insert_fallback(self: Any, current_content: str, replace_text: str):
        current_text = str(current_content or '')
        block_text = str(replace_text or '')
        if not block_text.strip():
            return False, '', ''

        lines = current_text.splitlines(True)
        first_line = None
        for line in block_text.splitlines():
            if line.strip():
                first_line = line
                break
        indent_len = len(first_line) - len(first_line.lstrip()) if first_line is not None else 0

        class_positions = [match.start() for match in re.finditer(r'^\s*class\s+\w+', current_text, re.MULTILINE)]
        insert_pos = None
        if class_positions and indent_len > 0:
            theme_pos = current_text.lower().find("theme")
            chosen = class_positions[0]
            if theme_pos != -1:
                for class_pos in class_positions:
                    if class_pos < theme_pos:
                        chosen = class_pos
            class_start_line = current_text.count("\n", 0, chosen)
            index = class_start_line + 1
            while index < len(lines):
                line = lines[index]
                if re.match(r'^(class|def)\s+', line):
                    break
                index += 1
            insert_pos = index

        if insert_pos is None:
            insert_pos = len(lines)

        before = "".join(lines[:insert_pos])
        after = "".join(lines[insert_pos:])
        block = block_text
        if before and not before.endswith("\n"):
            before += "\n"
        if not block.endswith("\n"):
            block += "\n"
        if after and not block.endswith("\n\n"):
            block += "\n"
        return True, before + block + after, "py:insert"

    def _handle_missing_search_replace_target(
        self: Any,
        filename: str,
        replace_text: str,
        *,
        requested_filename: str | None = None,
        backup: Any | None = None,
    ) -> str:
        normalized_file = str(filename or '').strip()
        candidate = str(replace_text or '').strip()
        if candidate:
            request_spec_block_reason = self._get_request_spec_write_block_reason(normalized_file, candidate)
            if request_spec_block_reason:
                self._bump_turn_quality_metric('placeholder_skips')
                self._record_blocked_write_request(normalized_file, request_spec_block_reason)
                return normalized_file

            candidate = self._cleanup_stale_code_placeholders(normalized_file, candidate)
            write_metadata: dict[str, Any] = {}
            if self.file_manager.write_file(normalized_file, candidate, metadata_out=write_metadata):
                self._record_atomic_file_operation_success(
                    normalized_file,
                    candidate,
                    status_message=f" File created: {normalized_file}\n",
                    alias_source=requested_filename or normalized_file,
                    remember_written_file=True,
                    clear_search_replace_miss=True,
                    write_metadata=write_metadata,
                    actor='ai',
                    action='search_replace_apply',
                    operation_kind='search_replace_create',
                    executor='main_window_editor_mixin',
                    extra_details={'requested_filename': requested_filename or normalized_file},
                )
                if normalized_file.lower().endswith(('.html', '.htm')):
                    self._apply_post_write_html_quality_checks(normalized_file, candidate)
                if backup is not None:
                    backup.record_expected_content(normalized_file, candidate)
            else:
                self._record_atomic_file_operation_failure(
                    normalized_file,
                    status_message=f" File write failed: {normalized_file}\n",
                    write_metadata=write_metadata,
                    actor='ai',
                    action='search_replace_apply',
                    operation_kind='search_replace_create',
                    executor='main_window_editor_mixin',
                    extra_details={'requested_filename': requested_filename or normalized_file},
                )
            return normalized_file

        self._record_atomic_file_operation_failure(
            normalized_file,
            status_message=f" {normalized_file} update failed: could not read file.\n",
        )
        return normalized_file

    def _record_atomic_file_operation_failure(
        self: Any,
        filename: str,
        *,
        status_message: str,
        level: str = "error",
        write_metadata: dict[str, Any] | None = None,
        actor: str = '',
        action: str = '',
        operation_kind: str = '',
        executor: str = '',
        extra_details: dict[str, Any] | None = None,
    ) -> str:
        normalized_file = str(filename or '').strip()
        if action:
            log_write_file_result(
                file_path=normalized_file,
                write_metadata=write_metadata,
                success=False,
                actor=actor,
                action=action,
                operation_kind=operation_kind,
                executor=executor,
                extra_details=extra_details,
            )
        message_text = str(status_message or '')
        status_level = str(level or 'error')
        self.after(0, lambda: self._update_chat(message_text, status_level))
        return normalized_file

    def _record_atomic_file_operation_success(
        self: Any,
        filename: str,
        content: str,
        *,
        status_message: str,
        alias_source: str | None = None,
        remember_written_file: bool = False,
        clear_search_replace_miss: bool = False,
        clear_placeholder_name: str = "",
        read_backed_search_replace_strategy: str | None = None,
        write_metadata: dict[str, Any] | None = None,
        actor: str = '',
        action: str = '',
        operation_kind: str = '',
        executor: str = '',
        extra_details: dict[str, Any] | None = None,
    ) -> None:
        self._clear_validation_search_replace_failure(filename)
        if clear_search_replace_miss:
            self._clear_search_replace_miss(filename)
        if clear_placeholder_name:
            self._clear_placeholder_block_state(clear_placeholder_name)

        normalized_filename = str(filename or '').strip().lower()
        partial_recovery_files = set(getattr(self, '_truncation_recovered_files', set()) or set())
        if normalized_filename in partial_recovery_files:
            partial_recovery_files.discard(normalized_filename)
            self._truncation_recovered_files = partial_recovery_files

        self._remember_exact_path_alias(alias_source or filename, filename)
        if remember_written_file:
            self._task_written_files.add(filename)
            import hashlib
            self._task_written_file_hashes[filename] = hashlib.md5(str(content or '').encode('utf-8')).hexdigest()

        # Invalidate caches so the AI can read this file again with fresh content.
        try:
            ae = getattr(self, 'ai_engine', None)
            if ae is not None:
                _fn = str(filename or '').strip()
                ae.discard_failed_read(_fn)
                ae.remove_read_file(_fn)
                logging.info("[cache-invalidate] Removed %s from read_files_cache after write/SR", _fn)
        except Exception:
            pass

        if action:
            log_write_file_result(
                file_path=filename,
                write_metadata=write_metadata,
                success=True,
                actor=actor,
                action=action,
                operation_kind=operation_kind,
                executor=executor,
                extra_details=extra_details,
            )

        self._mark_file_change()
        self._gap4_actual_changes = getattr(self, '_gap4_actual_changes', 0) + 1
        self._bump_turn_quality_metric('actual_changes')
        # Satır sayısını hesapla ve tıklanabilir dosya linki formatında göster
        lines_added = (content or '').count('\n') + 1
        clickable_msg = f" File updated:__file_updated__|{filename}|{lines_added}__\n"
        self.after(0, lambda msg=clickable_msg: self._update_chat(msg, "system"))

        if read_backed_search_replace_strategy is not None:
            self._note_read_backed_search_replace_support(filename, str(read_backed_search_replace_strategy or ""))

        # Auto-complete todo tasks that reference this written file and have write/create semantics.
        try:
            ac = getattr(self, "_auto_complete_todo_tasks_from_written_files", None)
            if callable(ac):
                ac({str(filename or "").strip()})
        except Exception:
            pass

    def _refresh_editor_view(self: Any) -> None:
        try:
            lines = int(self.editor_text.index('end-1c').split('.')[0])
            self.line_numbers.set_width(lines)
            self.line_numbers.redraw()
        except Exception:
            pass
        try:
            self.editor_text.update_idletasks()
        except Exception:
            pass

    def _set_editor_dirty(self: Any, is_dirty: bool) -> None:
        self.editor_dirty = bool(is_dirty)
        if self.editor_dirty:
            if not self.editor_save_btn.winfo_ismapped():
                self.editor_redo_btn.pack(side="right", padx=5, pady=2)
                self.editor_undo_btn.pack(side="right", padx=5, pady=2)
                self.editor_save_btn.pack(side="right", padx=5, pady=2)
        else:
            if self.editor_save_btn.winfo_ismapped():
                self.editor_save_btn.pack_forget()
                self.editor_undo_btn.pack_forget()
                self.editor_redo_btn.pack_forget()

    def _editor_save(self: Any) -> None:
        self.save_file()

    def _editor_undo(self: Any) -> None:
        try:
            self.editor_text.edit_undo()
            self._set_editor_dirty(True)
        except Exception:
            pass

    def _editor_redo(self: Any) -> None:
        try:
            self.editor_text.edit_redo()
            self._set_editor_dirty(True)
        except Exception:
            pass

    def _set_editor_current_file_path(self: Any, file_path: str) -> None:
        try:
            setattr(self.editor_text, "current_file_path", file_path)
        except Exception:
            pass

    def _set_editor_header_active_file(self: Any, file_path: str | None) -> None:
        label = getattr(self, "editor_label", None)
        if label is not None and hasattr(label, "configure"):
            try:
                if file_path:
                    workspace_root = getattr(self, 'project_path', None) or (getattr(self, 'file_manager', None) and getattr(self.file_manager, 'root_path', None))
                    display = (os.path.relpath(file_path, workspace_root).replace(os.sep, '/') if workspace_root else os.path.basename(file_path))
                    label.configure(text=f"EDITOR  -  {display}")
                else:
                    label.configure(text="EDITOR")
            except Exception:
                pass

        close_btn = getattr(self, "editor_close_btn", None)
        if close_btn is not None and hasattr(close_btn, "pack"):
            try:
                if file_path:
                    if not close_btn.winfo_ismapped():
                        close_btn.pack(side="left", padx=(0, 6), pady=2)
                else:
                    if close_btn.winfo_ismapped():
                        close_btn.pack_forget()
            except Exception:
                pass

    def _close_current_editor_file(self: Any) -> None:
        previous_file = getattr(self, "current_file", None)
        if not isinstance(previous_file, str) or not previous_file:
            return

        try:
            panel_manager = getattr(self, "panel_manager", None)
            if panel_manager and hasattr(panel_manager, "remove_problems_for_file"):
                panel_manager.remove_problems_for_file(previous_file)
            elif panel_manager and hasattr(panel_manager, "clear_problems"):
                panel_manager.clear_problems()
        except Exception:
            pass

        self._clear_active_editor_file_state(previous_file=previous_file)

    def _clear_active_editor_file_state(
        self: Any,
        *,
        previous_file: Any = None,
        clear_text: bool = True,
        toolbar_label: str | None = "New File",
        refresh_view: bool = True,
        unregister_watcher: bool = True,
    ) -> None:
        if previous_file is None:
            previous_file = getattr(self, "current_file", None)

        if clear_text:
            self.editor_text.delete("1.0", tk.END)
        try:
            self.editor_text.edit_modified(False)
        except Exception:
            pass

        self.current_file = None
        try:
            if hasattr(self, "file_manager"):
                self.file_manager.current_file = None
        except Exception:
            pass

        self._set_editor_current_file_path("")
        self._set_editor_header_active_file(None)

        if unregister_watcher:
            try:
                watcher = getattr(self, "file_watcher", None)
                if watcher and previous_file and hasattr(watcher, "unregister_open_file"):
                    watcher.unregister_open_file(previous_file)
            except Exception:
                pass

        if toolbar_label is not None:
            self._update_toolbar_label(toolbar_label)
        self._set_editor_dirty(False)

        if refresh_view:
            self.after(0, self._refresh_editor_view)

    def _bind_active_editor_to_file(
        self: Any,
        file_path: str,
        *,
        previous_file: Any = None,
        highlight: bool = True,
        refresh_diagnostics: bool = True,
    ) -> None:
        if previous_file is None:
            previous_file = getattr(self, "current_file", None)

        self.current_file = file_path
        try:
            if hasattr(self, "file_manager"):
                self.file_manager.current_file = file_path
        except Exception:
            pass

        workspace_root = getattr(self, 'project_path', None) or (getattr(self, 'file_manager', None) and getattr(self.file_manager, 'root_path', None))
        display = (os.path.relpath(file_path, workspace_root).replace(os.sep, '/') if workspace_root else os.path.basename(file_path))
        self._update_toolbar_label(f"Editing: {display}")
        self._set_editor_current_file_path(file_path)
        self._set_editor_header_active_file(file_path)
        self._set_editor_dirty(False)

        try:
            watcher = getattr(self, "file_watcher", None)
            if watcher and previous_file and previous_file != file_path and hasattr(watcher, "unregister_open_file"):
                watcher.unregister_open_file(previous_file)
        except Exception:
            pass

        self.register_current_file()

        if refresh_diagnostics:
            try:
                self._refresh_diagnostics_after_file_open()
            except Exception:
                pass

        if highlight:
            try:
                self.highlighter.highlight(filename=file_path)
            except Exception:
                pass

    def _apply_loaded_editor_file_state(
        self: Any,
        file_path: str,
        content: str,
        *,
        previous_file: Any = None,
        cursor_pos: str | None = None,
        refresh_view: bool = False,
        highlight: bool = True,
        refresh_diagnostics: bool = True,
    ) -> None:
        if previous_file is None:
            previous_file = getattr(self, "current_file", None)

        self.editor_text.delete("1.0", tk.END)
        self.editor_text.insert("1.0", content)
        try:
            self.editor_text.edit_modified(False)
        except Exception:
            pass

        self._bind_active_editor_to_file(
            file_path,
            previous_file=previous_file,
            highlight=highlight,
            refresh_diagnostics=refresh_diagnostics,
        )

        if cursor_pos:
            try:
                self.editor_text.mark_set(tk.INSERT, cursor_pos)
            except Exception:
                pass

        if refresh_view:
            self._refresh_editor_view()

    def _get_active_file_path(self: Any, fallback: str = "untitled.txt") -> str:
        current_file = self.current_file
        if isinstance(current_file, str) and current_file:
            return current_file
        return fallback

    def _get_active_file_name(self: Any) -> str:
        current_file = self.current_file
        if isinstance(current_file, str) and current_file:
            return os.path.basename(current_file)
        return ""

    # ── Atomic-operation completion tail (moved from main_window.py) ──

    def _open_last_modified_file(self: Any, file_path: str) -> None:
        """Open the last modified file in editor after AI operations."""
        try:
            if not file_path:
                return
            normalized_path = os.path.normpath(file_path)
            if not os.path.exists(normalized_path):
                if self.file_manager and hasattr(self.file_manager, 'root_path'):
                    project_root = self.file_manager.root_path
                    if project_root:
                        full_path = os.path.join(project_root, normalized_path)
                        if os.path.exists(full_path):
                            normalized_path = full_path
                        else:
                            filename = os.path.basename(normalized_path)
                            for root, _dirs, files in os.walk(project_root):
                                if filename in files:
                                    normalized_path = os.path.join(root, filename)
                                    break
            if os.path.exists(normalized_path):
                logging.info(f"📂 Opening last modified file: {normalized_path}")
                current_file = getattr(self, "current_file", None)
                same_target = False
                if current_file:
                    try:
                        same_target = (
                            os.path.normcase(os.path.abspath(current_file))
                            == os.path.normcase(os.path.abspath(normalized_path))
                        )
                    except Exception:
                        same_target = current_file == normalized_path
                if same_target:
                    self._on_file_select(normalized_path)
                self.open_file_at(normalized_path, 0, 0, focus_editor=False)
                self.after(200, self._refresh_diagnostics_after_ai)
        except Exception as e:
            logging.error(f"Error opening last modified file: {e}")

    def _finish_atomic_operations(self: Any, last_modified_file: str | None) -> None:
        """UI completion tail after atomic file operations finish.

        Opens the last modified file and returns focus to chat entry.
        """
        if last_modified_file:
            self._dispatch_to_ui_thread(
                lambda f=last_modified_file: self._open_last_modified_file(f)
            )
            self._dispatch_to_ui_thread(lambda: self.chat_entry.focus_set())
