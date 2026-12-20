import customtkinter as ctk
import tkinter as tk
import threading
import queue
import time
from typing import Any, Optional

from ui.widget_access import (
    configure_selection_colors,
    get_entry_component,
    get_text_component,
)

class TerminalPanel(ctk.CTkFrame):
    def __init__(self, parent, ai_engine=None, on_command_executed=None, **kwargs):
        super().__init__(parent, **kwargs)
        
        self.ai_engine = ai_engine
        self.on_command_executed = on_command_executed
        self.output_queue = queue.Queue()
        self.is_processing = False
        self._terminal_menu: Optional[tk.Menu] = None
        self._last_exec = {"cmd": None, "ts": 0.0}
        self._queue_poll_after_id = None
        self._shutdown_requested = False
        
        self.setup_ui()
        self.setup_callbacks()
        self._schedule_output_queue_poll()
        
    def setup_ui(self):
        """Terminal arayüzünü kurar."""
        # Configure grid
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)
        
        # Header
        header_frame = ctk.CTkFrame(self)
        header_frame.grid(row=0, column=0, sticky="ew", padx=5, pady=(5, 0))
        header_frame.grid_columnconfigure(0, weight=1)
        
        # Title
        title_label = ctk.CTkLabel(header_frame, text="Terminal", font=ctk.CTkFont(size=14, weight="bold"))
        title_label.grid(row=0, column=0, sticky="w", padx=10, pady=5)
        
        # Control buttons - placed directly in header_frame
        self.start_btn = ctk.CTkButton(header_frame, text="Start", width=40, height=20, fg_color="transparent", hover_color="#333333", command=self.start_terminal, font=ctk.CTkFont(size=9))
        self.start_btn.grid(row=0, column=1, padx=(15, 2))
        
        self.stop_btn = ctk.CTkButton(header_frame, text="Stop", width=40, height=20, fg_color="transparent", hover_color="#333333", command=self.stop_terminal, font=ctk.CTkFont(size=9))
        self.stop_btn.grid(row=0, column=2, padx=2)
        
        self.clear_btn = ctk.CTkButton(header_frame, text="Clear", width=40, height=20, fg_color="transparent", hover_color="#333333", command=self.clear_output, font=ctk.CTkFont(size=9))
        self.clear_btn.grid(row=0, column=3, padx=2)
        
        # Output area
        self.output_text = ctk.CTkTextbox(self, wrap=tk.WORD, font=ctk.CTkFont(family="Consolas", size=11))
        self.output_text.grid(row=1, column=0, sticky="nsew", padx=5, pady=5)
        self.output_text.configure(state="disabled")
        
        # Input area
        input_frame = ctk.CTkFrame(self)
        input_frame.grid(row=2, column=0, sticky="ew", padx=5, pady=(0, 5))
        input_frame.grid_columnconfigure(0, weight=1)
        
        # Command input
        self.command_entry = ctk.CTkEntry(
            input_frame,
            font=ctk.CTkFont(family="Consolas", size=11),
            fg_color="#1e1e1e",
            border_color="#3c3c3c",
            text_color="#cccccc",
        )
        self.command_entry.grid(row=0, column=0, sticky="ew", padx=(10, 5), pady=10)
        self.command_entry.bind("<Return>", self.execute_command)
        self._install_terminal_text_controls()
        self._install_command_placeholder()
        
        # Execute button
        self.execute_btn = ctk.CTkButton(input_frame, text="Execute", width=60, fg_color="transparent", hover_color="#333333", command=self.execute_command)
        self.execute_btn.grid(row=0, column=1, padx=(0, 10), pady=10)
        
        # Status label
        self.status_label: Any = None
        
        # Approval frame (initially hidden)
        self.approval_frame = ctk.CTkFrame(self)
        self.approval_frame.grid_columnconfigure(1, weight=1)
        
        self.approval_label = ctk.CTkLabel(self.approval_frame, text="⚠️ Command approval:", text_color="orange")
        self.approval_label.grid(row=0, column=0, sticky="w", padx=10, pady=5)
        
        self.approval_command_label = ctk.CTkLabel(self.approval_frame, text="", text_color="white")
        self.approval_command_label.grid(row=1, column=0, columnspan=2, sticky="w", padx=10, pady=(0, 5))
        
        self.approve_btn = ctk.CTkButton(self.approval_frame, text="Approve", width=80, fg_color="transparent", hover_color="#333333", text_color="#4ec9b0", command=self.approve_command)
        self.approve_btn.grid(row=2, column=0, padx=10, pady=(0, 10))
        
        self.reject_btn = ctk.CTkButton(self.approval_frame, text="Reject", width=80, fg_color="transparent", hover_color="#333333", text_color="#f44336", command=self.reject_command)
        self.reject_btn.grid(row=2, column=1, padx=(0, 10), pady=(0, 10))
        
        self.current_pending_command = None
        
    def setup_callbacks(self):
        """Terminal callback'lerini ayarlar."""
        if self.ai_engine and self.ai_engine.terminal:
            self.ai_engine.terminal.set_callbacks(
                output_callback=self.on_terminal_output,
                error_callback=self.on_terminal_error
            )

    def sync_workspace_root(self):
        terminal = getattr(self.ai_engine, 'terminal', None) if self.ai_engine else None
        file_manager = getattr(self.ai_engine, 'file_manager', None) if self.ai_engine else None
        root_path = getattr(file_manager, 'root_path', None)
        if not terminal or not root_path:
            return
        try:
            normalized_root = __import__('os').path.abspath(root_path)
            if __import__('os').path.abspath(getattr(terminal, 'root_path', '') or '') != normalized_root:
                terminal.set_working_directory(normalized_root)
        except Exception:
            pass

    def _sync_terminal_workspace_root(self):
        self.sync_workspace_root()

    def get_command_text(self) -> str:
        try:
            value = str(self.command_entry.get() or "")
            if self._is_command_placeholder_showing():
                return ""
            return value
        except Exception:
            return ""

    def set_command_text(self, text: str) -> bool:
        try:
            self._clear_command_placeholder()
            self.command_entry.delete(0, tk.END)
            if text:
                self.command_entry.insert(0, str(text))
                try:
                    self.command_entry.configure(text_color=self._command_normal_fg)
                except Exception:
                    pass
                self._command_placeholder_visible = False
            else:
                self._show_command_placeholder()
            return True
        except Exception:
            return False

    def clear_command_text(self) -> bool:
        return self.set_command_text("")

    def _install_command_placeholder(self):
        self._command_placeholder_text = "Enter command..."
        self._command_placeholder_fg = "#7a7a7a"
        try:
            self._command_normal_fg = self.command_entry.cget("text_color")
        except Exception:
            self._command_normal_fg = ("#000000", "#FFFFFF")
        self._command_placeholder_visible = False
        self._show_command_placeholder()

        entry_widget = self._get_terminal_entry_widget()
        if entry_widget is None:
            entry_widget = self.command_entry

        bind_target: Any = entry_widget

        bind_target.bind("<FocusIn>", self._on_command_focus_in, add="+")
        bind_target.bind("<FocusOut>", self._on_command_focus_out, add="+")
        bind_target.bind("<ButtonPress-1>", self._on_command_pointer_down, add="+")
        bind_target.bind("<KeyPress>", self._on_command_key_press, add="+")

    def _is_command_placeholder_showing(self) -> bool:
        try:
            return bool(
                getattr(self, "_command_placeholder_visible", False)
                and self.command_entry.get() == self._command_placeholder_text
            )
        except Exception:
            return False

    def _show_command_placeholder(self):
        try:
            current_value = str(self.command_entry.get() or "")
            if current_value and not self._is_command_placeholder_showing():
                return
            self.command_entry.delete(0, tk.END)
            self.command_entry.insert(0, self._command_placeholder_text)
            self.command_entry.configure(text_color=self._command_placeholder_fg)
            self._command_placeholder_visible = True
        except Exception:
            pass

    def _clear_command_placeholder(self):
        try:
            if not self._is_command_placeholder_showing():
                return
            self.command_entry.delete(0, tk.END)
            self.command_entry.configure(text_color=self._command_normal_fg)
            self._command_placeholder_visible = False
        except Exception:
            pass

    def _on_command_focus_in(self, event=None):
        self._clear_command_placeholder()

    def _on_command_focus_out(self, event=None):
        if not self.get_command_text():
            self._show_command_placeholder()

    def _on_command_pointer_down(self, event=None):
        self._clear_command_placeholder()

    def _on_command_key_press(self, event=None):
        if event is None or not self._is_command_placeholder_showing():
            return None

        char = getattr(event, "char", "")
        if char or getattr(event, "keysym", "") in {"BackSpace", "Delete"}:
            self._clear_command_placeholder()
        return None

    def configure_selection_colors(self):
        configure_selection_colors(self.output_text)
        configure_selection_colors(self.command_entry, is_entry=True)

    def set_running_state(self, is_running: bool):
        self._set_terminal_status("Terminal online" if is_running else "Terminal offline", "green" if is_running else "gray")

    def _widget_exists(self, widget: Any) -> bool:
        if widget is None:
            return False
        exists = getattr(widget, "winfo_exists", None)
        if callable(exists):
            try:
                return bool(exists())
            except Exception:
                return False
        return True

    def _can_update_ui(self) -> bool:
        return not self._shutdown_requested and self._widget_exists(self)

    def _configure_status_label(self, text: str, color: str) -> bool:
        if not self._can_update_ui() or not self._widget_exists(getattr(self, "status_label", None)):
            return False
        try:
            self.status_label.configure(text=text, text_color=color)
            return True
        except Exception:
            return False

    def _install_terminal_text_controls(self):
        self._terminal_menu = tk.Menu(self, tearoff=0)

        output_textbox = get_text_component(self.output_text)
        entry_widget = get_entry_component(self.command_entry)

        self.configure_selection_colors()

        if entry_widget:
            try:
                entry_widget.configure(undo=True, autoseparators=True, maxundo=-1)
            except Exception:
                pass

        def bind_output(widget):
            widget.bind("<Control-c>", self._terminal_copy_output, add="+")
            widget.bind("<Control-a>", self._terminal_select_all_output, add="+")
            widget.bind("<Button-3>", self._terminal_output_context_menu, add="+")

        def bind_entry(widget):
            widget.bind("<Control-z>", self._terminal_undo_entry, add="+")
            widget.bind("<Control-y>", self._terminal_redo_entry, add="+")
            widget.bind("<Control-Z>", self._terminal_undo_entry, add="+")
            widget.bind("<Control-Y>", self._terminal_redo_entry, add="+")
            widget.bind("<Control-x>", self._terminal_cut_entry, add="+")
            widget.bind("<Control-c>", self._terminal_copy_entry, add="+")
            widget.bind("<Control-v>", self._terminal_paste_entry, add="+")
            widget.bind("<Control-a>", self._terminal_select_all_entry, add="+")
            widget.bind("<Button-3>", self._terminal_entry_context_menu, add="+")

        bind_output(self.output_text)
        if output_textbox:
            bind_output(output_textbox)

        bind_entry(self.command_entry)
        if entry_widget:
            bind_entry(entry_widget)

    def _get_terminal_entry_widget(self) -> Any:
        return get_entry_component(self.command_entry)

    def _get_terminal_output_widget(self) -> Any:
        return get_text_component(self.output_text)

    def _terminal_undo_entry(self, event=None):
        w = self._get_terminal_entry_widget()
        try:
            w.edit_undo()
        except Exception:
            return "break"
        return "break"

    def _terminal_redo_entry(self, event=None):
        w = self._get_terminal_entry_widget()
        try:
            w.edit_redo()
        except Exception:
            return "break"
        return "break"

    def _terminal_cut_entry(self, event=None):
        w = self._get_terminal_entry_widget()
        try:
            w.event_generate("<<Cut>>")
        except Exception:
            return "break"
        return "break"

    def _terminal_copy_entry(self, event=None):
        w = self._get_terminal_entry_widget()
        try:
            w.event_generate("<<Copy>>")
        except Exception:
            return "break"
        return "break"

    def _terminal_paste_entry(self, event=None):
        w = self._get_terminal_entry_widget()
        try:
            w.event_generate("<<Paste>>")
        except Exception:
            return "break"
        return "break"

    def _terminal_select_all_entry(self, event=None):
        w = self._get_terminal_entry_widget()
        try:
            w.selection_range(0, tk.END)
        except Exception:
            return "break"
        return "break"

    def _terminal_copy_output(self, event=None):
        w = self._get_terminal_output_widget()
        try:
            w.event_generate("<<Copy>>")
        except Exception:
            return "break"
        return "break"

    def _terminal_select_all_output(self, event=None):
        w = self._get_terminal_output_widget()
        try:
            w.tag_add("sel", "1.0", "end-1c")
        except Exception:
            return "break"
        return "break"

    def _terminal_entry_context_menu(self, event):
        m = self._terminal_menu
        if m is None:
            return "break"
        m.delete(0, "end")

        w = self._get_terminal_entry_widget()
        state = str(w.cget("state")) if hasattr(w, "cget") else "normal"
        editable = state != "disabled"

        m.add_command(label="Undo", accelerator="Ctrl+Z", command=lambda: self._terminal_undo_entry())
        m.add_command(label="Redo", accelerator="Ctrl+Y", command=lambda: self._terminal_redo_entry())
        m.add_separator()
        m.add_command(label="Cut", accelerator="Ctrl+X", command=lambda: self._terminal_cut_entry())
        m.add_command(label="Copy", accelerator="Ctrl+C", command=lambda: self._terminal_copy_entry())
        m.add_command(label="Paste", accelerator="Ctrl+V", command=lambda: self._terminal_paste_entry())
        m.add_separator()
        m.add_command(label="Select All", accelerator="Ctrl+A", command=lambda: self._terminal_select_all_entry())

        if not editable:
            m.entryconfig("Undo", state="disabled")
            m.entryconfig("Redo", state="disabled")
            m.entryconfig("Cut", state="disabled")
            m.entryconfig("Paste", state="disabled")

        try:
            m.tk_popup(event.x_root, event.y_root)
        finally:
            m.grab_release()
        return "break"

    def _terminal_output_context_menu(self, event):
        m = self._terminal_menu
        if m is None:
            return "break"
        m.delete(0, "end")
        m.add_command(label="Copy", accelerator="Ctrl+C", command=lambda: self._terminal_copy_output())
        m.add_command(label="Select All", accelerator="Ctrl+A", command=lambda: self._terminal_select_all_output())
        try:
            m.tk_popup(event.x_root, event.y_root)
        finally:
            m.grab_release()
        return "break"
    
    def start_terminal(self):
        """Terminal'i başlatır."""
        if self.ai_engine:
            self.sync_workspace_root()
            success = self.ai_engine.terminal.start_terminal()
            if success:
                self.set_running_state(True)
                self.append_output("Terminal started...\n", "system")
            else:
                self.append_output("Failed to start terminal.\n", "error")
            return success
        return False
    
    def stop_terminal(self):
        """Terminal'i durdurur."""
        if self.ai_engine:
            self.ai_engine.terminal.stop_terminal()
            self.set_running_state(False)
            self.append_output("Terminal durduruldu.\n", "system")

    def create_new_terminal(self):
        """Restart the integrated terminal session."""
        terminal = getattr(self.ai_engine, 'terminal', None) if self.ai_engine else None
        if not terminal:
            self.append_output("Terminal not available.\n", "error")
            return False

        self.sync_workspace_root()
        success = False
        try:
            if hasattr(terminal, 'restart_terminal'):
                success = bool(terminal.restart_terminal())
            else:
                terminal.stop_terminal()
                success = bool(terminal.start_terminal())
        except Exception as exc:
            self.append_output(f"Terminal restart error: {exc}\n", "error")
            return False

        if success:
            self.clear_output()
            self.set_running_state(True)
            self.append_output("New terminal session started.\n", "system")
        else:
            self.append_output("Failed to restart terminal session.\n", "error")
        return success

    def split_terminal(self):
        """Single-terminal layout placeholder for split requests."""
        self.append_output("Split terminal is not available in the current layout.\n", "warning")
        self.focus_terminal()
        return False

    def focus_terminal(self):
        """Focus terminal command entry."""
        try:
            self.command_entry.focus_set()
        except Exception:
            entry_widget = get_entry_component(self.command_entry)
            if entry_widget is not None:
                try:
                    entry_widget.focus_set()
                except Exception:
                    pass
    
    def execute_command(self, event_or_command=None):
        """Komutu çalıştırır. Dışarıdan string komut veya event kabul eder."""
        # Dışarıdan string komut geldiyse onu kullan
        if isinstance(event_or_command, str) and event_or_command.strip():
            command = event_or_command.strip()
        else:
            command = self.get_command_text().strip()
        
        if not command:
            return "break" if event_or_command is not None else None

        now = time.time()
        if self._last_exec["cmd"] == command and (now - self._last_exec["ts"]) < 0.25:
            return "break" if event_or_command is not None else None
        self._last_exec = {"cmd": command, "ts": now}
        
        self.clear_command_text()
        self.append_output(command + "\n", "command")
        
        # Komutu thread'de çalıştır
        threading.Thread(target=self._run_command, args=(command,), daemon=True).start()
        try:
            if self.on_command_executed:
                self.on_command_executed(command)
        except Exception:
            pass
        return "break" if event_or_command is not None else None
    
    def _run_command(self, command):
        """Komutu thread içinde çalıştırır."""
        try:
            if self.ai_engine and self.ai_engine.terminal:
                self.sync_workspace_root()
                self.ai_engine.terminal.execute_command(command, wait_for_output=False)
                return
            self.append_output("❌ Terminal not available.\n", "error")
                
        except Exception as e:
            self.append_output(f"Terminal error: {str(e)}\n", "error")
    
    def show_approval_dialog(self, command: str):
        """Onay dialogunu gösterir."""
        if threading.current_thread() is not threading.main_thread():
            self.output_queue.put(("show_approval", command))
            return
        self.current_pending_command = command
        self.approval_command_label.configure(text=f"Command: {command}")
        self.approval_frame.grid(row=4, column=0, sticky="ew", padx=5, pady=(5, 0))
        self.append_output(f"⚠️ '{command}' komutu onay bekliyor...\n", "warning")
    
    def approve_command(self):
        """Komutu onaylar."""
        if self.current_pending_command and self.ai_engine:
            success = self.ai_engine.approve_pending_command(self.current_pending_command)
            if success:
                self.append_output(f"✅ Approved and executed: {self.current_pending_command}\n", "success")
            else:
                self.append_output(f"❌ Failed to execute: {self.current_pending_command}\n", "error")
            
            self.hide_approval_dialog()
    
    def reject_command(self):
        """Komutu reddeder."""
        if self.current_pending_command and self.ai_engine:
            self.ai_engine.reject_pending_command(self.current_pending_command)
            self.append_output(f"🚫 Rejected: {self.current_pending_command}\n", "warning")
            self.hide_approval_dialog()
    
    def hide_approval_dialog(self):
        """Onay dialogunu gizler."""
        if threading.current_thread() is not threading.main_thread():
            self.output_queue.put(("hide_approval",))
            return
        self.approval_frame.grid_forget()
        self.current_pending_command = None
    
    def append_output(self, text: str, text_type: str = "output"):
        """Output ekler - Sadece terminal komutları için."""
        if threading.current_thread() is not threading.main_thread():
            self.output_queue.put(("append", text, text_type))
            return

        self._append_output_now(text, text_type)

    def _append_output_now(self, text: str, text_type: str = "output"):
        """Append terminal output from the UI thread."""
        if not self._can_update_ui() or not self._widget_exists(getattr(self, "output_text", None)):
            return

        self.output_text.configure(state="normal")
        
        # Terminal için özel format
        if text_type == "command":
            self.output_text.insert(tk.END, f"$ {text}")
        elif text_type == "error":
            self.output_text.insert(tk.END, f"ERROR: {text}")
        elif text_type == "warning":
            self.output_text.insert(tk.END, f"WARNING: {text}")
        elif text_type == "success":
            self.output_text.insert(tk.END, f"SUCCESS: {text}")
        elif text_type == "system":
            self.output_text.insert(tk.END, f"[SYSTEM] {text}")
        else:
            # Normal terminal output
            self.output_text.insert(tk.END, text)
        
        self.output_text.configure(state="disabled")
        self.output_text.see(tk.END)

    def _set_terminal_status(self, text: str, color: str):
        if threading.current_thread() is not threading.main_thread():
            if self._shutdown_requested:
                return
            self.output_queue.put(("status", text, color))
            return
        self._configure_status_label(text, color)
    
    def on_terminal_output(self, text: str):
        """Terminal output callback'i."""
        self.append_output(text + "\n", "output")
    
    def on_terminal_error(self, text: str):
        """Terminal error callback'i."""
        self.append_output(text + "\n", "error")
    
    def clear_output(self):
        """Output'u temizler."""
        if threading.current_thread() is not threading.main_thread():
            self.output_queue.put(("clear",))
            return

        self._clear_output_now()

    def _clear_output_now(self):
        """Clear terminal output from the UI thread."""
        if not self._can_update_ui() or not self._widget_exists(getattr(self, "output_text", None)):
            return

        self.output_text.configure(state="normal")
        self.output_text.delete(1.0, tk.END)
        self.output_text.configure(state="disabled")

    def _schedule_output_queue_poll(self):
        if self._shutdown_requested or not self._widget_exists(self):
            return
        try:
            self._queue_poll_after_id = self.after(50, self._process_output_queue)
        except Exception:
            self._queue_poll_after_id = None

    def _process_output_queue(self):
        self._queue_poll_after_id = None
        if self._shutdown_requested or not self._widget_exists(self):
            return

        try:
            while True:
                item = self.output_queue.get_nowait()
                action = item[0]
                if action == "append":
                    _, text, text_type = item
                    self._append_output_now(text, text_type)
                elif action == "clear":
                    self._clear_output_now()
                elif action == "status":
                    _, text, color = item
                    self._configure_status_label(text, color)
                elif action == "show_approval":
                    _, command = item
                    self.show_approval_dialog(command)
                elif action == "hide_approval":
                    self.hide_approval_dialog()
        except queue.Empty:
            pass
        finally:
            self._schedule_output_queue_poll()

    def shutdown(self):
        """Stop polling UI queues before the widget is destroyed."""
        self._shutdown_requested = True
        after_id = self._queue_poll_after_id
        self._queue_poll_after_id = None
        if after_id is not None:
            try:
                self.after_cancel(after_id)
            except Exception:
                pass
    
    def configure_tags(self):
        """CTkTextbox renklerini yapılandırır - Not: CTkTextbox tag_configure desteklemiyor."""
        # CTkTextbox tag_configure desteklemiyor, bu yüzden bu metod boş
        # Renklendirme yerine farklı stil yaklaşımı kullanılabilir
        pass
    
    def get_command_history(self) -> list:
        """Komut geçmişini döndürür."""
        if self.ai_engine:
            return self.ai_engine.get_terminal_history()
        return []
