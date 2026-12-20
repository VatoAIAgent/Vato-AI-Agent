"""
Command Palette for Vato AI Agent
VS Code benzeri komut paleti
"""
import tkinter as tk
import customtkinter as ctk
from typing import List
from collections.abc import Callable
from dataclasses import dataclass

@dataclass
class Command:
    name: str
    description: str
    category: str
    command: Callable
    shortcut: str = ""
    icon: str = ""

class CommandPalette(ctk.CTkToplevel):
    def __init__(self, parent, main_window):
        super().__init__(parent)
        
        self.parent = parent
        self.main_window = main_window
        self.commands: List[Command] = []
        self.filtered_commands: List[Command] = []
        self.selected_index = 0
        
        self.setup_commands()
        self.setup_ui()
        self.setup_shortcuts()
        
        # Dialog ayarları
        self.title("Command Palette")
        self.geometry("600x400")
        self.resizable(True, True)
        self.transient(parent)
        self.grab_set()
        # self.overrideredirect(True)  # Başlıksız pencere - using standard title bar
        
        # Center dialog
        self.center_dialog()
        
        # Focus search
        self.search_entry.focus()
        
        # Bind events
        self.bind("<Escape>", lambda e: self.destroy())
        self.bind("<FocusOut>", lambda e: self.destroy())
        
    def center_dialog(self):
        """Dialog'u ekrana ortalar"""
        self.update_idletasks()
        x = (self.winfo_screenwidth() // 2) - (self.winfo_width() // 2)
        y = (self.winfo_screenheight() // 2) - (self.winfo_height() // 2)
        self.geometry(f"{self.winfo_width()}x{self.winfo_height()}+{x}+{y}")
    
    def setup_commands(self):
        """Komutları tanımlar"""
        self.commands = [
            # File Commands
            Command("New File", "Create a new file", "File", self.main_window.new_file, "Ctrl+N", "📄"),
            Command("Open File", "Open an existing file", "File", self.main_window.open_file, "Ctrl+O", "📂"),
            Command("Save", "Save the active file", "File", self.main_window.save_file, "Ctrl+S", "💾"),
            Command("Save As...", "Save the active file with a new name", "File", self.main_window.save_file_as, "Ctrl+Shift+S", "💾"),
            Command("Open Folder", "Open a folder in the editor", "File", self.main_window._open_folder, "Ctrl+K Ctrl+O", "📁"),
            
            # Edit Commands
            Command("Undo", "Undo the last action", "Edit", self.main_window.undo, "Ctrl+Z", "↩️"),
            Command("Redo", "Redo the last undone action", "Edit", self.main_window.redo, "Ctrl+Y", "↪️"),
            Command("Cut", "Cut the selection", "Edit", self.main_window.cut, "Ctrl+X", "✂️"),
            Command("Copy", "Copy the selection", "Edit", self.main_window.copy, "Ctrl+C", "📋"),
            Command("Paste", "Paste the clipboard content", "Edit", self.main_window.paste, "Ctrl+V", "📋"),
            Command("Find", "Find in current file", "Edit", self.main_window.find, "Ctrl+F", "🔍"),
            Command("Replace", "Replace in current file", "Edit", self.main_window.replace, "Ctrl+H", "🔄"),
            Command("Toggle Word Wrap", "Toggle word wrap in the editor", "Edit", self.main_window.toggle_word_wrap, "Alt+Z", "📝"),
            
            # View Commands
            Command("Command Palette", "Show and run commands", "View", self.main_window.show_command_palette, "Ctrl+Shift+P", "⌨️"),
            Command("Open View", "Open a view", "View", self.main_window.show_open_view, "Ctrl+P", "👁️"),
            Command("Toggle Explorer", "Toggle file explorer", "View", self.main_window.toggle_explorer, "Ctrl+Shift+E", "📁"),
            Command("Toggle Search", "Toggle search panel", "View", self.main_window.toggle_search, "Ctrl+Shift+F", "🔍"),
            Command("Toggle Source Control", "Toggle source control", "View", self.main_window.toggle_source_control, "Ctrl+Shift+G", "🔀"),
            Command("Toggle Run", "Toggle run panel", "View", self.main_window.toggle_run, "Ctrl+Shift+D", "▶️"),
            Command("Toggle Extensions", "Toggle extensions panel", "View", self.main_window.toggle_extensions, "Ctrl+Shift+X", "🧩"),
            Command("Toggle Chat", "Toggle chat panel", "View", self.main_window.toggle_chat, "Ctrl+Shift+J", "💬"),
            Command("Toggle Problems", "Toggle problems panel", "View", self.main_window.toggle_problems, "Ctrl+Shift+M", "⚠️"),
            Command("Toggle Output", "Toggle output panel", "View", self.main_window.toggle_output, "Ctrl+Shift+U", "📤"),
            Command("Toggle Debug Console", "Toggle debug console", "View", self.main_window.toggle_debug_console, "Ctrl+Shift+Y", "🐛"),
            Command("Toggle Terminal", "Toggle integrated terminal", "View", self.main_window.toggle_terminal, "Ctrl+`", "🖥️"),
            
            # Editor Layout Commands
            Command("Split Editor Left", "Split editor to the left", "View", lambda: self.main_window.split_editor("left"), "Ctrl+\\", "↔️"),
            Command("Split Editor Right", "Split editor to the right", "View", lambda: self.main_window.split_editor("right"), "Ctrl+\\", "↔️"),
            Command("Split Editor Up", "Split editor up", "View", lambda: self.main_window.split_editor("up"), "Ctrl+K Ctrl+\\", "↕️"),
            Command("Split Editor Down", "Split editor down", "View", lambda: self.main_window.split_editor("down"), "Ctrl+K Ctrl+\\", "↕️"),
            Command("Single Editor", "Focus on single editor", "View", self.main_window.single_editor, "Alt+1", "📄"),
            
            # Go Commands
            Command("Go to File...", "Go to a file", "Go", self.main_window.go_to_file, "Ctrl+P", "📂"),
            Command("Go to Symbol in File...", "Go to symbol in file", "Go", self.main_window.go_to_symbol, "Ctrl+Shift+O", "🔤"),
            Command("Back", "Go back", "Go", self.main_window.go_back, "Alt+Left", "◀️"),
            Command("Forward", "Go forward", "Go", self.main_window.go_forward, "Alt+Right", "▶️"),
            
            # Run Commands
            Command("Start Debugging", "Start debugging", "Run", self.main_window.start_debugging, "F5", "🐛"),
            Command("Run Without Debugging", "Run without debugging", "Run", self.main_window.run_no_debug, "Ctrl+F5", "▶️"),
            Command("Stop Debugging", "Stop debugging", "Run", self.main_window.stop_debugging, "Shift+F5", "⏹️"),
            Command("Restart Debugging", "Restart debugging", "Run", self.main_window.restart_debugging, "Ctrl+Shift+F5", "🔄"),
            
            # Terminal Commands
            Command("New Terminal", "Create new terminal", "Terminal", self.main_window.new_terminal, "Ctrl+Shift+`", "🖥️"),
            Command("Split Terminal", "Split terminal", "Terminal", self.main_window.split_terminal, "Ctrl+\\", "↔️"),
            Command("Clear Terminal", "Clear terminal", "Terminal", self.main_window.clear_terminal, "", "🗑️"),
            
            # Help Commands
            Command("Documentation", "Show documentation", "Help", self.main_window.show_documentation, "F1", "📖"),
            Command("Keyboard Shortcuts", "Show keyboard shortcuts", "Help", self.main_window.show_shortcuts, "Ctrl+K Ctrl+S", "⌨️"),
            Command("Check for Updates", "Check for updates", "Help", self.main_window.check_updates, "", "🔄"),
            Command("About", "About Vato AI Agent", "Help", self.main_window.show_about, "", "ℹ️"),
        ]
        
        self.filtered_commands = self.commands.copy()
    
    def setup_ui(self):
        """Arayüzü kurar"""
        # Configure grid
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)
        
        # Header frame
        header_frame = ctk.CTkFrame(self, height=50)
        header_frame.grid(row=0, column=0, sticky="ew", padx=5, pady=5)
        header_frame.grid_columnconfigure(0, weight=1)
        
        # Search entry
        self.search_entry = ctk.CTkEntry(header_frame, placeholder_text="Type a command or search...", 
                                         font=ctk.CTkFont(size=14))
        self.search_entry.grid(row=0, column=0, sticky="ew", padx=10, pady=10)
        self.search_entry.bind("<KeyRelease>", self.on_search)
        self.search_entry.bind("<Up>", self.on_arrow_up)
        self.search_entry.bind("<Down>", self.on_arrow_down)
        self.search_entry.bind("<Return>", self.execute_selected)
        
        # Commands listbox with custom styling
        self.listbox_frame = ctk.CTkFrame(self)
        self.listbox_frame.grid(row=1, column=0, sticky="nsew", padx=5, pady=(0, 5))
        self.listbox_frame.grid_columnconfigure(0, weight=1)
        self.listbox_frame.grid_rowconfigure(0, weight=1)
        
        # Scrollbar (use CTkScrollbar to stay consistent with the dark palette;
        # ttk.Scrollbar would render as a native white Windows scrollbar).
        self.scrollbar = ctk.CTkScrollbar(self.listbox_frame)
        self.scrollbar.grid(row=0, column=1, sticky="ns")
        
        # Custom listbox using standard tkinter Text
        self.listbox_text = tk.Text(self.listbox_frame, font=("Consolas", 12), 
                                   bg="#1e1e1e", fg="#cccccc", insertbackground="white",
                                   borderwidth=0, highlightthickness=0)
        self.listbox_text.grid(row=0, column=0, sticky="nsew")
        self.listbox_text.configure(yscrollcommand=self.scrollbar.set)
        self.scrollbar.configure(command=self.listbox_text.yview)
        
        # Configure tags for styling
        self.listbox_text.tag_configure("selected", background="#0078d4", foreground="white")
        self.listbox_text.tag_configure("normal", foreground="#cccccc")
        self.listbox_text.tag_configure("shortcut", foreground="#666666")
        self.listbox_text.tag_configure("category", foreground="#888888", font=("Consolas", 10))
        
        self.update_listbox()
    
    def setup_shortcuts(self):
        """Klavye kısayollarını ayarlar"""
        self.bind("<Up>", self.on_arrow_up)
        self.bind("<Down>", self.on_arrow_down)
        self.bind("<Return>", self.execute_selected)
        self.bind("<Escape>", lambda e: self.destroy())
    
    def on_search(self, event=None):
        """Arama yapar"""
        query = self.search_entry.get().lower()
        
        if not query:
            self.filtered_commands = self.commands.copy()
        else:
            self.filtered_commands = []
            for command in self.commands:
                if (query in command.name.lower() or 
                    query in command.description.lower() or 
                    query in command.category.lower()):
                    self.filtered_commands.append(command)
        
        self.selected_index = 0
        self.update_listbox()
    
    def on_arrow_up(self, event=None):
        """Yukarı ok tuşu"""
        if self.filtered_commands:
            self.selected_index = (self.selected_index - 1) % len(self.filtered_commands)
            self.update_listbox()
        return "break"
    
    def on_arrow_down(self, event=None):
        """Aşağı ok tuşu"""
        if self.filtered_commands:
            self.selected_index = (self.selected_index + 1) % len(self.filtered_commands)
            self.update_listbox()
        return "break"
    
    def execute_selected(self, event=None):
        """Seçili komutu çalıştırır"""
        if self.filtered_commands and self.selected_index < len(self.filtered_commands):
            command = self.filtered_commands[self.selected_index]
            self.destroy()
            command.command()
    
    def update_listbox(self):
        """Listbox'ı günceller"""
        self.listbox_text.configure(state="normal")
        self.listbox_text.delete("1.0", tk.END)
        
        for i, command in enumerate(self.filtered_commands):
            # Format: [icon] name    shortcut    category
            line = f"{command.icon} {command.name}"
            
            # Add shortcut if exists
            if command.shortcut:
                line += f"    {command.shortcut}"
            
            # Add category
            line += f"    {command.category}"
            
            # Insert with appropriate tag
            tag = "selected" if i == self.selected_index else "normal"
            self.listbox_text.insert(tk.END, line + "\n", tag)
            
            # Style shortcuts and categories
            if command.shortcut:
                start = f"{command.icon} {command.name}    ".__len__()
                end = start + len(command.shortcut)
                self.listbox_text.tag_add("shortcut", f"{i+1}.{start}", f"{i+1}.{end}")
            
            cat_start = f"{command.icon} {command.name}    {command.shortcut}    ".__len__() if command.shortcut else f"{command.icon} {command.name}    ".__len__()
            self.listbox_text.tag_add("category", f"{i+1}.{cat_start}", f"{i+1}.end")
        
        self.listbox_text.configure(state="disabled")
        
        # Scroll to selected
        if self.filtered_commands:
            self.listbox_text.see(f"{self.selected_index + 1}.0")
