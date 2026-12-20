"""
UI Controller - İçerik/görülüm değişiklikleri
Toggle, show, açılır pencereleri yönet
"""

import customtkinter as ctk
from .base_controller import BaseController
import os
from core.file_write_audit import log_write_file_result


class UIController(BaseController):
    """
    UI state ve görülüm yönetimi
    - Tema değişiklikleri
    - Panelleri göster/gizle
    - İçerik güncellemeleri
    """
    
    def toggle_word_wrap(self):
        """Sözcük kaydırmayı aç/kapat"""
        editor = self.get_editor()
        if editor:
            # Toggle word wrap state
            if hasattr(self.main_window, 'word_wrap_enabled'):
                self.main_window.word_wrap_enabled = not self.main_window.word_wrap_enabled
            else:
                self.main_window.word_wrap_enabled = True
            
            # Apply to editor
            wrap_mode = "word" if self.main_window.word_wrap_enabled else "none"
            editor.configure(wrap=wrap_mode)
            
            # Notify user
            status = "ON" if self.main_window.word_wrap_enabled else "OFF"
            self.show_message(f"Word wrap: {status}")
    
    def toggle_dark_theme(self):
        """Koyu temaya geç"""
        settings_controller = getattr(self.main_window, 'settings_controller', None)
        if settings_controller and hasattr(settings_controller, 'toggle_dark_theme'):
            return settings_controller.toggle_dark_theme()
        ctk.set_appearance_mode("dark")
        self.show_message("Theme: Dark")
    
    def toggle_light_theme(self):
        """Açık temaya geç"""
        settings_controller = getattr(self.main_window, 'settings_controller', None)
        if settings_controller and hasattr(settings_controller, 'toggle_light_theme'):
            return settings_controller.toggle_light_theme()
        ctk.set_appearance_mode("light")
        self.show_message("Theme: Light")
    
    def toggle_line_numbers(self):
        """Satır numaralarını aç/kapat"""
        if hasattr(self.main_window, 'line_numbers'):
            panel = self.main_window.line_numbers
            if panel.winfo_ismapped():
                panel.pack_forget()
            else:
                pack_kwargs = {"side": "left", "fill": "y"}
                editor_text = getattr(self.main_window, 'editor_text', None)
                if editor_text is not None:
                    pack_kwargs["before"] = editor_text
                panel.pack(**pack_kwargs)
    
    def show_command_palette(self):
        """Komut palet açılır penceresini göster"""
        if hasattr(self.main_window, 'show_command_palette'):
            self.main_window.show_command_palette()
    
    def show_open_view(self):
        """Dosya açma diyalogunu göster"""
        if hasattr(self.main_window, 'show_open_view'):
            self.main_window.show_open_view()
    
    def show_active_terminal(self):
        """Etkin terminal panelini göster"""
        if hasattr(self.main_window, 'terminal_controller'):
            return self.main_window.terminal_controller.show_active_terminal()
    
    def refresh_ui(self):
        """Tüm UI'ı yenile"""
        try:
            self.main_window.update()
        except Exception as e:
            self.show_message(f"UI refresh hatası: {e}", "error")
    
    def set_status_message(self, message):
        """Status barına mesaj yazma"""
        if hasattr(self.main_window, 'show_message'):
            self.main_window.show_message(message)
            return

        if hasattr(self.main_window, 'status_label'):
            status_label = self.main_window.status_label
            if hasattr(status_label, 'configure'):
                status_label.configure(text=message)
            elif hasattr(status_label, 'config'):
                status_label.config(text=message)
    
    def toggle_explorer(self):
        """Explorer panelini aç/kapat"""
        if hasattr(self.main_window, 'sidebar'):
            panel = self.main_window.sidebar
            if panel.winfo_ismapped():
                panel.pack_forget()
                self.show_message("Explorer: Hidden")
            else:
                panel.pack(side="left", fill="y", padx=5, pady=5)
                self.show_message("Explorer: Visible")
    
    def toggle_search(self):
        """Search panelini aç/kapat"""
        self.show_message("Search panel toggle - Not yet implemented")
    
    def toggle_source_control(self):
        """Source control panelini aç/kapat"""
        self.show_message("Source control panel toggle - Not yet implemented")
    
    def toggle_run(self):
        """Run panelini aç/kapat"""
        self.show_message("Run panel toggle - Not yet implemented")
    
    def toggle_extensions(self):
        """Extensions panelini aç/kapat"""
        self.show_message("Extensions panel toggle - Not yet implemented")
    
    def toggle_chat(self):
        """Chat panelini aç/kapat"""
        if hasattr(self.main_window, 'chat_frame'):
            panel = self.main_window.chat_frame
            if panel.winfo_ismapped():
                panel.pack_forget()
                self.show_message("Chat: Hidden")
            else:
                panel.pack(side="right", fill="both", expand=True)
                self.show_message("Chat: Visible")
    
    def toggle_terminal(self):
        """Terminal panelini aç/kapat"""
        if hasattr(self.main_window, 'terminal_controller'):
            return self.main_window.terminal_controller.toggle_terminal()
    
    def toggle_problems(self):
        """Problems panelini aç/kapat"""
        if hasattr(self.main_window, 'panel_manager'):
            self.show_message("Problems panel toggle")
    
    def toggle_output(self):
        """Output panelini aç/kapat"""
        self.show_message("Output panel toggle - Not yet implemented")
    
    def toggle_debug_console(self):
        """Debug console panelini aç/kapat"""
        self.show_message("Debug console panel toggle - Not yet implemented")
    
    # ============================================================================
    # FILE UI OPERATIONS
    # ============================================================================
    
    def new_file(self):
        """Yeni dosya oluştur"""
        editor = self.get_editor()
        if editor:
            previous_file = getattr(self.main_window, 'current_file', None)
            self.main_window._clear_active_editor_file_state(previous_file=previous_file)
            self.show_message("New file created")
    
    def open_file(self):
        """Dosya aç"""
        from tkinter import filedialog
        file_path = filedialog.askopenfilename(
            title="Open File",
            filetypes=[("All Files", "*.*"), ("Python Files", "*.py"), ("Text Files", "*.txt")]
        )
        if file_path:
            editor = self.get_editor()
            file_manager = getattr(self.main_window, 'file_manager', None)
            if editor and file_manager:
                content = file_manager.read_file(file_path)
                if content is not None:
                    previous_file = getattr(self.main_window, 'current_file', None)
                    self.main_window._apply_loaded_editor_file_state(file_path, content, previous_file=previous_file)
                    self.main_window.recent_manager.add_recent(file_path, "file")
    
    def save_file(self):
        """Dosyayı kaydet"""
        editor = self.get_editor()
        file_manager = getattr(self.main_window, 'file_manager', None)
        if editor and file_manager and hasattr(self.main_window, 'current_file') and self.main_window.current_file:
            content = editor.get("1.0", "end")
            write_metadata = {}
            write_ok = file_manager.write_file(self.main_window.current_file, content, metadata_out=write_metadata)
            log_write_file_result(
                file_path=self.main_window.current_file,
                write_metadata=write_metadata,
                success=bool(write_ok),
                actor='user',
                action='editor_save',
                operation_kind='manual_editor_save',
                executor='ui_controller',
                extra_details={'save_variant': 'save'},
            )
            if write_ok is False:
                self.show_message(f"Save failed: {os.path.basename(self.main_window.current_file)}", "error")
                return False
            workspace_root = getattr(self.main_window.file_manager, 'root_path', None) or getattr(self.main_window, 'project_path', None)
            _display = (os.path.relpath(self.main_window.current_file, workspace_root).replace(os.sep, '/') if workspace_root else os.path.basename(self.main_window.current_file))
            self.main_window._update_chat(f"File saved: {_display}\n", "system")
            editor.edit_modified(False)
            self.main_window._set_editor_dirty(False)
            self.main_window.register_current_file()
            self.main_window._refresh_diagnostics_after_save()
            self.show_message(f"Saved: {_display}")
            return True
        return False
    
    def save_file_as(self):
        """Dosyayı farklı adla kaydet"""
        from tkinter import filedialog
        file_path = filedialog.asksaveasfilename(
            title="Save As",
            defaultextension=".txt",
            filetypes=[("All Files", "*.*"), ("Python Files", "*.py"), ("Text Files", "*.txt")]
        )
        if file_path:
            editor = self.get_editor()
            file_manager = getattr(self.main_window, 'file_manager', None)
            if editor and file_manager:
                content = editor.get("1.0", "end")
                write_metadata = {}
                write_ok = file_manager.write_file(file_path, content, metadata_out=write_metadata)
                log_write_file_result(
                    file_path=file_path,
                    write_metadata=write_metadata,
                    success=bool(write_ok),
                    actor='user',
                    action='editor_save',
                    operation_kind='manual_editor_save_as',
                    executor='ui_controller',
                    extra_details={'save_variant': 'save_as'},
                )
                if write_ok is False:
                    self.show_message(f"Save failed: {os.path.basename(file_path)}", "error")
                    return False
                previous_file = getattr(self.main_window, 'current_file', None)
                editor.edit_modified(False)
                self.main_window._bind_active_editor_to_file(file_path, previous_file=previous_file)
                workspace_root = getattr(self.main_window.file_manager, 'root_path', None) or getattr(self.main_window, 'project_path', None)
                _display = (os.path.relpath(file_path, workspace_root).replace(os.sep, '/') if workspace_root else os.path.basename(file_path))
                if hasattr(self.main_window, '_update_chat'):
                    self.main_window._update_chat(f"File saved as: {_display}\n", "system")
                self.main_window.recent_manager.add_recent(file_path, "file")
                self.show_message(f"Saved as: {_display}")
                return True
        return False
    
    def clear_editor(self):
        """Editörü temizle"""
        editor = self.get_editor()
        if editor:
            previous_file = getattr(self.main_window, 'current_file', None)
            self.main_window._clear_active_editor_file_state(previous_file=previous_file)
            self.show_message("Editor cleared")
    
    def open_folder(self):
        """Klasör aç"""
        if hasattr(self.main_window, 'open_folder') or hasattr(self.main_window, '_open_folder'):
            method = getattr(self.main_window, '_open_folder', None) or getattr(self.main_window, 'open_folder', None)
            if method:
                return method()
    
    # ============================================================================
    # SETTINGS UI OPERATIONS
    # ============================================================================
    
    def open_settings_dialog(self):
        """Ayarlar dialog'unu aç"""
        from ui.settings_dialog import SettingsDialog
        dialog = SettingsDialog(self.main_window, on_settings_changed=self.main_window.on_settings_changed if hasattr(self.main_window, 'on_settings_changed') else None)
        dialog.show()

    def open_prompt_dialog(self):
        """Prompt dialog'unu aç"""
        from ui.prompt_dialog import PromptDialog
        prompt_manager = getattr(self.main_window, 'prompt_manager', None)
        if prompt_manager is None:
            self.show_message("Prompt manager unavailable", "warning")
            return None
        return PromptDialog(
            self.main_window,
            prompt_manager,
            on_save_callback=self.main_window.on_prompt_config_changed if hasattr(self.main_window, 'on_prompt_config_changed') else None,
        )

    def show_welcome(self):
        """Welcome ekranını göster"""
        self.show_message("Welcome page - Not yet implemented")
    
    def show_documentation(self):
        """Documentation'ı göster"""
        self.show_message("Documentation - Not yet implemented")
    
    def show_shortcuts(self):
        """Keyboard shortcuts'ı göster"""
        self.show_message("Keyboard shortcuts - Not yet implemented")
    
    def show_about(self):
        """About dialog'unu göster"""
        self.show_message("About Vato AI Agent")
    
    def show_more_recent(self):
        """Daha fazla recent item'ları göster"""
        if hasattr(self.main_window, 'recent_manager'):
            self.main_window._show_more_recent()
        else:
            self.show_message("Recent items - Not available")
    
    def clear_terminal(self):
        """Terminali temizle"""
        if hasattr(self.main_window, 'terminal_controller'):
            return self.main_window.terminal_controller.clear_terminal()
    
    def execute_terminal_command(self, command):
        """Terminal komutunu çalıştır"""
        if hasattr(self.main_window, 'terminal_controller'):
            return self.main_window.terminal_controller.execute_terminal_command(command)
    
    def run_file_with_selected_interpreter(self):
        """Dosyayı seçili Python yorumlayıcısı ile çalıştır"""
        if hasattr(self.main_window, 'run_file_with_selected_interpreter'):
            return self.main_window.run_file_with_selected_interpreter()
        else:
            self.show_message("No file to run")
    
    # ============================================================================
    # EDIT OPERATIONS (Phase 5)
    # ============================================================================
    
    def undo(self):
        """Geri al - editör ve chat_messages senkronizasyonu"""
        editor = self.get_editor()
        if editor:
            try:
                editor.edit_undo()
                # Chat messages'ı senkronize et
                if hasattr(self.main_window, 'chat_messages') and len(self.main_window.chat_messages) >= 2:
                    if self.main_window.chat_messages[-1].get('role') == 'assistant':
                        self.main_window.chat_messages.pop()
                    if self.main_window.chat_messages and self.main_window.chat_messages[-1].get('role') == 'user':
                        self.main_window.chat_messages.pop()
                    if hasattr(self.main_window, '_save_session'):
                        try:
                            self.main_window._save_session()
                        except Exception:
                            pass
            except Exception:
                pass
    
    def redo(self):
        """İleri al"""
        editor = self.get_editor()
        if editor:
            try:
                editor.edit_redo()
            except Exception:
                pass
    
    def cut(self):
        """Kes"""
        editor = self.get_editor()
        if editor:
            try:
                editor.event_generate("<<Cut>>")
            except Exception:
                pass
    
    def copy(self):
        """Kopyala"""
        editor = self.get_editor()
        if editor:
            try:
                editor.event_generate("<<Copy>>")
            except Exception:
                pass
    
    def paste(self):
        """Yapıştır"""
        editor = self.get_editor()
        if editor:
            try:
                editor.event_generate("<<Paste>>")
            except Exception:
                pass
