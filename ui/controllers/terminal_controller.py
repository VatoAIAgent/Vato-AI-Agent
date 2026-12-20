"""
Terminal Controller - Terminal ve komut yönetimi
Dosya çalıştırma, build görevleri, komutlar
"""

import os
from .base_controller import BaseController


class TerminalController(BaseController):
    """
    Terminal işlemleri ve komut yürütme
    - Dosya çalıştırma
    - Build görevleri
    - Terminal komutları
    """
    
    def run_file_with_selected_interpreter(self):
        """
        Seçilen Python interpreter'ı kullanarak dosyayı çalıştır
        """
        if not self.get_editor():
            self.show_message("Editor bulunamadı", "error")
            return
        
        # Aktif dosyayı kaydet
        if hasattr(self.main_window, 'save_file'):
            self.main_window.save_file()
        
        # Dosya yolu al
        current_file = self._get_current_file_path()
        if not current_file or not os.path.exists(current_file):
            self.show_message("Geçerli dosya yok", "error")
            return
        
        try:
            self._sync_terminal_workspace_root()
            # Python interpreter'ı bul
            if hasattr(self.main_window, '_get_active_python_interpreter_path'):
                python_path = self.main_window._get_active_python_interpreter_path()
            else:
                python_path = getattr(
                    self.main_window,
                    'selected_interpreter',
                    'python'
                )
            
            # Terminalde çalıştır
            terminal_panel = self._get_terminal_panel()
            command = f'"{python_path}" "{current_file}"'
            if terminal_panel:
                terminal_panel.execute_command(command)
                self.show_active_terminal()
            else:
                terminal = self._get_terminal_backend()
                if not terminal:
                    raise RuntimeError("Terminal backend unavailable")
                terminal.execute_command(command, wait_for_output=False)
            
            self.show_message(f"Dosya çalıştırılıyor: {current_file}")
        except Exception as e:
            self.show_message(f"Çalıştırma hatası: {e}", "error")
    
    def run_task(self, task_name):
        """Görev çalıştır"""
        if hasattr(self.main_window, 'task_runner'):
            try:
                self.main_window.task_runner.run(task_name)
                self.show_message(f"Görev çalıştırıldı: {task_name}")
            except Exception as e:
                self.show_message(f"Görev hatası: {e}", "error")
    
    def run_build_task(self):
        """Build görevini çalıştır"""
        self.run_task("build")
    
    def stop_running_task(self):
        """Çalışan görevi durdur"""
        terminal_panel = self._get_terminal_panel()
        if terminal_panel:
            terminal_panel.stop_terminal()
            self.show_active_terminal()
        else:
            terminal = self._get_terminal_backend()
            if terminal and hasattr(terminal, 'stop_terminal'):
                terminal.stop_terminal()
        self.show_message("Görev durduruldu")
    
    def clear_terminal(self):
        """Terminal çıktısını temizle"""
        self.clear_output(announce=True)
    
    def execute_terminal_command(self, command):
        """
        Terminal komutunu çalıştır
        
        Args:
            command: Çalıştırılacak komut
        """
        try:
            self._sync_terminal_workspace_root()
            terminal_panel = self._get_terminal_panel()
            if terminal_panel:
                terminal_panel.execute_command(command)
                self.show_active_terminal()
                return

            terminal = self._get_terminal_backend()
            if not terminal:
                raise RuntimeError("Terminal backend unavailable")
            terminal.execute_command(command, wait_for_output=False)
        except Exception as e:
            self.show_message(f"Komut hatası: {e}", "error")

    def clear_output(self, announce: bool = False) -> bool:
        terminal_panel = self._get_terminal_panel()
        if not terminal_panel or not hasattr(terminal_panel, 'clear_output'):
            return False
        terminal_panel.clear_output()
        if announce:
            self.show_message("Terminal temizlendi")
        return True

    def append_output(self, text: str, text_type: str = "output") -> bool:
        terminal_panel = self._get_terminal_panel()
        if not terminal_panel or not hasattr(terminal_panel, 'append_output'):
            return False
        terminal_panel.append_output(text, text_type)
        return True

    def append_problem_output(self, text: str, severity: str = "ERROR") -> bool:
        tag = "error" if str(severity or "").upper() == "ERROR" else "warning"
        return self.append_output(f"[{severity}] {text}\n", tag)

    def get_command_draft(self) -> str:
        terminal_panel = self._get_terminal_panel()
        if not terminal_panel or not hasattr(terminal_panel, 'get_command_text'):
            return ""
        return str(terminal_panel.get_command_text() or "")

    def set_command_draft(self, text: str) -> bool:
        terminal_panel = self._get_terminal_panel()
        if not terminal_panel or not hasattr(terminal_panel, 'set_command_text'):
            return False
        return bool(terminal_panel.set_command_text(text))

    def clear_command_draft(self) -> bool:
        terminal_panel = self._get_terminal_panel()
        if not terminal_panel or not hasattr(terminal_panel, 'clear_command_text'):
            return False
        return bool(terminal_panel.clear_command_text())

    def configure_selection_colors(self) -> bool:
        terminal_panel = self._get_terminal_panel()
        if not terminal_panel or not hasattr(terminal_panel, 'configure_selection_colors'):
            return False
        terminal_panel.configure_selection_colors()
        return True

    def sync_terminal_status(self) -> bool:
        terminal_panel = self._get_terminal_panel()
        if not terminal_panel or not hasattr(terminal_panel, 'set_running_state'):
            return False
        terminal_panel.set_running_state(bool(self._get_terminal_backend() and getattr(self._get_terminal_backend(), 'is_running', False)))
        return True

    def has_active_command(self) -> bool:
        terminal = self._get_terminal_backend()
        if not terminal:
            return False
        return bool(str(getattr(terminal, 'current_command', '') or '').strip())

    def get_active_command(self) -> str:
        terminal = self._get_terminal_backend()
        if not terminal:
            return ""
        return str(getattr(terminal, 'current_command', '') or '').strip()

    def consume_completed_command_metadata(self, command: str) -> dict:
        terminal = self._get_terminal_backend()
        if not terminal or not hasattr(terminal, 'consume_completed_command_metadata'):
            return {}
        try:
            return terminal.consume_completed_command_metadata(command) or {}
        except Exception:
            return {}

    def peek_completed_command_metadata(self, command: str) -> dict:
        """Return completed command metadata without removing it from the queue.

        Useful for components that need to observe the terminal outcome (e.g.
        exit_code) without interfering with finalization consumers.
        """
        terminal = self._get_terminal_backend()
        if not terminal or not hasattr(terminal, 'peek_completed_command_metadata'):
            return {}
        try:
            return terminal.peek_completed_command_metadata(command) or {}
        except Exception:
            return {}

    def stop_terminal_backend(self) -> bool:
        terminal = self._get_terminal_backend()
        if not terminal or not hasattr(terminal, 'stop_terminal'):
            return False
        try:
            terminal.stop_terminal()
            return True
        except Exception:
            return False

    def configure_terminal_callbacks(self, output_callback=None, error_callback=None) -> bool:
        """Bind terminal callbacks through the controller boundary."""
        terminal = self._get_terminal_backend()
        if not terminal or not hasattr(terminal, 'set_callbacks'):
            return False
        terminal.set_callbacks(output_callback=output_callback, error_callback=error_callback)
        return True

    def set_terminal_directory(self, path: str) -> bool:
        """Update working directory for live and singleton terminal backends."""
        normalized_path = os.path.abspath(str(path or '').strip()) if path else ''
        if not normalized_path:
            return False

        terminal = self._get_terminal_backend()
        updated = self._change_directory(terminal, normalized_path)

        try:
            from core.parallel_tool_executor import get_terminal
            singleton_terminal = get_terminal()
        except Exception:
            singleton_terminal = None

        if singleton_terminal and singleton_terminal is not terminal:
            updated = self._change_directory(singleton_terminal, normalized_path) or updated

        return updated

    def sync_workspace_root(self) -> bool:
        """Sync terminal working directory to the current workspace root."""
        file_manager = getattr(self.main_window, 'file_manager', None)
        root_path = getattr(file_manager, 'root_path', None)
        if not root_path:
            return False

        synced = self.set_terminal_directory(root_path)
        terminal_panel = self._get_terminal_panel()
        if terminal_panel and hasattr(terminal_panel, 'sync_workspace_root'):
            try:
                terminal_panel.sync_workspace_root()
                return True
            except Exception:
                pass
        return synced

    def ensure_terminal_running(self, focus: bool = False) -> bool:
        """Start the terminal if needed without exposing backend details to MainWindow."""
        terminal = self._get_terminal_backend()
        if terminal and bool(getattr(terminal, 'is_running', False)):
            self.sync_terminal_status()
            if focus:
                self.show_active_terminal()
            return True

        success = False
        terminal_panel = self._get_terminal_panel()
        if terminal_panel and hasattr(terminal_panel, 'start_terminal'):
            result = terminal_panel.start_terminal()
            if result is None:
                success = bool(getattr(terminal, 'is_running', False)) if terminal else False
            else:
                success = bool(result)
        else:
            if terminal and hasattr(terminal, 'start_terminal'):
                success = bool(terminal.start_terminal())

        if success:
            self.sync_terminal_status()

        if success and focus:
            self.show_active_terminal()
        return success

    def apply_python_interpreter(self, python_path: str) -> dict:
        """Update terminal Python path and restart the session."""
        terminal = self._get_terminal_backend()
        result = {
            'updated': False,
            'old_python': None,
            'restarted': False,
            'restart_error': None,
        }
        if not terminal:
            return result

        result['old_python'] = getattr(terminal, 'python_path', None)
        terminal.python_path = python_path
        result['updated'] = True

        try:
            if hasattr(terminal, 'restart_terminal'):
                restarted = terminal.restart_terminal()
                result['restarted'] = True if restarted is None else bool(restarted)
            else:
                result['restarted'] = self.ensure_terminal_running()
        except Exception as exc:
            result['restart_error'] = str(exc)

        return result

    def reset_terminal_session(self, clear_draft: bool = False) -> dict:
        """Clear terminal runtime state that MainWindow previously managed directly."""
        state = {
            'history_cleared': False,
            'output_cleared': False,
            'draft_cleared': False,
        }

        terminal = self._get_terminal_backend()
        if terminal and hasattr(terminal, 'history'):
            try:
                terminal.history = []
                state['history_cleared'] = True
            except Exception:
                pass

        terminal_panel = self._get_terminal_panel()
        if terminal_panel and hasattr(terminal_panel, 'clear_output'):
            try:
                terminal_panel.clear_output()
                state['output_cleared'] = True
            except Exception:
                pass

        if terminal_panel and hasattr(terminal_panel, "hide_approval_dialog"):
            try:
                terminal_panel.hide_approval_dialog()
            except Exception:
                pass

        if clear_draft and self.clear_command_draft():
            try:
                state['draft_cleared'] = True
            except Exception:
                pass

        return state

    def is_dangerous_command(self, command: str) -> bool:
        """Check a command through the terminal backend contract."""
        terminal = self._get_terminal_backend()
        if not terminal or not hasattr(terminal, 'is_dangerous_command'):
            return False
        return bool(terminal.is_dangerous_command(command))

    def show_command_approval(self, command: str) -> bool:
        """Show command approval UI through the active terminal panel."""
        terminal_panel = self._get_terminal_panel()
        if not terminal_panel or not hasattr(terminal_panel, 'show_approval_dialog'):
            return False
        terminal_panel.show_approval_dialog(command)
        return True

    def _sync_terminal_workspace_root(self):
        self.sync_workspace_root()

    @staticmethod
    def _change_directory(target_terminal, path: str) -> bool:
        if not target_terminal:
            return False
        try:
            if hasattr(target_terminal, 'change_directory'):
                target_terminal.change_directory(path)
                return True
            if hasattr(target_terminal, 'set_working_directory'):
                target_terminal.set_working_directory(path)
                return True
        except Exception:
            return False
        return False

    def _get_terminal_panel(self):
        panel = getattr(self.main_window, 'terminal_panel', None)
        return panel if panel else None

    def _get_terminal_backend(self):
        ai_engine = getattr(self.main_window, 'ai_engine', None)
        return getattr(ai_engine, 'terminal', None) if ai_engine else None

    def _get_current_file_path(self):
        current_file = getattr(self.main_window, 'current_file', None)
        if current_file:
            return current_file

        editor = self.get_editor()
        editor_file = getattr(editor, 'current_file_path', None) if editor else None
        if editor_file:
            return editor_file

        return getattr(self.main_window, 'current_file_path', None)

    def _is_terminal_visible(self) -> bool:
        left_panel = getattr(self.main_window, 'left_panel', None)
        terminal_frame = getattr(self.main_window, 'terminal_frame', None)
        if not left_panel or not terminal_frame:
            return False
        try:
            return str(terminal_frame) in {str(pane) for pane in left_panel.panes()}
        except Exception:
            return False

    def _set_terminal_visible(self, visible: bool) -> bool:
        left_panel = getattr(self.main_window, 'left_panel', None)
        terminal_frame = getattr(self.main_window, 'terminal_frame', None)
        if not left_panel or not terminal_frame:
            return False

        try:
            pane_ids = {str(pane) for pane in left_panel.panes()}
        except Exception:
            pane_ids = set()

        frame_id = str(terminal_frame)
        try:
            if visible:
                if frame_id not in pane_ids:
                    left_panel.add(terminal_frame, minsize=140)
                    return True
                return False

            if frame_id in pane_ids:
                left_panel.forget(terminal_frame)
                return True
        except Exception:
            return False

        return False
    
    # Phase 6 Migrations from MainWindow
    
    def start_terminal_on_init(self):
        """Initialize and start terminal on startup"""
        try:
            self.ensure_terminal_running()
        except Exception as e:
            if hasattr(self.main_window, '_update_chat'):
                self.main_window._update_chat(f"[ERROR] Failed to start terminal: {e}\n", "error")
    
    def toggle_terminal(self):
        """Toggle terminal panel visibility"""
        try:
            if self._is_terminal_visible():
                self._set_terminal_visible(False)
                self.show_message("Terminal: Hidden")
                return

            self._set_terminal_visible(True)
            self.show_active_terminal()
            self.show_message("Terminal: Visible")
        except Exception as e:
            if hasattr(self.main_window, '_update_chat'):
                self.main_window._update_chat(f"[ERROR] Failed to toggle terminal: {e}\n", "error")
    
    def new_terminal(self):
        """Create a new terminal session"""
        try:
            terminal_panel = self._get_terminal_panel()
            if terminal_panel:
                terminal_panel.create_new_terminal()
                self.show_active_terminal()
        except Exception as e:
            if hasattr(self.main_window, '_update_chat'):
                self.main_window._update_chat(f"[ERROR] Failed to create new terminal: {e}\n", "error")
    
    def split_terminal(self):
        """Create a split terminal view"""
        try:
            terminal_panel = self._get_terminal_panel()
            if terminal_panel:
                terminal_panel.split_terminal()
                self.show_active_terminal()
        except Exception as e:
            if hasattr(self.main_window, '_update_chat'):
                self.main_window._update_chat(f"[ERROR] Failed to split terminal: {e}\n", "error")
    
    def show_active_terminal(self):
        """Show and focus the active terminal"""
        try:
            terminal_panel = self._get_terminal_panel()
            if terminal_panel:
                self._set_terminal_visible(True)
                if hasattr(terminal_panel, 'focus_terminal'):
                    terminal_panel.focus_terminal()
                else:
                    terminal_panel.focus()
        except Exception as e:
            if hasattr(self.main_window, '_update_chat'):
                self.main_window._update_chat(f"[ERROR] Failed to show terminal: {e}\n", "error")
    
    def on_terminal_command_executed(self, command: str):
        """Handle terminal command execution"""
        try:
            self._track_written_files_from_command(command)

            mutates_workspace = False
            likely_mutates = getattr(self.main_window, "_command_likely_mutates_workspace", None)
            if callable(likely_mutates):
                try:
                    mutates_workspace = bool(likely_mutates(command))
                except Exception:
                    mutates_workspace = False

            if mutates_workspace:
                schedule_burst = getattr(self.main_window, "_schedule_sidebar_refresh_burst", None)
                if callable(schedule_burst):
                    self.main_window.after(0, schedule_burst)
                else:
                    schedule_debounced = getattr(self.main_window, "_schedule_sidebar_refresh_debounced", None)
                    if callable(schedule_debounced):
                        self.main_window.after(0, schedule_debounced)
            
            # Trigger diagnostics refresh if needed
            if hasattr(self.main_window, '_refresh_diagnostics_after_ai'):
                self.main_window._refresh_diagnostics_after_ai()
        except Exception as e:
            if hasattr(self.main_window, '_update_chat'):
                self.main_window._update_chat(f"[ERROR] Failed to handle terminal command: {e}\n", "error")

    def _track_written_files_from_command(self, command: str):
        owner_tracker = getattr(self.main_window, '_track_setcontent_files_from_command', None)
        if callable(owner_tracker):
            owner_tracker(command)
            return
        self._track_setcontent_files(command)
        self._track_outfile_files(command)
        self._track_newitem_files(command)
    
    def _track_setcontent_files(self, command: str):
        """Track files created by Set-Content commands"""
        import re
        
        # Pattern to match Set-Content -Path "filepath" commands
        # Matches: Set-Content -Path "file.html" or Set-Content -Path 'file.html'
        # Also matches: Set-Content -Value "..." -Path "file.html"
        pattern_a = r'Set-Content\s+(?:-Path\s+)?["\']([^"\']+)["\']'
        pattern_b = r'Set-Content\s+.*?["\'](?:[^"\']+)["\']\s+-Path\s+["\']([^"\']+)["\']'
        matches_a = re.findall(pattern_a, command, re.IGNORECASE)
        matches_b = re.findall(pattern_b, command, re.IGNORECASE)
        
        all_matches = matches_a + matches_b
        
        for file_path in all_matches:
            # Normalize path
            normalized = file_path.strip().lower()
            if normalized and '.' in normalized:
                # Add to _task_written_files
                if normalized in self.main_window._task_written_files:
                    continue
                self.main_window._task_written_files.add(normalized)
                
                # Invalidate caches so the AI can read this file again.
                try:
                    ae = getattr(self.main_window, 'ai_engine', None)
                    if ae is not None:
                        ae.discard_failed_read(normalized)
                        ae.remove_read_file(normalized)
                except Exception:
                    pass
                
                # Log the tracked file
                if hasattr(self.main_window, '_update_chat'):
                    self.main_window._update_chat(f"📄 File tracked from Set-Content: {file_path}\n", "system")
    
    def on_terminal_command_approved(self, command: str):
        """Handle approved terminal command"""
        try:
            # 🔥 Track files before execution
            self._track_written_files_from_command(command)

            self.execute_terminal_command(command)
        except Exception as e:
            if hasattr(self.main_window, '_update_chat'):
                self.main_window._update_chat(f"[ERROR] Failed to execute approved command: {e}\n", "error")
    
    def _track_outfile_files(self, command: str):
        """Track files created by Out-File commands"""
        import re
        pattern = r'Out-File\s+(?:-FilePath\s+)?["\']([^"\']+)["\']'
        matches = re.findall(pattern, command, re.IGNORECASE)
        for file_path in matches:
            normalized = file_path.strip().lower()
            if normalized and '.' in normalized:
                if normalized in self.main_window._task_written_files:
                    continue
                self.main_window._task_written_files.add(normalized)
                try:
                    ae = getattr(self.main_window, 'ai_engine', None)
                    if ae is not None:
                        ae.discard_failed_read(normalized)
                        ae.remove_read_file(normalized)
                except Exception:
                    pass
                if hasattr(self.main_window, '_update_chat'):
                    self.main_window._update_chat(f"📄 File tracked from Out-File: {file_path}\n", "system")
    
    def _track_newitem_files(self, command: str):
        """Track files created by New-Item commands"""
        import re
        pattern = r'New-Item\s+-Path\s+["\']([^"\']+)["\']'
        matches = re.findall(pattern, command, re.IGNORECASE)
        for file_path in matches:
            normalized = file_path.strip().lower()
            if normalized and '.' in normalized:
                if normalized in self.main_window._task_written_files:
                    continue
                self.main_window._task_written_files.add(normalized)
                try:
                    ae = getattr(self.main_window, 'ai_engine', None)
                    if ae is not None:
                        ae.discard_failed_read(normalized)
                        ae.remove_read_file(normalized)
                except Exception:
                    pass
                if hasattr(self.main_window, '_update_chat'):
                    self.main_window._update_chat(f"📄 File tracked from New-Item: {file_path}\n", "system")
