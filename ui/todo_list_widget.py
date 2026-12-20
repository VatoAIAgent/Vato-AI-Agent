import customtkinter as ctk
import json
import logging
import os
from typing import Any, Dict, Optional
from datetime import datetime
from core.settings_manager import get_app_dir

class TodoListWidget(ctk.CTkFrame):
    def __init__(self, parent, **kwargs):
        super().__init__(parent, **kwargs)
        
        # Configuration
        self.todo_file = os.path.join(get_app_dir(), "todo_lists.json")
        self.is_expanded = False
        self.current_list: Optional[dict[str, Any]] = None
        self.task_widgets = []
        self._display_refresh_after_id = None
        
        # Colors
        self.bg_color = "#2b2b2b"
        self.fg_color = "#ffffff"
        self.accent_color = "#10a37f"
        self.hover_color = "#0e8a6b"
        
        # Setup the widget
        self.setup_ui()
        self.auto_load = False
        self.clear_todo_list()
        
    def setup_ui(self):
        """Setup the main UI components"""
        # Main container
        self.configure(fg_color=self.bg_color, corner_radius=8)
        
        # Header (always visible - collapsed state)
        self.header_frame = ctk.CTkFrame(self, fg_color="transparent", height=35)
        self.header_frame.pack(fill="x", padx=5, pady=2)
        self.header_frame.pack_propagate(False)
        
        # Progress label and expand button
        self.progress_label = ctk.CTkLabel(
            self.header_frame, 
            text="0/0 Tasks done", 
            font=("Arial", 10),
            text_color="#888888"
        )
        self.progress_label.pack(side="left", padx=10, pady=8)
        
        # Expand/Collapse button
        self.expand_btn = ctk.CTkButton(
            self.header_frame,
            text="▼",
            width=25,
            height=25,
            fg_color="transparent",
            hover_color="#3a3a3a",
            text_color="#888888",
            command=self.toggle_expand
        )
        self.expand_btn.pack(side="right", padx=5, pady=5)
        
        # Clickable area for header
        self.header_frame.bind("<Button-1>", lambda e: self.toggle_expand())
        self.progress_label.bind("<Button-1>", lambda e: self.toggle_expand())
        
        # Expanded content container (initially hidden)
        self.content_frame = ctk.CTkFrame(self, fg_color="#1a1a1a", corner_radius=8)
        
        # Title label for expanded view
        self.title_label = ctk.CTkLabel(
            self.content_frame,
            text="Task List",
            font=("Arial", 12, "bold"),
            text_color=self.fg_color
        )
        self.title_label.pack(fill="x", padx=10, pady=(10, 5))
        
        # Progress bar
        self.progress_bar = ctk.CTkProgressBar(self.content_frame, height=6)
        self.progress_bar.pack(fill="x", padx=10, pady=(0, 10))
        self.progress_bar.set(0)
        
        # Tasks container
        self.tasks_container = ctk.CTkScrollableFrame(
            self.content_frame,
            fg_color="transparent",
            height=200
        )
        self.tasks_container.pack(fill="both", expand=True, padx=5, pady=(0, 10))
        
    def toggle_expand(self):
        """Toggle between expanded and collapsed states"""
        self._set_expanded_state(not self.is_expanded)
            
    def load_todo_data(self):
        """Load todo data from disk if a saved file exists."""
        if not self.todo_file or not os.path.exists(self.todo_file):
            return
        try:
            if os.path.getsize(self.todo_file) == 0:
                return
            with open(self.todo_file, encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict) and "items" in data:
                self.current_list = data
                self.update_display()
        except Exception as e:
            logging.debug("Error loading todo data: %s", e)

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

    def _safe_configure(self, widget: Any, **kwargs) -> bool:
        if not self._widget_exists(widget):
            return False
        try:
            widget.configure(**kwargs)
            return True
        except Exception:
            return False

    def _set_expanded_state(self, expanded: bool) -> None:
        self.is_expanded = bool(expanded)
        self._safe_configure(self.expand_btn, text="▲" if self.is_expanded else "▼")

        try:
            if self.is_expanded:
                if self._widget_exists(self.content_frame):
                    self.content_frame.pack(fill="both", expand=True, after=self.header_frame)
                self.configure(height=250)
            else:
                if self._widget_exists(self.content_frame):
                    self.content_frame.pack_forget()
                self.configure(height=35)
        except Exception:
            pass

    def _clear_task_widgets(self) -> None:
        for widget in self.task_widgets:
            try:
                if self._widget_exists(widget):
                    widget.destroy()
            except Exception:
                pass
        self.task_widgets.clear()

    def _set_empty_state(self) -> None:
        self._safe_configure(self.progress_label, text="No tasks")
        self._safe_configure(self.title_label, text="No Active Tasks")
        if self._widget_exists(self.progress_bar):
            try:
                self.progress_bar.set(0)
            except Exception:
                pass
            
    def _cancel_pending_display_refresh(self) -> None:
        after_id = getattr(self, "_display_refresh_after_id", None)
        if after_id is None:
            return
        self._display_refresh_after_id = None
        cancel = getattr(self, "after_cancel", None)
        if callable(cancel):
            try:
                cancel(after_id)
            except Exception:
                pass

    def _render_display(self) -> None:
        if not self._widget_exists(self):
            return

        self._clear_task_widgets()
        todo_list = self.current_list if isinstance(self.current_list, dict) else None

        if not todo_list:
            self._set_empty_state()
            return

        self._safe_configure(self.title_label, text=todo_list.get('title', 'Task List'))

        items = list(todo_list.get('items', []) or [])
        completed_count = sum(1 for item in items if item.get('completed', False))
        total_count = len(items)
        progress = completed_count / total_count if total_count > 0 else 0

        self._safe_configure(self.progress_label, text=f"{completed_count}/{total_count} Tasks done")

        if self._widget_exists(self.progress_bar):
            self.progress_bar.set(progress)

        for i, item in enumerate(items):
            try:
                if not self._widget_exists(self.tasks_container):
                    break
                task_frame = self.create_task_widget(item, i, items)
                task_frame.pack(fill="x", padx=5, pady=2)
                self.task_widgets.append(task_frame)
            except Exception as e:
                print(f"Error creating task widget {i}: {e}")

    def _flush_display_refresh(self) -> None:
        self._display_refresh_after_id = None
        try:
            self._render_display()
        except Exception as e:
            print(f"Error updating todo display: {e}")
            
    def update_display(self):
        """Update the widget display with current todo data"""
        try:
            if not self._widget_exists(self):
                return

            if self._display_refresh_after_id is not None:
                return

            scheduler = getattr(self, "after_idle", None)
            if callable(scheduler):
                self._display_refresh_after_id = scheduler(self._flush_display_refresh)
            else:
                self._display_refresh_after_id = self.after(0, self._flush_display_refresh)
        except Exception as e:
            print(f"Error scheduling todo display update: {e}")
            
    def create_task_widget(self, item: Dict, index: int, items_snapshot: Optional[list[Dict[str, Any]]] = None) -> ctk.CTkFrame:
        """Create a widget for a single task"""
        task_frame = ctk.CTkFrame(self.tasks_container, fg_color="#2a2a2a", corner_radius=6)
        
        # Status icon
        status_text = "✓" if item.get('completed', False) else "○"
        status_color = self.accent_color if item.get('completed', False) else "#666666"
        
        # Check if this is the current task (first uncompleted)
        is_current = False
        current_items = items_snapshot if items_snapshot is not None else list((self.current_list or {}).get('items', []) or [])
        if not item.get('completed', False):
            # Check if this is the first uncompleted task
            for j, prev_item in enumerate(current_items):
                if j >= index:
                    break
                if not prev_item.get('completed', False):
                    is_current = False
                    break
            else:
                is_current = True
                
        if is_current:
            status_text = "◉"
            status_color = "#ffa500"  # Orange for current task
            
        status_label = ctk.CTkLabel(
            task_frame,
            text=status_text,
            font=("Arial", 12),
            text_color=status_color,
            width=20
        )
        status_label.pack(side="left", padx=(10, 5), pady=8)
        
        # Task content
        content_text = item.get('content', '')
        content_label = ctk.CTkLabel(
            task_frame,
            text=content_text,
            font=("Arial", 10),
            text_color="#cccccc" if item.get('completed', False) else self.fg_color,
            wraplength=250,
            justify="left"
        )
        content_label.pack(side="left", fill="x", expand=True, padx=(0, 10), pady=8)
        
        return task_frame
        
    def refresh_data(self):
        """Refresh the todo data"""
        self.update_display()
        
    def mark_task_completed(self, task_id: str):
        """Mark a specific task as completed"""
        if not self.current_list:
            return
            
        for item in self.current_list.get('items', []):
            if item.get('id') == task_id:
                item['completed'] = True
                item['completed_at'] = datetime.now().isoformat()
                break
                
        self.save_todo_data()
        # Cancel any pending refresh so this update is never ignored
        self._display_refresh_after_id = None
        self.update_display()
        
    def save_todo_data(self):
        """Persist current todo data to disk so it survives restarts."""
        if not self.todo_file:
            return
        try:
            if self.current_list is None:
                if os.path.exists(self.todo_file):
                    os.remove(self.todo_file)
                return
            os.makedirs(os.path.dirname(self.todo_file), exist_ok=True)
            with open(self.todo_file, "w", encoding="utf-8") as f:
                json.dump(self.current_list, f, ensure_ascii=False, indent=2)
        except Exception as e:
            logging.debug("Error saving todo data: %s", e)

    def update_todo_list_from_ai(self, title: str, tasks: list):
        """Update todo list with new data from AI"""
        try:
            from datetime import datetime
            
            # Create new todo list
            new_list = {
                "id": f"list_{int(datetime.now().timestamp() * 1000)}",
                "title": title,
                "items": [],
                "created_at": datetime.now().isoformat(),
                "is_active": True
            }
            
            # Add tasks. Her öğe str (incomplete) veya {"content", "completed"} dict olabilir.
            for i, raw_task in enumerate(tasks):
                if isinstance(raw_task, dict):
                    task_content = str(raw_task.get("content", "") or "").strip()
                    is_completed = bool(raw_task.get("completed", False))
                else:
                    task_content = str(raw_task or "").strip()
                    is_completed = False
                if not task_content:
                    continue
                task = {
                    "id": f"item_{new_list['id']}_{i}",
                    "content": task_content,
                    "completed": is_completed,
                    "created_at": datetime.now().isoformat(),
                    "completed_at": datetime.now().isoformat() if is_completed else None,
                }
                # Attach deterministic lifecycle state machine
                try:
                    from core.task_lifecycle import lifecycle_from_task_text
                    task["lifecycle"] = lifecycle_from_task_text(task_content).to_dict()
                except Exception:
                    pass
                new_list["items"].append(task)
            
            # Update current list
            self.current_list = new_list
            # 🆕 auto_load'u True yapma - eski görevlerin yüklenmesini engelle
            # self.auto_load = True  # Re-enable auto-loading when AI provides list

            # Update display
            # Cancel any pending refresh so this update is never ignored
            self._display_refresh_after_id = None
            self.update_display()
            self.save_todo_data()
            
            print(f"✅ Todo list updated from AI: {title} with {len(tasks)} tasks")
            
        except Exception as e:
            print(f"Error updating todo list from AI: {e}")

    def clear_todo_list(self):
        """Clear the current todo list and disable auto-loading"""
        try:
            self.current_list = None
            self.auto_load = False  # Disable auto-loading to prevent refresh from file
            self.update_display()
            self.save_todo_data()
        except Exception as e:
            print(f"Error clearing todo list: {e}")
            
    def safe_destroy(self):
        """Safely destroy the widget and all its children"""
        try:
            self._cancel_pending_display_refresh()
            self.current_list = None
            self._clear_task_widgets()
            
            # Destroy the widget itself
            if self._widget_exists(self):
                self.destroy()
        except Exception as e:
            print(f"Error destroying todo widget: {e}")
