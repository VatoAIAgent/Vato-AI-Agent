from __future__ import annotations

import logging
import re
import threading
from typing import Any, Optional

from core.python_static_analysis import pyright_diagnostics, ruff_diagnostics
from core.settings_manager import settings_manager
from core.spellcheck import get_spelling_diagnostics
from ui.orchestration_runtime_state import set_validation_rewrite_target


class MainWindowQualityMixin:
    """Diagnostics and quality-refresh helpers for MainWindow."""

    def _schedule_diagnostics_refresh(self: Any, *, source: str, respect_on_save: bool = False) -> None:
        try:
            if respect_on_save and not bool(settings_manager.get_setting('python_analysis_on_save', True)):
                return

            if hasattr(self, '_diagnostic_timer') and self._diagnostic_timer:
                try:
                    self.after_cancel(self._diagnostic_timer)
                except Exception:
                    pass

            if hasattr(self, '_python_analysis_timer') and self._python_analysis_timer:
                try:
                    self.after_cancel(self._python_analysis_timer)
                except Exception:
                    pass

            self._diagnostic_timer = self.after(100, self._schedule_buffer_diagnostics)
            self._python_analysis_timer = self.after(300, self._schedule_python_tools_analysis)

            logging.info(f"🔄 Diagnostics refresh scheduled after {source}")
            if self.panel_manager:
                self.panel_manager.update_tab_counts()
        except Exception as error:
            logging.error(f"Error refreshing diagnostics after {source}: {error}")

    def _refresh_diagnostics_after_ai(self: Any) -> None:
        """Refresh diagnostics after AI responses to surface fixed or remaining issues."""
        self._schedule_diagnostics_refresh(source="AI response")

    def _refresh_diagnostics_after_file_open(self: Any) -> None:
        """Refresh diagnostics after the active editor file changes."""
        self._schedule_diagnostics_refresh(source="file open")

    def _refresh_diagnostics_after_save(self: Any) -> None:
        """Refresh diagnostics after explicit saves when save-triggered analysis is enabled."""
        self._schedule_diagnostics_refresh(source="save", respect_on_save=True)

    def _refresh_diagnostics_after_settings_change(self: Any) -> None:
        """Refresh diagnostics immediately after analysis-related settings change."""
        self._schedule_diagnostics_refresh(source="settings change")

    def _publish_combined_diagnostics(self: Any) -> None:
        try:
            if self.panel_manager:
                combined = self._dedupe_problem_entries(
                    list(getattr(self, '_last_base_diagnostics', []) or [])
                    + list(getattr(self, '_last_tool_diagnostics', []) or [])
                )
                self.panel_manager.set_diagnostics(combined)
        except Exception:
            pass

    def _schedule_buffer_diagnostics(self: Any) -> None:
        lsp_on = True
        spell_on = True
        try:
            lsp_on = bool(settings_manager.get_setting('lsp_enabled', True))
        except Exception:
            lsp_on = True
        try:
            spell_on = bool(settings_manager.get_setting('spellcheck_enabled', True))
        except Exception:
            spell_on = True

        file_path = getattr(self, 'current_file', None)
        if not file_path:
            try:
                if self.panel_manager:
                    self.panel_manager.set_diagnostics([])
            except Exception:
                pass
            return

        try:
            is_python = str(file_path).lower().endswith('.py')
        except Exception:
            is_python = False

        if not lsp_on and not spell_on and not is_python:
            return

        try:
            code = self.editor_text.get('1.0', 'end-1c')
        except Exception:
            code = ''

        self._diagnostic_seq += 1
        seq = self._diagnostic_seq
        if seq != getattr(self, '_diagnostic_seq', 0):
            return

        try:
            max_len = 200_000
            if len(code) > max_len:
                code = code[:max_len]
        except Exception:
            pass

        diagnostics = []
        if lsp_on or is_python:
            try:
                diagnostics = self.lsp_manager.get_diagnostics_sync(file_path, code) if self.lsp_manager else []
            except Exception:
                diagnostics = []

        entries = []
        for diagnostic in diagnostics or []:
            try:
                severity = 'ERROR' if int(getattr(diagnostic, 'severity', 1) or 1) == 1 else 'WARNING'
            except Exception:
                severity = 'ERROR'
            try:
                diag_range = getattr(diagnostic, 'range', {}) or {}
                start = diag_range.get('start') or {}
                line = int(start.get('line', 0)) + 1
            except Exception:
                line = 0
            try:
                entries.append({
                    'severity': severity,
                    'message': getattr(diagnostic, 'message', '') or '',
                    'file': file_path,
                    'line': line,
                    'source': 'diagnostics',
                })
            except Exception:
                pass

        if spell_on:
            try:
                mode = settings_manager.get_setting('spellcheck_mode', 'comments_strings')
                threshold = settings_manager.get_setting('spellcheck_threshold', 3.0)
                entries.extend(get_spelling_diagnostics(file_path, code, threshold=threshold, mode=mode))
            except Exception:
                pass

        self._last_base_diagnostics = list(entries)
        self._publish_combined_diagnostics()

    def _is_syntaxish_diagnostic_message(self: Any, message: str) -> bool:
        text = (message or '').strip().lower()
        return any(
            marker in text for marker in (
                'unmatched',
                'invalid syntax',
                'unexpected indentation',
                'unindent',
                'expected an expression',
                'expected expression',
                'expected a statement',
                'statements must be separated',
                'simple statements must be separated',
                'was never closed',
                'unterminated',
                'eol while scanning',
                'indentationerror',
                'syntaxerror',
            )
        )

    def _dedupe_problem_entries(self: Any, items: list[Any]) -> list[Any]:
        if not items:
            return []

        priority = {'ruff': 3, 'pyright': 2, 'diagnostics': 2, 'spelling': 1}
        out = []
        seen_exact = set()
        undefined_map = {}
        syntax_map = {}

        logging.debug(f'=== _dedupe_problem_entries called with {len(items)} items ===')
        for index, item in enumerate(items[:5]):
            if isinstance(item, dict):
                source = item.get('source', '')
                file_path = item.get('file', '')
                line = item.get('line', 0)
                message = item.get('message', '')[:50]
                logging.debug(f'  Input [{index}] {source}:{file_path}:{line} - {message}')

        def get_undefined_name(message: str) -> Optional[str]:
            stripped = (message or '').strip()
            match = re.search(r'Undefined name `([^`]+)`', stripped)
            if match:
                return match.group(1)
            match = re.search(r'"([^"]+)" is not defined', stripped)
            if match:
                return match.group(1)
            return None

        def severity_rank(severity: str) -> int:
            normalized = (severity or '').strip().upper()
            if normalized == 'ERROR':
                return 3
            if normalized == 'WARNING':
                return 2
            if normalized == 'INFO':
                return 1
            return 0

        syntax_best = {}
        for entry in items:
            if not isinstance(entry, dict):
                continue
            source = (entry.get('source') or '').strip().lower()
            file_path = (entry.get('file') or '').strip()
            try:
                line = int(entry.get('line') or 0)
            except Exception:
                line = 0
            if not file_path or line <= 0:
                continue
            message = (entry.get('message') or '').strip()
            severity = (entry.get('severity') or '').strip().upper()
            if not self._is_syntaxish_diagnostic_message(message):
                continue
            source_priority = {'diagnostics': 3, 'ruff': 2, 'pyright': 1}.get(source, 0)
            score = (source_priority, severity_rank(severity), len(message))
            key = (file_path, line)
            previous = syntax_best.get(key)
            if previous is None or score > previous[0]:
                syntax_best[key] = (score, entry)

        for entry in items:
            if not isinstance(entry, dict):
                continue
            source = (entry.get('source') or '').strip().lower()
            file_path = (entry.get('file') or '').strip()
            try:
                line = int(entry.get('line') or 0)
            except Exception:
                line = 0
            message = (entry.get('message') or '').strip()
            severity = (entry.get('severity') or '').strip().upper()

            exact_key = (source, file_path, line, severity, message)
            if exact_key in seen_exact:
                continue

            if (
                file_path
                and line
                and (file_path, line) in syntax_best
                and source in {'diagnostics', 'ruff', 'pyright'}
                and self._is_syntaxish_diagnostic_message(message)
            ):
                best_entry = syntax_best[(file_path, line)][1]
                if entry is not best_entry:
                    continue

            if file_path and line and self._is_syntaxish_diagnostic_message(message):
                key = (file_path, line)
                previous = syntax_map.get(key)
                current_priority = {'diagnostics': 3, 'ruff': 2, 'pyright': 1}.get(source, priority.get(source, 0))
                if previous is not None:
                    previous_index, previous_priority = previous
                    if current_priority > previous_priority:
                        out[previous_index] = entry
                        syntax_map[key] = (previous_index, current_priority)
                else:
                    syntax_map[key] = (len(out), current_priority)
                    out.append(entry)
                seen_exact.add(exact_key)
                continue

            name = get_undefined_name(message)
            if name and file_path and line:
                key = (file_path, line, name.casefold())
                previous = undefined_map.get(key)
                current_priority = priority.get(source, 0)
                if previous is not None:
                    previous_index, previous_priority = previous
                    if current_priority > previous_priority:
                        out[previous_index] = entry
                        undefined_map[key] = (previous_index, current_priority)
                else:
                    undefined_map[key] = (len(out), current_priority)
                    out.append(entry)
                seen_exact.add(exact_key)
                continue

            out.append(entry)
            seen_exact.add(exact_key)

        logging.debug(f'=== _dedupe_problem_entries returning {len(out)} items ===')
        for index, item in enumerate(out):
            if isinstance(item, dict):
                source = item.get('source', '')
                file_path = item.get('file', '')
                line = item.get('line', 0)
                message = item.get('message', '')[:50]
                logging.debug(f'  Output [{index}] {source}:{file_path}:{line} - {message}')
        logging.debug('=' * 60)

        return out

    def _has_blocking_base_syntax_diagnostics(self: Any, file_path: str) -> bool:
        try:
            base = list(getattr(self, '_last_base_diagnostics', []) or [])
        except Exception:
            base = []
        try:
            return any(
                (entry.get('file') or '') == file_path
                and (entry.get('source') or '') == 'diagnostics'
                and self._is_syntaxish_diagnostic_message(str(entry.get('message') or ''))
                for entry in base
                if isinstance(entry, dict)
            )
        except Exception:
            return False

    def _schedule_python_tools_analysis(self: Any) -> None:
        file_path = getattr(self, 'current_file', None)
        if not file_path:
            return
        try:
            if not str(file_path).lower().endswith('.py'):
                return
        except Exception:
            return

        try:
            if not bool(settings_manager.get_setting('ruff_enabled', True)) and not bool(settings_manager.get_setting('pyright_enabled', True)):
                self._last_tool_diagnostics = []
                self._publish_combined_diagnostics()
                return
        except Exception:
            pass

        if self._has_blocking_base_syntax_diagnostics(file_path):
            self._last_tool_diagnostics = []
            self._publish_combined_diagnostics()
            return

        try:
            code = self.editor_text.get('1.0', 'end-1c')
        except Exception:
            code = ''

        self._python_analysis_seq += 1
        seq = self._python_analysis_seq

        try:
            max_len = 200_000
            if len(code) > max_len:
                code = code[:max_len]
        except Exception:
            pass

        def run() -> None:
            if seq != getattr(self, '_python_analysis_seq', 0):
                return

            out = []
            try:
                if bool(settings_manager.get_setting('ruff_enabled', True)):
                    out.extend(ruff_diagnostics(file_path, code))
            except Exception:
                pass
            try:
                if bool(settings_manager.get_setting('pyright_enabled', True)):
                    out.extend(pyright_diagnostics(file_path, code))
            except Exception:
                pass

            if seq != getattr(self, '_python_analysis_seq', 0):
                return

            def apply() -> None:
                try:
                    self._last_tool_diagnostics = list(out)
                    self._publish_combined_diagnostics()
                except Exception:
                    pass

            try:
                self.after(0, apply)
            except Exception:
                pass

        threading.Thread(target=run, daemon=True).start()

    def _apply_post_write_html_quality_checks(
        self: Any,
        filename: str,
        content: str,
        *,
        track_validation_rewrite_target: bool = False,
    ) -> str:
        if not str(filename or '').lower().endswith('.html'):
            return content

        try:
            html_validation_issues = self._validate_html_file_consistency(filename)
        except Exception as error:
            logging.error(f"Error validating HTML file consistency: {error}")
            html_validation_issues = []

        if html_validation_issues:
            self._set_html_validation_issues(filename, html_validation_issues)
            if track_validation_rewrite_target:
                set_validation_rewrite_target(self, str(filename or '').strip().lower())
            for issue in html_validation_issues:
                self.after(0, lambda i=issue: self._update_chat(f" {i}\n", 'warning'))
        else:
            self._set_html_validation_issues(filename, [])

        return content

    def _refresh_html_validation_issue_cache(self: Any) -> None:
        issues_by_file = getattr(self, '_html_validation_issues_by_file', None)
        if not isinstance(issues_by_file, dict):
            self._html_validation_issues = [
                issue for issue in getattr(self, '_html_validation_issues', []) if issue
            ]
            return

        refreshed = {}
        for file_path, issues in issues_by_file.items():
            refreshed[str(file_path)] = self._prune_stale_html_validation_issues_for_file(file_path, issues)

        self._html_validation_issues_by_file = refreshed
        self._html_validation_issues = self._collect_cached_html_validation_issues()

    def _set_html_validation_issues(self: Any, filename: str, issues) -> None:
        if not hasattr(self, '_html_validation_issues_by_file') or not isinstance(getattr(self, '_html_validation_issues_by_file', None), dict):
            self._html_validation_issues_by_file = {}
        normalized = list(dict.fromkeys(issue for issue in (issues or []) if issue))
        self._html_validation_issues_by_file[str(filename)] = normalized
        self._html_validation_issues = self._get_pending_validation_issues()