"""
Panel Management System for Vato AI Agent
VS Code benzeri panel yönetimi
"""
import tkinter as tk
from tkinter import ttk
import customtkinter as ctk
import os
import logging
import queue
import threading
from typing import Any, Dict, Optional
from collections.abc import Callable
from dataclasses import dataclass

@dataclass
class Panel:
    name: str
    icon: str
    widget: ctk.CTkFrame
    visible: bool = True
    position: str = "bottom"  # left, right, bottom
    shortcut: str = ""
    toggle_command: Optional[Callable] = None

class PanelManager:
    def __init__(self, main_window):
        self.main_window = main_window
        self.panels: Dict[str, Panel] = {}
        self.panel_containers: Dict[str, ctk.CTkFrame] = {}
        self.active_panel = None
        self.bottom_frame = None
        self.bottom_notebook = None
        self._bottom_notebook_style = "BottomCentered.TNotebook"
        self._bottom_tab_style = "BottomCentered.TNotebook.Tab"
        self._bottom_tab_texts = ["Problems", "Output", "Debug"]
        self._bottom_bg = "#1e1e1e"
        self._bottom_notebook_right_cover = None
        self._bottom_notebook_bottom_cover = None
        self._tab_base_text = {
            "problems": self._bottom_tab_texts[0],
            "output": self._bottom_tab_texts[1],
            "debug": self._bottom_tab_texts[2],
        }
        self._tab_frames: Dict[str, ctk.CTkFrame] = {}
        self._tab_counts = {"problems": 0, "output": 0, "debug": 0}
        self._problems_textbox = None
        self._problems_inner = None
        self._problems_menu = None
        self._problem_line_map: list[tuple[int, int, dict[str, Any]]] = []
        self._problem_selected_entry = None
        self._problem_buttons = []
        self._problem_buckets = {"diagnostics": [], "runtime": []}
        self._ui_queue: queue.Queue[tuple] = queue.Queue()
        self._ui_poll_after_id = None
        self._shutdown_requested = False
        self._placeholders = {
            "problems": "No problems.\n",
            "output": "No output.\n",
            "debug": "Debug console is empty.\n",
            "search": "Search results will appear here.\n",
            "source_control": "No source control data.\n",
            "run": "Run output will appear here.\n",
            "extensions": "Extensions list is empty.\n",
        }
        
        self.setup_default_panels()
        self._schedule_ui_queue_poll()
    
    def setup_default_panels(self):
        """Varsayılan panelleri oluşturur"""
        bottom_parent = getattr(self.main_window, "bottom_panel_host", getattr(self.main_window, "main_container", self.main_window))

        # Apply dark ttk styles BEFORE creating the Notebook so the widget's
        # first paint uses our dark theme instead of the native white Windows
        # Notebook client area (which caused a visible white flash over the
        # Problems/Output/Debug panels during startup).
        try:
            self._center_bottom_tabs()
        except Exception:
            pass
        try:
            style = ttk.Style()
            # Also force the BASE TNotebook/TFrame styles dark. Between widget
            # creation and our custom-style resolution, Tk may briefly fall back
            # to the base style; pre-darkening it prevents a white one-frame
            # flash during Notebook map.
            style.configure(
                "TNotebook",
                background=self._bottom_bg,
                borderwidth=0,
                lightcolor=self._bottom_bg,
                darkcolor=self._bottom_bg,
                bordercolor=self._bottom_bg,
            )
            style.configure("TFrame", background=self._bottom_bg)
        except Exception:
            pass

        self.bottom_frame = ctk.CTkFrame(bottom_parent, fg_color=self._bottom_bg, corner_radius=0, border_width=0)
        self.bottom_frame.pack(fill="both", expand=True, padx=5, pady=5)

        self.bottom_notebook = ttk.Notebook(self.bottom_frame)
        try:
            self.bottom_notebook.configure(style=self._bottom_notebook_style)
        except Exception:
            pass
        try:
            self.bottom_notebook.configure(takefocus=0, padding=0)
        except Exception:
            pass
        try:
            self.bottom_notebook["borderwidth"] = 0
        except Exception:
            pass
        self.bottom_notebook.pack(fill="both", expand=True)
        try:
            self.bottom_notebook.bind("<Configure>", self._on_bottom_notebook_configure, add="+")
        except Exception:
            pass
        self._cover_bottom_notebook_artifact()
        
        # Problems Panel
        problems_frame = ctk.CTkFrame(self.bottom_notebook, fg_color=self._bottom_bg, corner_radius=0, border_width=0)
        
        problems_list = ctk.CTkTextbox(problems_frame, height=200)
        self._flatten_ctk_textbox(problems_list)
        problems_list.pack(fill="both", expand=True, padx=5, pady=5)
        self._problems_textbox = problems_list
        self._bind_problems_context_menu(problems_list)
        self._init_textbox(problems_list, "problems")
        self._cover_bottom_artifact(problems_frame)
        self.bottom_notebook.add(problems_frame, text=self._bottom_tab_texts[0])
        self._tab_frames["problems"] = problems_frame
        self._set_tab_count("problems", 0)
        
        self.register_panel("problems", Panel(
            name="Problems",
            icon="⚠️",
            widget=problems_frame,
            visible=True,
            position="bottom",
            shortcut="Ctrl+Shift+M",
            toggle_command=self.main_window.toggle_problems
        ))
        
        # Output Panel
        output_frame = ctk.CTkFrame(self.bottom_notebook, fg_color=self._bottom_bg, corner_radius=0, border_width=0)
        
        output_text = ctk.CTkTextbox(output_frame, height=200)
        self._flatten_ctk_textbox(output_text)
        output_text.pack(fill="both", expand=True, padx=5, pady=5)
        self._init_textbox(output_text, "output")
        
        # Add right-click context menu for clearing
        output_text.bind("<Button-3>", self._show_output_context_menu)
        
        self._cover_bottom_artifact(output_frame)
        self.bottom_notebook.add(output_frame, text=self._bottom_tab_texts[1])
        self._tab_frames["output"] = output_frame
        self._set_tab_count("output", 0)
        
        self.register_panel("output", Panel(
            name="Output",
            icon="📤",
            widget=output_frame,
            visible=True,
            position="bottom",
            shortcut="Ctrl+Shift+U",
            toggle_command=self.main_window.toggle_output
        ))
        
        # Debug Console Panel
        debug_frame = ctk.CTkFrame(self.bottom_notebook, fg_color=self._bottom_bg, corner_radius=0, border_width=0)
        
        debug_text = ctk.CTkTextbox(debug_frame, height=200)
        self._flatten_ctk_textbox(debug_text)
        debug_text.pack(fill="both", expand=True, padx=5, pady=5)
        self._init_textbox(debug_text, "debug")
        
        # Add right-click context menu for clearing
        debug_text.bind("<Button-3>", self._show_debug_context_menu)
        
        self._cover_bottom_artifact(debug_frame)
        self.bottom_notebook.add(debug_frame, text=self._bottom_tab_texts[2])
        self._tab_frames["debug"] = debug_frame
        self._set_tab_count("debug", 0)
        
        self.register_panel("debug", Panel(
            name="Debug Console",
            icon="🐛",
            widget=debug_frame,
            visible=True,
            position="bottom",
            shortcut="Ctrl+Shift+Y",
            toggle_command=self.main_window.toggle_debug_console
        ))

        try:
            self._center_bottom_tabs()
        except Exception:
            pass

    def _on_bottom_notebook_configure(self, event=None):
        try:
            self._center_bottom_tabs()
        except Exception:
            pass
        try:
            self._cover_bottom_notebook_artifact()
        except Exception:
            return

    def _center_bottom_tabs(self):
        try:
            style = ttk.Style()
            style.configure(
                self._bottom_notebook_style,
                background=self._bottom_bg,
                borderwidth=0,
                relief="flat",
                lightcolor=self._bottom_bg,
                darkcolor=self._bottom_bg,
                bordercolor=self._bottom_bg,
                focuscolor=self._bottom_bg,
                tabmargins=(2, 2, 2, 2),
            )
            try:
                style.layout(
                    self._bottom_tab_style,
                    [
                        ("Notebook.tab", {
                            "sticky": "nswe",
                            "children": [
                                ("Notebook.padding", {
                                    "side": "top",
                                    "sticky": "nswe",
                                    "children": [
                                        ("Notebook.label", {"side": "top", "sticky": ""})
                                    ],
                                })
                            ],
                        })
                    ],
                )
            except Exception:
                pass
            style.configure(
                self._bottom_tab_style,
                background=self._bottom_bg,
                foreground="#d4d4d4",
                padding=(10, 4),
                borderwidth=0,
                relief="flat",
                lightcolor=self._bottom_bg,
                darkcolor=self._bottom_bg,
                bordercolor=self._bottom_bg,
            )
            style.map(
                self._bottom_tab_style,
                background=[
                    ("selected", "#555555"),  # Dark gray for selected tab
                    ("active", "#444444"),    # Darker gray for active/hover
                ],
                foreground=[
                    ("selected", "#ffffff"),   # White text for selected
                    ("active", "#cccccc"),    # Light gray text for active/hover
                ],
            )
        except Exception:
            return

    def _set_tab_count(self, panel_id: str, count: int):
        try:
            self._tab_counts[panel_id] = int(count)
        except Exception:
            self._tab_counts[panel_id] = 0

        base = self._tab_base_text.get(panel_id)
        if not base:
            return

        try:
            c = int(self._tab_counts.get(panel_id, 0))
        except Exception:
            c = 0

        label = f"{base} ({c})" if c > 0 else base

        try:
            if self.bottom_notebook and panel_id in self._tab_frames:
                self.bottom_notebook.tab(self._tab_frames[panel_id], text=label)
        except Exception:
            return

    def set_diagnostics(self, diagnostics: list):
        try:
            self._problem_buckets["diagnostics"] = list(diagnostics or [])
        except Exception:
            self._problem_buckets["diagnostics"] = []
        self._render_problems()

    def _render_problems(self):
        tb = self._problems_textbox
        if not tb:
            return
        inner = self._problems_inner or self._get_inner_text_widget(tb)
        if inner:
            self._problems_inner = inner
        text_target = inner if inner is not None else tb

        try:
            diagnostics = list(self._problem_buckets.get("diagnostics") or [])
        except Exception:
            diagnostics = []
        try:
            runtime = list(self._problem_buckets.get("runtime") or [])
        except Exception:
            runtime = []

        entries = diagnostics + runtime

        tb.configure(state="normal")
        try:
            text_target.delete("1.0", tk.END)
        except Exception:
            tb.delete("1.0", tk.END)
        self._problem_line_map = []
        self._problem_buttons = []
        if not entries:
            try:
                text_target.insert(tk.END, self._placeholders.get("problems", ""))
            except Exception:
                tb.insert(tk.END, self._placeholders.get("problems", ""))
            tb.configure(state="disabled")
            self._set_tab_count("problems", 0)
            return

        for e in entries:
            sev = (e.get("severity") or "ERROR").strip()
            msg = (e.get("message") or "").strip()
            file = (e.get("file") or "").strip()
            line = e.get("line") or 0
            start_line = 1
            try:
                start_line = int(str(text_target.index("end-1c")).split(".")[0])
            except Exception:
                start_line = 1
            try:
                text_target.insert(tk.END, f"{sev}: {msg}")
            except Exception:
                tb.insert(tk.END, f"{sev}: {msg}")

            show_send = bool(file) and sev.upper() != "INFO"
            if show_send:
                try:
                    text_target.insert(tk.END, "   ")
                except Exception:
                    tb.insert(tk.END, "   ")
                try:
                    btn = ctk.CTkButton(
                        tb,
                        text="Send",
                        width=44,
                        height=18,
                        fg_color="#555555",
                        hover_color="#666666",
                        text_color="#ffffff",
                        font=("Arial", 9),
                        corner_radius=4,
                        command=lambda entry=e: self._send_problem_entry_to_chat(entry),
                    )
                    if inner:
                        inner.window_create(tk.END, window=btn)
                    self._problem_buttons.append(btn)
                except Exception:
                    pass
            try:
                text_target.insert(tk.END, "\n")
            except Exception:
                tb.insert(tk.END, "\n")
            if file:
                if line:
                    try:
                        text_target.insert(tk.END, f"  File: {file}:{line}\n")
                    except Exception:
                        tb.insert(tk.END, f"  File: {file}:{line}\n")
                else:
                    try:
                        text_target.insert(tk.END, f"  File: {file}\n")
                    except Exception:
                        tb.insert(tk.END, f"  File: {file}\n")
            try:
                text_target.insert(tk.END, "\n")
            except Exception:
                tb.insert(tk.END, "\n")
            end_line = start_line
            try:
                end_line = int(str(text_target.index("end-1c")).split(".")[0])
            except Exception:
                end_line = start_line
            try:
                self._problem_line_map.append((start_line, end_line, e))
            except Exception:
                pass

        tb.configure(state="disabled")
        self._set_tab_count("problems", len(entries))

    def _send_problem_entry_to_chat(self, entry: Optional[dict[str, Any]]):
        if not entry:
            return

        severity = (entry.get("severity") or "ERROR").strip()
        message = (entry.get("message") or "").strip()
        file_path = (entry.get("file") or "").strip()
        line = entry.get("line") or 0
        source = (entry.get("source") or "").strip()

        context = ""
        try:
            if file_path and line and hasattr(self.main_window, "file_manager") and self.main_window.file_manager:
                content = self.main_window.file_manager.read_file(file_path)
                if content:
                    lines = content.splitlines()
                    i = max(0, int(line) - 1)
                    a = max(0, i - 2)
                    b = min(len(lines), i + 3)
                    snippet = "\n".join(lines[a:b])
                    context = f"\n\nContext (around line {line}):\n```\n{snippet}\n```"
        except Exception:
            context = ""

        payload = f"Problem:\n- Severity: {severity}\n- Message: {message}\n- Source: {source or 'unknown'}"
        if file_path:
            payload += f"\n- File: {file_path}"
        if line:
            payload += f"\n- Line: {line}"
        hint = ""
        try:
            if (source or "").strip().lower() == "ruff" and (message or "").strip().upper().startswith("F841:"):
                hint = "\n\nHint: This is an 'unused variable' warning. Fix it if appropriate, e.g. write `HesapMakinesi(root)` instead of `app = HesapMakinesi(root)`. Preserve the lines `root = tk.Tk()` and `root.mainloop()`." 
        except Exception:
            hint = ""

        payload += context + hint + "\n\nFix this."

        try:
            # Modern input'u kontrol et
            if hasattr(self.main_window, 'modern_chat_input') and self.main_window.modern_chat_input:
                current = self.main_window.modern_chat_input.get_content()
                if current:
                    self.main_window.modern_chat_input.set_content(current + "\n\n" + payload)
                else:
                    self.main_window.modern_chat_input.set_content(payload)
                self.main_window.modern_chat_input.focus()
            elif hasattr(self.main_window, "chat_entry") and self.main_window.chat_entry:
                self.main_window.chat_entry.configure(state="normal")
                current = self.main_window.chat_entry.get("1.0", "end-1c").strip()
                if hasattr(self.main_window, "_is_chat_placeholder_showing") and self.main_window._is_chat_placeholder_showing():
                    current = ""
                    self.main_window.chat_entry.delete("1.0", "end")
                if current:
                    self.main_window.chat_entry.insert("end", "\n\n" + payload)
                else:
                    self.main_window.chat_entry.insert("1.0", payload)
                self.main_window.chat_entry.focus_set()
        except Exception:
            return

    def _flatten_ctk_textbox(self, widget: ctk.CTkTextbox):
        try:
            widget.configure(
                fg_color=self._bottom_bg, 
                corner_radius=0, 
                border_width=0,
                border_spacing=0,
                text_color="#cccccc",  # Light text color
                border_color="#444444",  # Dark border
                scrollbar_button_color="#555555",
                scrollbar_button_hover_color="#666666"
            )
        except Exception:
            pass
        
        inner = self._get_inner_text_widget(widget)
        if inner is None:
            return
        try:
            inner.configure(
                background=self._bottom_bg,
                relief="flat",
                bd=0,
                borderwidth=0,
                highlightthickness=0,
                highlightbackground=self._bottom_bg,
                highlightcolor=self._bottom_bg,
                insertbackground="#d4d4d4",
                selectbackground="#555555",  # Dark gray selection instead of blue
                selectforeground="#ffffff",   # White text on selection
                inactiveselectbackground="#444444"  # Inactive selection
            )
        except Exception:
            return

    def _get_inner_text_widget(self, widget) -> Optional[tk.Text]:
        inner = None
        try:
            inner = getattr(widget, "_textbox", None)
        except Exception:
            inner = None
        if inner is None:
            try:
                inner = getattr(widget, "textbox", None)
            except Exception:
                inner = None
        return inner

    def _bind_problems_context_menu(self, textbox: ctk.CTkTextbox):
        inner = self._get_inner_text_widget(textbox)
        if not inner:
            return
        self._problems_inner = inner
        try:
            menu = tk.Menu(inner, tearoff=0)
            menu.add_command(label="Send to AI Chat", command=self._send_selected_problem_to_chat)
            self._problems_menu = menu
        except Exception:
            self._problems_menu = None
            return
        try:
            inner.bind("<Button-3>", self._on_problems_right_click, add="+")
        except Exception:
            return
        try:
            inner.bind("<Double-Button-1>", self._on_problems_double_click, add="+")
        except Exception:
            return
        try:
            inner.bind("<Control-c>", self._copy_problems_selection, add="+")
            inner.bind("<Control-C>", self._copy_problems_selection, add="+")
        except Exception:
            return

    def _copy_problems_selection(self, event=None):
        inner = self._problems_inner
        if not inner:
            return
        try:
            inner.event_generate("<<Copy>>")
        except Exception:
            pass
        return "break"

    def _on_problems_double_click(self, event=None):
        if event is None:
            return
        inner = self._problems_inner
        if not inner:
            return
        try:
            idx = inner.index(f"@{event.x},{event.y}")
            line_no = int(str(idx).split(".")[0])
        except Exception:
            return

        entry = None
        try:
            for start_line, end_line, e in self._problem_line_map:
                if start_line <= line_no <= end_line:
                    entry = e
                    break
        except Exception:
            entry = None

        if not entry:
            return
        try:
            file_path = (entry.get("file") or "").strip()
            line = int(entry.get("line") or 0)
        except Exception:
            return

        if not file_path or line <= 0:
            return

        try:
            if hasattr(self.main_window, "open_file_at"):
                self.main_window.open_file_at(file_path, line)
        except Exception:
            return

    def _on_problems_right_click(self, event=None):
        if event is None:
            return
        inner = self._problems_inner
        if not inner:
            return
        try:
            idx = inner.index(f"@{event.x},{event.y}")
            line = int(str(idx).split(".")[0])
        except Exception:
            return

        entry = None
        try:
            for start_line, end_line, e in self._problem_line_map:
                if start_line <= line <= end_line:
                    entry = e
                    break
        except Exception:
            entry = None

        # Check if text is selected
        has_selection = False
        try:
            if hasattr(inner, 'tag_ranges') and inner.tag_ranges("sel"):
                has_selection = True
        except Exception:
            pass
        
        # Create context menu based on selection state
        try:
            menu = tk.Menu(inner, tearoff=0)
            
            has_send_option = False
            if entry:
                try:
                    if not (entry.get("file") or "").strip():
                        entry = None
                except Exception:
                    entry = None
            
            if entry:
                self._problem_selected_entry = entry
                menu.add_command(label="Send to AI Chat", command=self._send_selected_problem_to_chat)
                has_send_option = True
            
            if has_selection:
                menu.add_command(label="Copy", command=self._copy_problems_selection)
                if has_send_option:
                    menu.add_separator()  # Add separator only if both options exist
            
            # Always add Clear option
            if has_selection or has_send_option:
                menu.add_separator()
            menu.add_command(label="Clear", command=self.clear_problems)
            
            self._problems_menu = menu
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            try:
                if hasattr(self, '_problems_menu') and self._problems_menu:
                    self._problems_menu.grab_release()
            except Exception:
                pass

    def _send_selected_problem_to_chat(self):
        entry = self._problem_selected_entry
        if not entry:
            return
        self._send_problem_entry_to_chat(entry)

    def _cover_bottom_artifact(self, frame: ctk.CTkFrame):
        try:
            bottom_cover = ctk.CTkFrame(frame, fg_color=self._bottom_bg, corner_radius=0, border_width=0, height=2)
            bottom_cover.place(relx=0, rely=1.0, relwidth=1.0, y=0, anchor="sw")
            right_cover = ctk.CTkFrame(frame, fg_color=self._bottom_bg, corner_radius=0, border_width=0, width=2)
            right_cover.place(relx=1.0, rely=0, relheight=1.0, x=0, anchor="ne")
            bottom_cover.lift()
            right_cover.lift()
        except Exception:
            return

    def _cover_bottom_notebook_artifact(self):
        try:
            if not self.bottom_frame:
                return
            if self._bottom_notebook_bottom_cover is None or not self._bottom_notebook_bottom_cover.winfo_exists():
                self._bottom_notebook_bottom_cover = ctk.CTkFrame(self.bottom_frame, fg_color=self._bottom_bg, corner_radius=0, border_width=0, height=2)
            if self._bottom_notebook_right_cover is None or not self._bottom_notebook_right_cover.winfo_exists():
                self._bottom_notebook_right_cover = ctk.CTkFrame(self.bottom_frame, fg_color=self._bottom_bg, corner_radius=0, border_width=0, width=4)
            self._bottom_notebook_bottom_cover.place(relx=0, rely=1.0, relwidth=1.0, y=0, anchor="sw")
            self._bottom_notebook_right_cover.place(relx=1.0, rely=0, relheight=1.0, x=0, anchor="ne")
            self._bottom_notebook_bottom_cover.lift()
            self._bottom_notebook_right_cover.lift()
        except Exception:
            return
    
    def register_panel(self, panel_id: str, panel: Panel):
        """Panel kaydeder"""
        self.panels[panel_id] = panel

        container = panel.widget
        self.panel_containers[panel_id] = container

        if panel.position == "bottom":
            if not panel.visible:
                try:
                    if self.bottom_notebook:
                        self.bottom_notebook.hide(container)
                except Exception:
                    pass
            return

        try:
            container.pack_forget()
        except Exception:
            pass

        if panel.visible:
            self.show_panel(panel_id)

    def _init_textbox(self, textbox: ctk.CTkTextbox, panel_id: str):
        try:
            placeholder = self._placeholders.get(panel_id, "")
            if not placeholder:
                return
            textbox.configure(state="normal")
            textbox.delete("1.0", tk.END)
            textbox.insert(tk.END, placeholder)
            textbox.configure(state="disabled")
            if panel_id in self._tab_counts:
                self._set_tab_count(panel_id, 0)
        except Exception:
            return

    def _clear_placeholder_if_needed(self, textbox: ctk.CTkTextbox, panel_id: str):
        try:
            placeholder = (self._placeholders.get(panel_id) or "").strip()
            if not placeholder:
                return
            current = textbox.get("1.0", "end-1c").strip()
            if current == placeholder:
                textbox.delete("1.0", tk.END)
        except Exception:
            return
    
    def toggle_panel(self, panel_id: str):
        """Panel'i göster/gizle"""
        if panel_id not in self.panels:
            return
        
        panel = self.panels[panel_id]
        container = self.panel_containers[panel_id]

        if panel.position == "bottom":
            if self.bottom_notebook:
                try:
                    self.bottom_notebook.select(container)
                    panel.visible = True
                    self.active_panel = panel_id
                except Exception:
                    pass
            return
        
        if panel.visible:
            # Panel'i gizle
            container.pack_forget()
            panel.visible = False
        else:
            # Panel'i göster
            self.show_panel(panel_id)
    
    def show_panel(self, panel_id: str):
        """Panel'i göster"""
        if panel_id not in self.panels:
            return
        
        panel = self.panels[panel_id]
        container = self.panel_containers[panel_id]
        if panel.position == "bottom":
            try:
                if self.bottom_notebook:
                    self.bottom_notebook.select(container)
            except Exception:
                pass
            panel.visible = True
            self.active_panel = panel_id
            return
        try:
            if panel.position == "bottom":
                container.configure(height=240)
                container.pack_propagate(False)
            elif panel.position in ("left", "right"):
                container.configure(width=280)
                container.pack_propagate(False)
        except Exception:
            pass
        
        # Pozisyona göre yerleştir
        if panel.position == "bottom":
            container.pack(side="bottom", fill="x", padx=5, pady=5)
        elif panel.position == "left":
            container.pack(side="left", fill="y", padx=5, pady=5)
        elif panel.position == "right":
            container.pack(side="right", fill="y", padx=5, pady=5)
        
        panel.visible = True
        self.active_panel = panel_id
    
    def hide_panel(self, panel_id: str):
        """Panel'i gizle"""
        if panel_id not in self.panels:
            return
        
        panel = self.panels[panel_id]
        container = self.panel_containers[panel_id]
        if panel.position == "bottom":
            try:
                if self.bottom_notebook:
                    self.bottom_notebook.hide(container)
                panel.visible = False
            except Exception:
                pass
            return
        container.pack_forget()
        self.panels[panel_id].visible = False
    
    def is_panel_visible(self, widget_or_id) -> bool:
        """Panel'in görünür olup olmadığını kontrol eder. Widget veya panel_id kabul eder."""
        if isinstance(widget_or_id, str):
            panel = self.panels.get(widget_or_id)
            return panel.visible if panel else False
        # Widget verilmişse, eşleşen paneli bul
        for panel in self.panels.values():
            if panel.widget is widget_or_id:
                return panel.visible
        return False
    
    def get_panel(self, panel_id: str) -> Optional[Panel]:
        """Panel'i döndürür"""
        return self.panels.get(panel_id)
    
    def get_visible_panels(self) -> Dict[str, Panel]:
        """Görünür panelleri döndürür"""
        return {pid: panel for pid, panel in self.panels.items() if panel.visible}
    
    def hide_all_panels(self):
        """Tüm panelleri gizler"""
        for panel_id in self.panels:
            self.hide_panel(panel_id)
    
    def show_only_panel(self, panel_id: str):
        """Sadece belirtilen paneli gösterir"""
        self.hide_all_panels()
        self.show_panel(panel_id)
    
    def clear_output(self):
        """Output panelini temizler"""
        output_panel = self.get_panel("output")
        if output_panel:
            # Output panelindeki textbox'ı bul ve temizle
            for widget in output_panel.widget.winfo_children():
                if isinstance(widget, ctk.CTkTextbox):
                    self._init_textbox(widget, "output")
                    break
        self._set_tab_count("output", 0)

    def clear_runtime_problems(self):
        try:
            self._problem_buckets["runtime"] = []
        except Exception:
            pass
        self._render_problems()

    def get_problems_for_ai(self, max_items: int = 20) -> str:
        try:
            diagnostics = list(self._problem_buckets.get("diagnostics") or [])
        except Exception:
            diagnostics = []
        try:
            runtime = list(self._problem_buckets.get("runtime") or [])
        except Exception:
            runtime = []

        items = diagnostics + runtime
        if not items:
            return ""

        try:
            max_n = max(1, int(max_items))
        except Exception:
            max_n = 20

        def fmt(e: dict) -> str:
            sev = (e.get("severity") or "ERROR").strip()
            msg = (e.get("message") or "").strip()
            src = (e.get("source") or "").strip()
            fp = (e.get("file") or "").strip()
            ln = e.get("line") or 0
            loc = ""
            if fp:
                loc = f"{fp}:{ln}" if ln else fp
            parts = [sev]
            if src:
                parts.append(f"[{src}]")
            if loc:
                parts.append(loc)
            head = " ".join(parts)
            if msg:
                return f"- {head} — {msg}"
            return f"- {head}"

        lines = [fmt(e) for e in items[:max_n]]
        total = len(items)
        if total > max_n:
            lines.append(f"- ... and {total - max_n} more")

        return "\n".join(lines)
    
    def add_problem(self, severity: str, message: str, file: str = "", line: int = 0, source: str = "runtime"):
        """Problem paneline hata ekler"""
        entry = {"severity": severity, "message": message, "file": file, "line": line, "source": source}
        bucket = "runtime"
        if source == "diagnostics":
            bucket = "diagnostics"
        try:
            self._problem_buckets.setdefault(bucket, []).append(entry)
        except Exception:
            self._problem_buckets[bucket] = [entry]
        self._render_problems()
    
    def remove_problems_for_file(self, file_path: str):
        """Belirli bir dosyaya ait tüm problems'ı kaldırır"""
        if not file_path:
            return
        
        # Dosya yolunu normalize et
        try:
            normalized_path = os.path.abspath(file_path)
        except Exception:
            normalized_path = file_path
        
        # Her bucket'tan matching problems'ı sil
        for bucket_name in ["diagnostics", "runtime"]:
            if bucket_name in self._problem_buckets:
                try:
                    original_count = len(self._problem_buckets[bucket_name])
                    # Sadece dosya yolu eşleşmeyen problems'ı tut
                    self._problem_buckets[bucket_name] = [
                        p for p in self._problem_buckets[bucket_name]
                        if not self._paths_match(p.get("file", ""), normalized_path)
                    ]
                    removed_count = original_count - len(self._problem_buckets[bucket_name])
                    if removed_count > 0:
                        logging.debug(f"Removed {removed_count} problems for file: {file_path}")
                except Exception as e:
                    logging.error(f"Error removing problems for file {file_path}: {e}")
        
        self._render_problems()
    
    def remove_problems_for_directory(self, dir_path: str):
        """Belirli bir klasör içindeki dosyalara ait tüm problems'ı kaldırır"""
        if not dir_path:
            return
        
        # Klasör yolunu normalize et
        try:
            normalized_dir = os.path.abspath(dir_path).rstrip(os.sep)
        except Exception:
            normalized_dir = dir_path.rstrip(os.sep)
        
        # Her bucket'tan matching problems'ı sil
        for bucket_name in ["diagnostics", "runtime"]:
            if bucket_name in self._problem_buckets:
                try:
                    original_count = len(self._problem_buckets[bucket_name])
                    # Klasör dışındaki problems'ı tut
                    self._problem_buckets[bucket_name] = [
                        p for p in self._problem_buckets[bucket_name]
                        if not self._is_problem_in_directory(p.get("file", ""), normalized_dir)
                    ]
                    removed_count = original_count - len(self._problem_buckets[bucket_name])
                    if removed_count > 0:
                        logging.debug(f"Removed {removed_count} problems for directory: {dir_path}")
                except Exception as e:
                    logging.error(f"Error removing problems for directory {dir_path}: {e}")
        
        self._render_problems()
    
    def _is_problem_in_directory(self, problem_file: str, dir_path: str) -> bool:
        """Problem dosyasının belirtilen klasör içinde olup olmadığını kontrol et"""
        if not problem_file or not dir_path:
            return False
        try:
            prob_abs = os.path.abspath(problem_file)
            dir_abs = os.path.abspath(dir_path).rstrip(os.sep)
            # Dosya klasör içinde veya klasör kendisi ise True döndür
            return prob_abs.lower().startswith(dir_abs.lower() + os.sep) or prob_abs.lower() == dir_abs.lower()
        except Exception:
            return False
    
    def _paths_match(self, problem_file: str, deleted_path: str) -> bool:
        """İki dosya yolunun aynı dosyaya işaret edip etmediğini kontrol et"""
        if not problem_file or not deleted_path:
            return False
        try:
            prob_abs = os.path.abspath(problem_file)
            del_abs = os.path.abspath(deleted_path)
            return prob_abs.lower() == del_abs.lower()
        except Exception:
            return problem_file.lower() == deleted_path.lower()
    
    def clear_problems(self):
        """Tüm problems'ları tamamen temizler"""
        try:
            # Bucket'ları sıfırla
            self._problem_buckets = {"diagnostics": [], "runtime": []}
            
            # UI state'i sıfırla
            self._problem_line_map = []
            self._problem_buttons = []
            self._problem_selected_entry = None
            
            # Textbox'ı direkt temizle
            if self._problems_textbox:
                try:
                    self._problems_textbox.configure(state="normal")
                    # Inner widget'ı temizle
                    if self._problems_inner:
                        try:
                            self._problems_inner.delete("1.0", tk.END)
                        except Exception:
                            pass
                    # Textbox'ı da temizle
                    self._problems_textbox.delete("1.0", tk.END)
                    # Placeholder göster
                    self._problems_textbox.insert(tk.END, self._placeholders.get("problems", "No problems.\n"))
                    self._problems_textbox.configure(state="disabled")
                except Exception as e:
                    logging.error(f"Error clearing textbox: {e}")
            
            # Tab count'u sıfırla
            self._set_tab_count("problems", 0)
            
            logging.debug("Cleared all problems completely")
        except Exception as e:
            logging.error(f"Error clearing problems: {e}")
    
    def add_output(self, text: str):
        """Output paneline metin ekler"""
        if threading.current_thread() is not threading.main_thread():
            self._ui_queue.put(("output", text))
            return

        self._add_output_now(text)

    def _add_output_now(self, text: str):
        """Output paneline UI thread üzerinden metin ekler"""
        output_panel = self.get_panel("output")
        if output_panel:
            for widget in output_panel.widget.winfo_children():
                if isinstance(widget, ctk.CTkTextbox):
                    widget.configure(state="normal")
                    self._clear_placeholder_if_needed(widget, "output")
                    widget.insert(tk.END, text + "\n")
                    widget.see(tk.END)
                    widget.configure(state="disabled")
                    try:
                        self._set_tab_count("output", self._tab_counts.get("output", 0) + 1)
                    except Exception:
                        self._set_tab_count("output", 1)
                    break
    
    def add_debug_message(self, message: str, level: str = "INFO"):
        """Debug console'a mesaj ekler"""
        if threading.current_thread() is not threading.main_thread():
            self._ui_queue.put(("debug", message, level))
            return

        self._add_debug_message_now(message, level)

    def _add_debug_message_now(self, message: str, level: str = "INFO"):
        """Debug console'a UI thread üzerinden mesaj ekler"""
        debug_panel = self.get_panel("debug")
        if debug_panel:
            for widget in debug_panel.widget.winfo_children():
                if isinstance(widget, ctk.CTkTextbox):
                    widget.configure(state="normal")
                    self._clear_placeholder_if_needed(widget, "debug")
                    widget.insert(tk.END, f"[{level}] {message}\n")
                    widget.see(tk.END)
                    widget.configure(state="disabled")
                    try:
                        self._set_tab_count("debug", self._tab_counts.get("debug", 0) + 1)
                    except Exception:
                        self._set_tab_count("debug", 1)
                    break

    def _schedule_ui_queue_poll(self):
        if self._shutdown_requested:
            return
        try:
            self._ui_poll_after_id = self.main_window.after(50, self._process_ui_queue)
        except Exception:
            self._ui_poll_after_id = None

    def _process_ui_queue(self):
        self._ui_poll_after_id = None
        if self._shutdown_requested:
            return

        try:
            while True:
                item = self._ui_queue.get_nowait()
                action = item[0]
                if action == "output":
                    _, text = item
                    self._add_output_now(text)
                elif action == "debug":
                    _, message, level = item
                    self._add_debug_message_now(message, level)
        except queue.Empty:
            pass
        finally:
            self._schedule_ui_queue_poll()

    def shutdown(self):
        """Cancel panel queue polling during application shutdown."""
        self._shutdown_requested = True
        after_id = self._ui_poll_after_id
        self._ui_poll_after_id = None
        if after_id is not None:
            try:
                self.main_window.after_cancel(after_id)
            except Exception:
                pass
    
    def update_tab_counts(self):
        """Update all tab counts - called after AI response"""
        try:
            # Update problems count if diagnostics exist
            if hasattr(self.main_window, '_diagnostic_results'):
                problems_count = len(self.main_window._diagnostic_results)
                self._set_tab_count("problems", problems_count)
        except Exception as e:
            logging.error(f"Error updating tab counts: {e}")
    
    def _show_output_context_menu(self, event):
        """Show context menu for output panel"""
        import tkinter as tk
        
        # Get the widget that triggered the event
        widget = event.widget
        if hasattr(widget, 'tag_ranges') and widget.tag_ranges("sel"):
            # Text is selected, show copy option
            context_menu = tk.Menu(self.main_window, tearoff=0)
            context_menu.add_command(label="Copy", command=lambda: self._copy_selected_text(widget))
            context_menu.add_separator()
            context_menu.add_command(label="Clear", command=self.clear_output)
        else:
            # No text selected, only show clear
            context_menu = tk.Menu(self.main_window, tearoff=0)
            context_menu.add_command(label="Clear", command=self.clear_output)
        
        try:
            context_menu.tk_popup(event.x_root, event.y_root)
        finally:
            context_menu.grab_release()
    
    def clear_debug(self):
        """Debug console'u temizler"""
        debug_panel = self.get_panel("debug")
        if debug_panel:
            # Debug console'daki textbox'ı bul ve temizle
            for widget in debug_panel.widget.winfo_children():
                if isinstance(widget, ctk.CTkTextbox):
                    self._init_textbox(widget, "debug")
                    break
    
    def _show_debug_context_menu(self, event):
        """Show context menu for debug console"""
        import tkinter as tk
        
        # Get the widget that triggered the event
        widget = event.widget
        if hasattr(widget, 'tag_ranges') and widget.tag_ranges("sel"):
            # Text is selected, show copy option
            context_menu = tk.Menu(self.main_window, tearoff=0)
            context_menu.add_command(label="Copy", command=lambda: self._copy_selected_text(widget))
            context_menu.add_separator()
            context_menu.add_command(label="Clear", command=self.clear_debug)
        else:
            # No text selected, only show clear
            context_menu = tk.Menu(self.main_window, tearoff=0)
            context_menu.add_command(label="Clear", command=self.clear_debug)
        
        try:
            context_menu.tk_popup(event.x_root, event.y_root)
        finally:
            context_menu.grab_release()
    
    def _copy_selected_text(self, widget):
        """Copy selected text from a widget"""
        try:
            if hasattr(widget, 'tag_ranges') and widget.tag_ranges("sel"):
                # Get selected text
                try:
                    selected_text = widget.get(tk.SEL_FIRST, tk.SEL_LAST)
                    # Copy to clipboard
                    widget.clipboard_clear()
                    widget.clipboard_append(selected_text)
                except Exception:
                    # Try alternative method for CTkTextbox
                    try:
                        widget.event_generate("<<Copy>>")
                    except Exception:
                        pass
        except Exception:
            pass
