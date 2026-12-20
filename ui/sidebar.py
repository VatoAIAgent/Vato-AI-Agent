import tkinter as tk
from tkinter import ttk, messagebox, filedialog
import customtkinter as ctk
import logging
import os
import subprocess
import threading
import sys
from typing import Optional
from collections.abc import Callable
from core.settings_manager import settings_manager
from ui.themed_toplevel import ThemedToplevel
from subprocess import CREATE_NO_WINDOW

# Windows: Hide console window for subprocess
if sys.platform == "win32":
    _SUBPROCESS_FLAGS = CREATE_NO_WINDOW
else:
    _SUBPROCESS_FLAGS = 0

class Sidebar(ctk.CTkFrame):
    def __init__(self, parent, file_manager, on_file_select: Optional[Callable[[str], None]] = None, on_item_deleted=None, on_open_folder=None, on_refresh=None, **kwargs):
        super().__init__(parent, **kwargs)
        self.file_manager = file_manager
        self.on_file_select = on_file_select
        self.on_item_deleted = on_item_deleted
        self.on_open_folder = on_open_folder
        self.on_refresh = on_refresh
        self._loaded_nodes = set()
        self._ignored_names = {'.git', '__pycache__', '.venv', '.idea', '.vscode', '.trae', 'node_modules', 'venv', 'env'}
        self._dummy_node_value = '__sidebar_dummy__'
        self._popup_bg = "#1e1e1e"
        self._popup_fg = "#d4d4d4"
        self._popup_active_bg = "#3498db"
        self._popup_active_fg = "#ffffff"
        self._dialog_hover_bg = "#333333"
        self._dialog_muted_fg = "#cccccc"
        self._dialog_primary_bg = "#10a37f"
        self._dialog_primary_hover_bg = "#0e8a6b"
        
        self.setup_ui()
        self.refresh()

    def setup_ui(self):
        # Header with buttons
        self.header_frame = ctk.CTkFrame(self)
        self.header_frame.pack(fill="x", padx=5, pady=(5, 0))
        self.header_frame.grid_columnconfigure(0, weight=1)
        
        self.header = ctk.CTkLabel(self.header_frame, text="Explorer", font=("Arial", 14, "bold"))
        self.header.grid(row=0, column=0, sticky="w", padx=10, pady=5)
        
        # File management buttons
        self.new_file_btn = ctk.CTkButton(self.header_frame, text="File", width=35, height=20, fg_color="transparent", hover_color="#333333", command=self.new_file, font=ctk.CTkFont(size=9))
        setattr(self.new_file_btn, "tooltip_text", "New File")
        self.new_file_btn.grid(row=0, column=1, padx=(15, 2))
        
        self.new_folder_btn = ctk.CTkButton(self.header_frame, text="Folder", width=45, height=20, fg_color="transparent", hover_color="#333333", command=self.new_folder, font=ctk.CTkFont(size=9))
        setattr(self.new_folder_btn, "tooltip_text", "New Folder")
        self.new_folder_btn.grid(row=0, column=2, padx=2)
        
        # Refresh button with optional callback
        def on_refresh_click():
            self.refresh()
            if self.on_refresh:
                try:
                    self.on_refresh()
                except Exception:
                    pass
        
        self.refresh_btn = ctk.CTkButton(self.header_frame, text="Refresh", width=50, height=20, fg_color="transparent", hover_color="#333333", command=on_refresh_click, font=ctk.CTkFont(size=9))
        self.refresh_btn.grid(row=0, column=3, padx=2)

        # Treeview for files
        self.tree_frame = ctk.CTkFrame(self, fg_color="#1e1e1e")
        self.tree_frame.pack(fill="both", expand=True, padx=5, pady=5)
        self.tree_frame.grid_rowconfigure(0, weight=1)
        self.tree_frame.grid_columnconfigure(0, weight=1)
        self.tree_frame.grid_columnconfigure(1, weight=0, minsize=16)

        # Style for Treeview
        style = ttk.Style()
        style.theme_use("default")
        style.configure("Treeview", 
                        background="#1e1e1e", 
                        foreground="#d4d4d4", 
                        rowheight=25, 
                        fieldbackground="#1e1e1e",
                        borderwidth=0)
        style.map("Treeview", 
                  background=[('selected', '#37373d')],
                  foreground=[('selected', '#ffffff')])
        
        self.tree = ttk.Treeview(self.tree_frame, selectmode="browse", show="tree")
        self.tree.grid(row=0, column=0, sticky="nsew")

        # Configure hover tag after tree is created
        self.tree.tag_configure("hover", background="#333333", foreground="#ffffff")

        self.scrollbar = ctk.CTkScrollbar(self.tree_frame, width=16, command=self.tree.yview)
        self.scrollbar.grid(row=0, column=1, sticky="ns")
        self.tree.configure(yscrollcommand=self.scrollbar.set)

        self.no_project_overlay = ctk.CTkFrame(self.tree_frame, fg_color="#1e1e1e")
        
        # Click anywhere on the overlay to open folder (if project is empty)
        def _on_overlay_click(event):
            if self.on_open_folder:
                self.on_open_folder()
            return "break"
        
        self.no_project_overlay.bind("<Button-1>", _on_overlay_click)
        
        self.open_folder_overlay_btn = ctk.CTkButton(
            self.no_project_overlay,
            text="Open Folder",
            width=100,
            fg_color="transparent",
            hover_color="#333333",
            command=self.on_open_folder if self.on_open_folder else self.refresh
        )
        # Butonu ortala (place ile relx/rely kullanarak)
        self.open_folder_overlay_btn.place(relx=0.5, rely=0.5, anchor="center")
        
        self.no_project_overlay.place_forget()

        # Event bindings
        self.tree.bind("<<TreeviewSelect>>", self._on_select)
        self.tree.bind("<ButtonRelease-1>", self._on_select)
        self.tree.bind("<<TreeviewOpen>>", self._on_tree_open)
        self.tree.bind("<Double-1>", self._on_double_click)
        self.tree.bind("<Button-3>", self._on_right_click)  # Right click
        
        # Hover effects
        self.tree.bind("<Motion>", self._on_hover)
        self.tree.bind("<Leave>", self._on_leave)
        
        # Context menu
        self.popup_menu = tk.Menu(self, tearoff=0)
        self._apply_popup_theme(self.popup_menu)
        self.popup_menu.add_command(label="📝 Open", command=self._open_selected)
        self.popup_menu.add_command(label="📝 Open in Editor", command=self._open_in_editor)
        self.popup_menu.add_separator()
        self.popup_menu.add_command(label="📄 New File", command=self._new_file_in_selected)
        self.popup_menu.add_command(label="📁 New Folder", command=self._new_folder_in_selected)
        self.popup_menu.add_separator()
        self.popup_menu.add_command(label="✏️ Rename", command=self._rename_selected)
        self.popup_menu.add_command(label="🗑️ Delete", command=self._delete_selected)
        self.popup_menu.add_separator()
        self.popup_menu.add_command(label="🚀 Run", command=self._run_selected)
        self.popup_menu.add_command(label="📋 Copy Path", command=self._copy_path_selected)
        
        self.selected_path: Optional[str] = None

    def _apply_popup_theme(self, menu: tk.Menu):
        try:
            menu.configure(
                background=self._popup_bg,
                foreground=self._popup_fg,
                activebackground=self._popup_active_bg,
                activeforeground=self._popup_active_fg,
                borderwidth=0,
                relief="flat",
            )
        except Exception:
            pass

    def _ask_text_value(
        self,
        title: str,
        prompt: str,
        *,
        confirm_text: str,
        initial_value: str = "",
        placeholder_text: str = "",
    ) -> Optional[str]:
        result: dict[str, Optional[str]] = {"value": None}
        host = self.winfo_toplevel()
        dialog = ThemedToplevel(
            host,
            title=title,
            width=420,
            height=180,
            accent_color=self._popup_active_bg,
            bg_color=self._popup_bg,
            text_color=self._popup_active_fg,
            resizable=(False, False),
        )
        dialog.bind("<Escape>", lambda _event: close_dialog())

        frame = ctk.CTkFrame(dialog.content_frame)
        frame.pack(fill="both", expand=True, padx=14, pady=14)

        label = ctk.CTkLabel(
            frame,
            text=prompt,
            anchor="w",
            justify="left",
            text_color=self._popup_fg,
        )
        label.pack(fill="x", pady=(0, 6))

        entry = ctk.CTkEntry(frame, placeholder_text=placeholder_text or prompt)
        entry.pack(fill="x", pady=(0, 6))
        if initial_value:
            entry.insert(0, initial_value)

        error_label = ctk.CTkLabel(frame, text="", anchor="w", text_color="#f87171")
        error_label.pack(fill="x", pady=(0, 12))

        button_frame = ctk.CTkFrame(frame, fg_color="transparent")
        button_frame.pack(fill="x")

        def close_dialog():
            try:
                dialog.destroy()
            except Exception:
                pass

        def confirm():
            value = entry.get().strip()
            if not value:
                error_label.configure(text="This field cannot be empty.")
                return
            result["value"] = value
            close_dialog()

        dialog.protocol("WM_DELETE_WINDOW", close_dialog)
        entry.bind("<Return>", lambda _event: confirm())
        entry.bind("<KP_Enter>", lambda _event: confirm())

        confirm_btn = ctk.CTkButton(
            button_frame,
            text=confirm_text,
            width=96,
            height=32,
            fg_color=self._dialog_primary_bg,
            hover_color=self._dialog_primary_hover_bg,
            text_color="#ffffff",
            command=confirm,
        )
        confirm_btn.pack(side="right")

        cancel_btn = ctk.CTkButton(
            button_frame,
            text="Cancel",
            width=96,
            height=32,
            fg_color="transparent",
            hover_color=self._dialog_hover_bg,
            text_color=self._dialog_muted_fg,
            command=close_dialog,
        )
        cancel_btn.pack(side="right", padx=(8, 0))

        dialog.show_modal(host)
        try:
            dialog.grab_set()
        except Exception:
            pass

        entry.focus_set()
        if initial_value:
            try:
                entry.select_range(0, "end")
                entry.icursor("end")
            except Exception:
                pass

        try:
            dialog.wait_window()
        except Exception:
            pass
        return result["value"]

    def refresh(self):
        """Dosya ağacını yeniler."""
        self._loaded_nodes.clear()
        for i in self.tree.get_children():
            self.tree.delete(i)
        
        # Eğer proje yoksa: label eskisi gibi üstte kalsın, buton ortada olsun
        if not self.file_manager.root_path:
            self.tree.insert("", "end", text="No project opened", values=(None,))
            # Overlay'i tüm tree_frame'i kaplayacak şekilde genişlet
            self.no_project_overlay.place(x=0, y=0, relwidth=1, relheight=1)
            return

        self.no_project_overlay.place_forget()
        
        root_node = self.tree.insert("", "end", text=os.path.basename(self.file_manager.root_path), values=(self.file_manager.root_path,), open=True)
        self._populate_tree(root_node, self.file_manager.root_path, force=True)

    def _should_ignore_name(self, name):
        if not name:
            return True
        return name.startswith('.') or name in self._ignored_names

    def _iter_visible_entries(self, path):
        entries = []
        try:
            with os.scandir(path) as iterator:
                for entry in iterator:
                    if self._should_ignore_name(entry.name):
                        continue
                    is_dir = entry.is_dir(follow_symlinks=False)
                    entries.append((not is_dir, entry.name.lower(), entry.name, entry.path, is_dir))
        except Exception:
            return []

        entries.sort()
        return entries

    def _directory_has_visible_children(self, path):
        try:
            with os.scandir(path) as iterator:
                for entry in iterator:
                    if self._should_ignore_name(entry.name):
                        continue
                    return True
        except Exception:
            return False
        return False

    def _populate_tree(self, parent_node, path, force=False):
        if not force and parent_node in self._loaded_nodes:
            return

        for child in self.tree.get_children(parent_node):
            self.tree.delete(child)

        for _sort_key, _name_lower, item_name, item_path, is_dir in self._iter_visible_entries(path):
            node = self.tree.insert(parent_node, "end", text=item_name, values=(item_path,))
            if is_dir and self._directory_has_visible_children(item_path):
                self.tree.insert(node, "end", text="", values=(self._dummy_node_value,))

        self._loaded_nodes.add(parent_node)

    def _on_tree_open(self, event):
        selection = self.tree.focus() or (self.tree.selection()[0] if self.tree.selection() else None)
        if not selection:
            return

        values = self.tree.item(selection, "values")
        if not values:
            return

        target_path = values[0]
        if not target_path or target_path == self._dummy_node_value or not os.path.isdir(target_path):
            return

        self._populate_tree(selection, target_path)

    def _on_select(self, event):
        selection = self.tree.selection()
        if not selection:
            return
            
        selected_item = selection[0]
        values = self.tree.item(selected_item, "values")
        if not values:
            return

        selected_path = values[0]
        if not isinstance(selected_path, str):
            logging.warning(f"[EXPLORER] Non-string path in values: {values}")
            return
        self.selected_path = selected_path

        if os.path.isfile(selected_path) and self.on_file_select:
            logging.debug(f"[EXPLORER] Opening file via select: {selected_path}")
            self.on_file_select(selected_path)
        elif not os.path.isfile(selected_path):
            logging.debug(f"[EXPLORER] Selected path is not a file: {selected_path}")
    
    def _on_double_click(self, event):
        """Çift tıklandığında dosyayı aç veya klasörü genişlet"""
        if self.selected_path:
            if os.path.isfile(self.selected_path):
                self._open_in_editor()
    
    def _on_right_click(self, event):
        """Sağ tık menüsünü göster"""
        # Seçili öğeyi bul
        item = self.tree.identify_row(event.y)
        if item:
            self.tree.selection_set(item)
            values = self.tree.item(item, "values")
            if values:
                self.selected_path = values[0]
                
                # Menüyü göster
                try:
                    self.popup_menu.tk_popup(event.x_root, event.y_root)
                finally:
                    try:
                        self.popup_menu.grab_release()
                    except Exception:
                        pass
    
    def new_file(self):
        """Yeni dosya oluştur"""
        if not self.file_manager.root_path:
            messagebox.showwarning("Warning", "Select a project folder first.")
            return
        
        file_path = filedialog.asksaveasfilename(
            title="New File",
            initialdir=self.file_manager.root_path,
            defaultextension=".py",
            filetypes=[
                ("Python Files", "*.py"),
                ("HTML Files", "*.html"),
                ("CSS Files", "*.css"),
                ("JavaScript Files", "*.js"),
                ("Text Files", "*.txt"),
                ("All Files", "*.*")
            ]
        )
        
        if file_path:
            try:
                with open(file_path, 'w', encoding='utf-8') as f:
                    f.write("")
                self.refresh()
                workspace_root = getattr(self.file_manager, 'root_path', None)
                _display = (os.path.relpath(file_path, workspace_root).replace(os.sep, '/') if workspace_root else os.path.basename(file_path))
                messagebox.showinfo("Success", f"File created: {_display}")
            except Exception as e:
                messagebox.showerror("Error", f"Failed to create file: {e}")
    
    def new_folder(self):
        """Yeni klasör oluştur"""
        if not self.file_manager.root_path:
            messagebox.showwarning("Warning", "Select a project folder first.")
            return
        
        folder_name = self._ask_text_value(
            "New Folder",
            "Folder name",
            confirm_text="Create",
            placeholder_text="my-folder",
        )
        if folder_name:
            folder_path = os.path.join(self.file_manager.root_path, folder_name)
            try:
                os.makedirs(folder_path, exist_ok=False)
                self.refresh()
                messagebox.showinfo("Success", f"Folder created: {folder_name}")
            except Exception as e:
                messagebox.showerror("Error", f"Failed to create folder: {e}")
    
    def _open_selected(self):
        """Seçili dosyayı sistemde aç"""
        if self.selected_path and os.path.isfile(self.selected_path):
            try:
                if os.name == 'nt':  # Windows
                    os.startfile(self.selected_path)
                else:  # macOS/Linux
                    subprocess.run(['open' if os.name == 'darwin' else 'xdg-open', self.selected_path])
            except Exception as e:
                messagebox.showerror("Error", f"Failed to open file: {e}")
    
    def _open_in_editor(self):
        """Seçili dosyayı editörde aç"""
        if self.selected_path and os.path.isfile(self.selected_path) and self.on_file_select:
            self.on_file_select(self.selected_path)
    
    def _new_file_in_selected(self):
        """Seçili klasörde yeni dosya oluştur"""
        if self.selected_path and os.path.isdir(self.selected_path):
            selected_path = self.selected_path
            if not selected_path:
                return
            file_name = self._ask_text_value(
                "New File",
                "File name",
                confirm_text="Create",
                placeholder_text="example.py",
            )
            if file_name:
                file_path = os.path.join(selected_path, file_name)
                try:
                    with open(file_path, 'w', encoding='utf-8') as f:
                        f.write("")
                    self.refresh()
                    messagebox.showinfo("Success", f"File created: {file_name}")
                except Exception as e:
                    messagebox.showerror("Error", f"Failed to create file: {e}")
    
    def _new_folder_in_selected(self):
        """Seçili klasörde yeni klasör oluştur"""
        if self.selected_path and os.path.isdir(self.selected_path):
            selected_path = self.selected_path
            if not selected_path:
                return
            folder_name = self._ask_text_value(
                "New Folder",
                "Folder name",
                confirm_text="Create",
                placeholder_text="my-folder",
            )
            if folder_name:
                folder_path = os.path.join(selected_path, folder_name)
                try:
                    os.makedirs(folder_path, exist_ok=False)
                    self.refresh()
                    messagebox.showinfo("Success", f"Folder created: {folder_name}")
                except Exception as e:
                    messagebox.showerror("Error", f"Failed to create folder: {e}")
    
    def _rename_selected(self):
        """Seçili öğeyi yeniden adlandır"""
        if not self.selected_path:
            return
        
        selected_path = self.selected_path
        if not selected_path:
            return
        old_name = os.path.basename(selected_path)
        new_name = self._ask_text_value(
            "Rename",
            "New name",
            confirm_text="Rename",
            initial_value=old_name,
        )
        
        if new_name and new_name != old_name:
            new_path = os.path.join(os.path.dirname(selected_path), new_name)
            try:
                os.rename(selected_path, new_path)
                self.refresh()
                messagebox.showinfo("Success", f"Renamed: {new_name}")
            except Exception as e:
                messagebox.showerror("Error", f"Failed to rename: {e}")
    
    def _delete_selected(self):
        """Seçili öğeyi sil"""
        if not self.selected_path:
            return
        
        selected_path = self.selected_path
        if not selected_path:
            return
        is_dir = os.path.isdir(selected_path)
        item_type = "folder" if is_dir else "file"
        workspace_root = getattr(self.file_manager, 'root_path', None)
        item_name = (os.path.relpath(selected_path, workspace_root).replace(os.sep, '/') if workspace_root else os.path.basename(selected_path))
        
        if messagebox.askyesno("Confirm Delete", f"Are you sure you want to delete the {item_type} '{item_name}'?"):
            try:
                if is_dir:
                    import shutil
                    shutil.rmtree(selected_path)
                else:
                    os.remove(selected_path)
                
                if self.on_item_deleted:
                    self.on_item_deleted(selected_path, is_directory=is_dir)

                self.refresh()
                messagebox.showinfo("Success", f"Deleted: {item_name}")
            except Exception as e:
                messagebox.showerror("Error", f"Failed to delete: {e}")
    
    def _run_selected(self):
        """Seçili dosyayı arka planda çalıştır (UI donmaz)"""
        selected_path = self.selected_path
        if not selected_path or not os.path.isfile(selected_path):
            return
        
        file_ext = os.path.splitext(selected_path)[1].lower()
        
        def run_in_thread():
            try:
                if file_ext == '.py':
                    # Aktif Python interpreter'ını tespit et
                    python_cmd = self._get_python_command()
                    
                    if os.name == 'nt':  # Windows
                        file_dir = os.path.dirname(selected_path)
                        file_path = selected_path

                        process = subprocess.Popen(
                            [python_cmd, file_path],
                            cwd=file_dir,
                            stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE,
                            text=True,
                            creationflags=_SUBPROCESS_FLAGS
                        )

                        def monitor_python_process():
                            try:
                                stdout, stderr = process.communicate(timeout=1.5)
                                if process.returncode != 0:
                                    error_output = (stderr or stdout or "Unknown error").strip()
                                    self.after(0, lambda: messagebox.showerror("Python Run Error", error_output))
                            except subprocess.TimeoutExpired:
                                return
                            except Exception as monitor_error:
                                self.after(0, lambda err=monitor_error: messagebox.showerror("Python Run Error", str(err)))

                        threading.Thread(target=monitor_python_process, daemon=True).start()
                    else:
                        # Linux/Mac
                        terminal_cmd = os.environ.get('TERMINAL', 'gnome-terminal')
                        subprocess.run([
                            terminal_cmd, '--', 'bash', '-c',
                            f'cd "{os.path.dirname(selected_path)}" && {python_cmd} "{selected_path}"; read -p "Press Enter to continue..."'
                        ])
                elif file_ext in ['.html', '.htm']:
                    if os.name == 'nt':
                        os.startfile(selected_path)
                    else:
                        subprocess.run(['xdg-open', selected_path])
                elif file_ext == '.js':
                    node_cmd = settings_manager.get_setting('node_command', 'node')
                    if os.name == 'nt':
                        subprocess.run([
                            'start', 'cmd', '/k',
                            f'cd /d "{os.path.dirname(selected_path)}" && {node_cmd} "{selected_path}"'
                        ], shell=True, creationflags=_SUBPROCESS_FLAGS)
                    else:
                        subprocess.run([str(node_cmd or 'node'), selected_path], cwd=os.path.dirname(selected_path), creationflags=_SUBPROCESS_FLAGS)
                elif file_ext == '.css':
                    messagebox.showinfo("Info", "CSS files open in a browser.")
                    if os.name == 'nt':
                        os.startfile(selected_path)
                else:
                    messagebox.showinfo("Info", f"Files of type '{file_ext}' can't be run.")
            except Exception as e:
                messagebox.showerror("Error", f"Failed to run file: {e}")
        
        # Arka planda çalıştır - UI donmaz
        thread = threading.Thread(target=run_in_thread, daemon=True)
        thread.start()
    
    def _get_python_command(self):
        """Python komutunu tespit et - venv öncelikli"""
        top_level = self.winfo_toplevel()
        interpreter_getter = getattr(top_level, '_get_active_python_interpreter_path', None)
        if callable(interpreter_getter):
            try:
                python_cmd = interpreter_getter()
                if isinstance(python_cmd, str) and os.path.exists(python_cmd):
                    return python_cmd
            except Exception:
                pass

        # 1. Settings'den al
        python_cmd = str(settings_manager.get_setting('python_command', 'python') or 'python')
        
        # 2. Eğer .venv varsa onu kullan
        if self.file_manager and self.file_manager.root_path:
            venv_python = os.path.join(self.file_manager.root_path, '.venv', 'Scripts', 'python.exe')
            if os.path.exists(venv_python):
                return venv_python
            
            # Diğer venv isimlerini de kontrol et
            for venv_name in ['venv', 'env', '.env']:
                venv_python = os.path.join(self.file_manager.root_path, venv_name, 'Scripts', 'python.exe')
                if os.path.exists(venv_python):
                    return venv_python
        
        # 3. Mevcut Python interpreter'ı kullan
        import sys
        return sys.executable if os.path.exists(sys.executable) else python_cmd
    
    def _copy_path_selected(self):
        """Seçili dosyanın yolunu kopyala"""
        if self.selected_path:
            self.clipboard_clear()
            self.clipboard_append(self.selected_path)
            messagebox.showinfo("Success", "File path copied!")
    
    def _clear_hover_tags(self, item=None):
        """Clear hover tags from all items recursively"""
        if item is None:
            # Start from root items
            for root_item in self.tree.get_children():
                self._clear_hover_tags(root_item)
        else:
            # Clear tag from current item
            self.tree.item(item, tags=())
            # Recursively clear from children
            for child in self.tree.get_children(item):
                self._clear_hover_tags(child)
    
    def _on_hover(self, event):
        """Handle mouse hover over tree items"""
        # Change cursor to hand pointer
        self.tree.configure(cursor="hand2")
        
        # Clear previous hover tags
        self._clear_hover_tags()
        
        # Identify the item under the cursor
        item = self.tree.identify_row(event.y)
        if item:
            # Apply hover tag to highlight the row
            self.tree.item(item, tags=("hover",))
    
    def _on_leave(self, event):
        """Handle mouse leaving the tree"""
        # Reset cursor to default
        self.tree.configure(cursor="")
        
        # Clear all hover tags
        self._clear_hover_tags()
