"""
Base Controller - Tüm controllerler için temel sınıf
"""

from typing import Any

from core.settings_manager import get_setting as get_app_setting, set_setting as set_app_setting


class BaseController:
    """Tüm controllert'ler için base sınıf"""
    
    def __init__(self, main_window):
        """
        Initialize base controller
        
        Args:
            main_window: MainWindow instance
        """
        self.main_window = main_window
        
    def get_file_manager(self):
        """Get file manager from main window"""
        if hasattr(self.main_window, 'file_manager'):
            return self.main_window.file_manager
        return None
    
    def get_editor(self):
        """Get editor text widget"""
        if hasattr(self.main_window, 'editor'):
            return self.main_window.editor
        if hasattr(self.main_window, 'editor_text'):
            return self.main_window.editor_text
        return None
    
    def show_message(self, message, msg_type="info"):
        """Show message to user"""
        if hasattr(self.main_window, 'show_message'):
            self.main_window.show_message(message, msg_type)
            return

        update_chat = getattr(self.main_window, '_update_chat', None)
        if callable(update_chat):
            tag = "system"
            if msg_type == "error":
                tag = "error"
            elif msg_type == "warning":
                tag = "warning"
            try:
                update_chat(f"{str(message).rstrip()}\n", tag)
            except Exception:
                pass
            return

        show_info = getattr(self.main_window, '_show_info', None)
        if callable(show_info):
            title = "Info"
            if msg_type == "error":
                title = "Error"
            elif msg_type == "warning":
                title = "Warning"
            try:
                show_info(title, str(message))
            except Exception:
                pass

    def get_setting(self, key: str, default: Any = None) -> Any:
        """Get application setting via shared settings manager."""
        return get_app_setting(key, default)

    def set_setting(self, key: str, value: Any) -> None:
        """Persist application setting via shared settings manager."""
        set_app_setting(key, value)
    
    def get_selected_text(self):
        """Get selected text from editor"""
        editor = self.get_editor()
        if editor:
            try:
                sel = editor.tag_ranges("sel")
                if sel:
                    return editor.get(sel[0], sel[1])
            except Exception:
                pass
        return None
