"""
Code Completion Popup UI
VSCode/Cursor benzeri completion popup
"""

import tkinter as tk
import threading
import logging
from typing import List, Optional
from collections.abc import Callable
from core.ai_completion_engine import CompletionItem

class CompletionPopup:
    """Code completion popup window"""
    
    def __init__(self, parent, text_widget):
        self.parent = parent
        self.text_widget = text_widget
        self.popup: Optional[tk.Toplevel] = None
        self.listbox: Optional[tk.Listbox] = None
        self.completions = []
        self.selected_index = 0
        self.on_completion_selected = None
        self.is_visible = False
        
        # Colors and styling
        self.bg_color = "#2b2b2b"
        self.fg_color = "#ffffff"
        self.select_bg = "#0078d4"
        self.select_fg = "#ffffff"
        
        # Bind events
        self.text_widget.bind("<KeyRelease>", self._on_key_release)
        self.text_widget.bind("<Tab>", self._on_tab)
        self.text_widget.bind("<Return>", self._on_return)
        self.text_widget.bind("<Escape>", self._on_escape)
        self.text_widget.bind("<Up>", self._on_up)
        self.text_widget.bind("<Down>", self._on_down)
        self.text_widget.bind("<FocusOut>", self._on_focus_out)
    
    def show_completions(self, completions: List, cursor_pos: tuple):
        """Show completion popup"""
        if not completions:
            self.hide()
            return
        
        self.completions = completions
        self.selected_index = 0
        
        # Get cursor position
        cursor_x, cursor_y = cursor_pos
        
        # Create popup if not exists
        if self.popup is None:
            self.popup = tk.Toplevel(self.parent)
            self.popup.wm_overrideredirect(True)  # No window decorations
            self.popup.configure(bg=self.bg_color)
            
            # Create listbox
            self.listbox = tk.Listbox(
                self.popup,
                bg=self.bg_color,
                fg=self.fg_color,
                selectbackground=self.select_bg,
                selectforeground=self.select_fg,
                font=("Consolas", 10),
                highlightthickness=0,
                borderwidth=1,
                relief="solid"
            )
            self.listbox.pack(fill="both", expand=True)
            
            # Bind listbox events
            self.listbox.bind("<Button-1>", self._on_click)
            self.listbox.bind("<Double-Button-1>", self._on_double_click)
            self.listbox.bind("<KeyRelease>", self._on_listbox_key)

        listbox = self.listbox
        if listbox is None:
            return
        
        # Update listbox items
        listbox.delete(0, tk.END)
        for completion in completions:
            listbox.insert(tk.END, completion.display_text)
        
        # Select first item
        listbox.selection_set(0)
        
        # Calculate popup size and position
        item_height = 20
        max_items = min(8, len(completions))
        popup_height = item_height * max_items
        
        # Get text widget coordinates
        text_x = self.text_widget.winfo_rootx()
        text_y = self.text_widget.winfo_rooty()
        
        # Calculate popup position
        popup_x = text_x + cursor_x
        popup_y = text_y + cursor_y + 20
        
        # Get screen dimensions
        screen_width = self.parent.winfo_screenwidth()
        screen_height = self.parent.winfo_screenheight()
        
        # Adjust position if popup goes off screen
        popup_width = 300
        if popup_x + popup_width > screen_width:
            popup_x = screen_width - popup_width - 10
        
        if popup_y + popup_height > screen_height:
            popup_y = text_y + cursor_y - popup_height - 10
        
        # Set popup geometry
        self.popup.geometry(f"{popup_width}x{popup_height}+{popup_x}+{popup_y}")
        
        # Show popup
        self.popup.deiconify()
        self.popup.lift()
        self.is_visible = True
    
    def hide(self):
        """Hide completion popup"""
        if self.popup:
            self.popup.withdraw()
        self.is_visible = False
    
    def destroy(self):
        """Destroy completion popup"""
        if self.popup:
            self.popup.destroy()
            self.popup = None
        self.is_visible = False
    
    def _on_key_release(self, event):
        """Handle key release events"""
        # Don't trigger on navigation keys
        if event.keysym in ["Up", "Down", "Left", "Right", "Tab", "Return", "Escape"]:
            return
        
        # Trigger completion callback
        if self.on_completion_selected:
            self.on_completion_selected()
    
    def _on_tab(self, event):
        """Handle Tab key - accept completion"""
        if self.is_visible:
            self._accept_completion()
            return "break"  # Prevent default Tab behavior
        return None
    
    def _on_return(self, event):
        """Handle Return key - accept completion"""
        if self.is_visible:
            self._accept_completion()
            return "break"  # Prevent default Return behavior
        return None
    
    def _on_escape(self, event):
        """Handle Escape key - hide popup"""
        self.hide()
        return "break"
    
    def _on_up(self, event):
        """Handle Up key - navigate up"""
        if self.is_visible:
            self._navigate_up()
            return "break"
        return None
    
    def _on_down(self, event):
        """Handle Down key - navigate down"""
        if self.is_visible:
            self._navigate_down()
            return "break"
        return None
    
    def _on_focus_out(self, event):
        """Handle focus out - hide popup"""
        # Small delay to allow click events
        self.parent.after(100, self.hide)
    
    def _on_click(self, event):
        """Handle mouse click"""
        listbox = self.listbox
        if listbox is None:
            return
        # Get clicked item
        index = listbox.nearest(event.y)
        if index >= 0:
            self.selected_index = index
            listbox.selection_clear(0, tk.END)
            listbox.selection_set(index)
    
    def _on_double_click(self, event):
        """Handle double click - accept completion"""
        self._accept_completion()
    
    def _on_listbox_key(self, event):
        """Handle listbox key events"""
        if event.keysym == "Return":
            self._accept_completion()
        elif event.keysym == "Escape":
            self.hide()
        elif event.keysym == "Up":
            self._navigate_up()
        elif event.keysym == "Down":
            self._navigate_down()
    
    def _navigate_up(self):
        """Navigate up in completion list"""
        listbox = self.listbox
        if listbox is None:
            return
        if self.selected_index > 0:
            self.selected_index -= 1
            listbox.selection_clear(0, tk.END)
            listbox.selection_set(self.selected_index)
            listbox.see(self.selected_index)
    
    def _navigate_down(self):
        """Navigate down in completion list"""
        listbox = self.listbox
        if listbox is None:
            return
        if self.selected_index < len(self.completions) - 1:
            self.selected_index += 1
            listbox.selection_clear(0, tk.END)
            listbox.selection_set(self.selected_index)
            listbox.see(self.selected_index)
    
    def _accept_completion(self):
        """Accept selected completion"""
        if not self.completions or self.selected_index >= len(self.completions):
            return
        
        completion = self.completions[self.selected_index]
        
        # Get current cursor position
        cursor_pos = self.text_widget.index(tk.INSERT)
        line, col = map(int, cursor_pos.split('.'))
        
        # Get current word
        current_word = ""
        for i in range(col - 1, -1, -1):
            char = self.text_widget.get(f"{line}.{i}", f"{line}.{i+1}")
            if char.isalnum() or char in '_':
                current_word = char + current_word
            else:
                break
        
        # Replace current word with completion
        if current_word:
            start_pos = f"{line}.{col - len(current_word)}"
            self.text_widget.delete(start_pos, cursor_pos)
        
        # Insert completion text
        insert_text = completion.insert_text or completion.text
        self.text_widget.insert(tk.INSERT, insert_text)
        
        # Hide popup
        self.hide()
    
    def set_completion_callback(self, callback: Callable):
        """Set completion callback function"""
        self.on_completion_selected = callback

class CompletionManager:
    """Manages code completion functionality"""
    
    def __init__(self, parent, text_widget, ai_engine, lsp_manager):
        self.parent = parent
        self.text_widget = text_widget
        self.ai_engine = ai_engine
        self.lsp_manager = lsp_manager
        self.completion_popup = CompletionPopup(parent, text_widget)
        
        # Set completion callback
        self.completion_popup.set_completion_callback(self._trigger_completion)
        
        # Debounce timer
        self.completion_timer = None
        self.completion_delay = 300  # ms
        self._request_sequence = 0
        self._destroyed = False
    
    def _trigger_completion(self):
        """Trigger code completion"""
        # Cancel existing timer
        if self.completion_timer:
            self.parent.after_cancel(self.completion_timer)
        
        # Start new timer
        self.completion_timer = self.parent.after(
            self.completion_delay, 
            self._request_completion
        )

    def request_manual_completion(self):
        """Request completions immediately for explicit user actions like Ctrl+Space."""
        if self.completion_timer:
            self.parent.after_cancel(self.completion_timer)
            self.completion_timer = None
        self._request_completion()
    
    def _capture_request_context(self):
        """Capture editor state on the UI thread before background completion work."""
        try:
            cursor_pos = self.text_widget.index(tk.INSERT)
            line, col = map(int, cursor_pos.split('.'))
            all_text = self.text_widget.get("1.0", tk.END)
            file_path = getattr(self.text_widget, 'current_file_path', '')
            return {
                "cursor_pos": cursor_pos,
                "line": line,
                "column": col,
                "all_text": all_text,
                "file_path": file_path,
            }
        except Exception as e:
            logging.error(f"Completion context error: {e}")
            return None

    def _request_completion(self):
        """Resolve completions off the UI thread for the latest editor snapshot."""
        self.completion_timer = None
        if self._destroyed:
            return

        request = self._capture_request_context()
        if not request:
            self.completion_popup.hide()
            return

        self._request_sequence += 1
        request_id = self._request_sequence
        threading.Thread(
            target=self._run_completion_request,
            args=(request_id, request),
            daemon=True,
        ).start()

    def _run_completion_request(self, request_id: int, request: dict):
        try:
            completions = self._load_completions(request)
        except Exception as e:
            logging.error(f"Completion error: {e}")
            completions = []

        if self._destroyed:
            return

        try:
            self.parent.after(
                0,
                lambda rid=request_id, req=request, comps=completions: self._apply_completion_result(rid, req, comps),
            )
        except Exception:
            pass

    def _load_completions(self, request: dict) -> List[CompletionItem]:
        """Load AI and LSP completions for a captured editor snapshot."""
        import asyncio

        async def get_all_completions():
            completions = []
            file_path = request["file_path"]
            all_text = request["all_text"]
            line = request["line"]
            col = request["column"]

            if self.ai_engine:
                try:
                    ai_completions = await self.ai_engine.get_completions(all_text, col, file_path)
                    for comp in ai_completions:
                        completions.append(CompletionItem(
                            text=comp.text,
                            display_text=comp.display_text,
                            type=comp.type,
                            priority=comp.priority,
                            description=comp.description,
                            insert_text=comp.insert_text
                        ))
                except Exception as e:
                    logging.debug(f"AI completion error: {e}")

            if self.lsp_manager:
                try:
                    lsp_completions = await self.lsp_manager.get_completions(
                        file_path, all_text, line - 1, col
                    )
                    for comp in lsp_completions:
                        completions.append(CompletionItem(
                            text=comp.label,
                            display_text=f"🔧 {comp.label}",
                            type="lsp",
                            priority=comp.priority,
                            description=comp.detail,
                            insert_text=comp.insert_text
                        ))
                except Exception as e:
                    logging.debug(f"LSP completion error: {e}")

            completions.sort(key=lambda x: x.priority, reverse=True)
            return completions[:10]

        return asyncio.run(get_all_completions())

    def _apply_completion_result(self, request_id: int, request: dict, completions: List[CompletionItem]):
        """Apply only the freshest completion result at the same cursor position."""
        if self._destroyed or request_id != self._request_sequence:
            return

        try:
            current_cursor = self.text_widget.index(tk.INSERT)
        except Exception:
            self.completion_popup.hide()
            return

        if current_cursor != request.get("cursor_pos"):
            self.completion_popup.hide()
            return

        if completions:
            bbox = self.text_widget.bbox(request["cursor_pos"])
            if bbox:
                cursor_x, cursor_y, _width, _height = bbox
                self.completion_popup.show_completions(completions, (cursor_x, cursor_y))
                return

        self.completion_popup.hide()

    def _get_completions(self):
        """Backward-compatible completion entry point."""
        self._request_completion()
    
    def destroy(self):
        """Destroy completion manager"""
        self._destroyed = True
        self._request_sequence += 1
        if self.completion_timer:
            self.parent.after_cancel(self.completion_timer)
        self.completion_popup.destroy()
