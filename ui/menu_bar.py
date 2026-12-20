"""
Professional Menu Bar System for Vato AI Agent
VS Code benzeri menü sistemi
"""
import tkinter as tk
from tkinter import Menu
import customtkinter as ctk
from typing import Dict, Optional, List
from collections.abc import Callable
from dataclasses import dataclass


def _noop_command() -> None:
    pass

@dataclass
class MenuItem:
    name: str
    command: Optional[Callable] = None
    accelerator: str = ""
    submenu: Optional['MenuCategory'] = None
    separator: bool = False
    enabled: bool = True
    checkable: bool = False
    checked: bool = False

class MenuCategory:
    def __init__(self, name: str):
        self.name = name
        self.items: List[MenuItem] = []
    
    def add_item(self, item: MenuItem):
        self.items.append(item)
    
    def add_separator(self):
        self.items.append(MenuItem(name="", separator=True))
    
    def add_command(self, name: str, command: Callable, accelerator: str = ""):
        self.items.append(MenuItem(name=name, command=command, accelerator=accelerator))
    
    def add_checkable(self, name: str, command: Callable, checked: bool = False, accelerator: str = ""):
        self.items.append(MenuItem(name=name, command=command, accelerator=accelerator, 
                                checkable=True, checked=checked))

class MenuBar:
    def __init__(self, parent, main_window):
        self.parent = parent
        self.main_window = main_window
        self.categories: Dict[str, MenuCategory] = {}
        self.menus: Dict[str, Menu] = {}
        self._menu_frame = None
        self._menu_buttons: Dict[str, ctk.CTkButton] = {}
        self._title_label = None
        self._menu_bg = "#1e1e1e"
        self._menu_fg = "#d4d4d4"
        self._menu_hover_bg = "#2a2d2e"
        self._popup_bg = "#1e1e1e"
        self._popup_fg = "#d4d4d4"
        self._popup_active_bg = "#3498db"
        self._popup_active_fg = "#ffffff"
        
        self.setup_menus()
        self.create_menu_bar()
        self.setup_shortcuts()
    
    def setup_menus(self):
        """Menü kategorilerini oluşturur"""
        
        # File Menüsü
        file_menu = MenuCategory("File")
        file_menu.add_command("New File", self.main_window.new_file, "Ctrl+N")
        file_menu.add_command("Open File", self.main_window.open_file, "Ctrl+O")
        file_menu.add_command("Save", self.main_window.save_file, "Ctrl+S")
        file_menu.add_command("Save As...", self.main_window.save_file_as, "Ctrl+Shift+S")
        file_menu.add_separator()
        
        # Open Recent Submenu
        recent_menu = MenuCategory("Open Recent")
        file_menu.items.append(MenuItem(name="Open Recent", submenu=recent_menu))
        
        file_menu.add_separator()
        file_menu.add_command("Open Folder", self.main_window._open_folder, "Ctrl+K Ctrl+O")
        file_menu.add_command("Close Folder", self.main_window._close_folder, "Ctrl+Shift+W")
        file_menu.add_separator()
        file_menu.add_command("Exit", self.main_window.quit_app, "Alt+F4")
        
        # Edit Menüsü
        edit_menu = MenuCategory("Edit")
        edit_menu.add_command("Undo", self.main_window.undo, "Ctrl+Z")
        edit_menu.add_command("Redo", self.main_window.redo, "Ctrl+Y")
        edit_menu.add_separator()
        edit_menu.add_command("Cut", self.main_window.cut, "Ctrl+X")
        edit_menu.add_command("Copy", self.main_window.copy, "Ctrl+C")
        edit_menu.add_command("Paste", self.main_window.paste, "Ctrl+V")
        edit_menu.add_separator()
        edit_menu.add_command("Find", self.main_window.find, "Ctrl+F")
        edit_menu.add_command("Replace", self.main_window.replace, "Ctrl+H")
        edit_menu.add_separator()
        edit_menu.add_checkable("Word Wrap", self.main_window.toggle_word_wrap, False, "Alt+Z")
        
        # View Menüsü
        view_menu = MenuCategory("View")
        view_menu.add_command("Command Palette", self.main_window.show_command_palette, "Ctrl+Shift+P")
        view_menu.add_command("Open View", self.main_window.show_open_view, "Ctrl+P")
        view_menu.add_separator()
        
        # Appearance Submenu
        appearance_menu = MenuCategory("Appearance")
        appearance_menu.add_command("Dark Theme", self.main_window.toggle_dark_theme, "")
        appearance_menu.add_separator()
        appearance_menu.add_command("Toggle Theme", self.main_window.toggle_light_theme, "Alt+T")  # Alternative olarak
        view_menu.items.append(MenuItem(name="Appearance", submenu=appearance_menu))
        
        # Editor Layout Submenu
        layout_menu = MenuCategory("Editor Layout")
        layout_menu.add_command("Split Left", lambda: self.main_window.split_editor("left"), "Ctrl+\\")
        layout_menu.add_command("Split Right", lambda: self.main_window.split_editor("right"), "Ctrl+\\")
        layout_menu.add_command("Split Up", lambda: self.main_window.split_editor("up"), "Ctrl+K Ctrl+\\")
        layout_menu.add_command("Split Down", lambda: self.main_window.split_editor("down"), "Ctrl+K Ctrl+\\")
        layout_menu.add_separator()
        layout_menu.add_command("Single", self.main_window.single_editor, "Alt+1")
        layout_menu.add_command("Two - Left", lambda: self.main_window.focus_editor("left"), "Alt+2")
        layout_menu.add_command("Two - Right", lambda: self.main_window.focus_editor("right"), "Alt+3")
        view_menu.items.append(MenuItem(name="Editor Layout", submenu=layout_menu))
        
        # Panel Submenu
        panel_menu = MenuCategory("Panels")
        panel_menu.add_checkable("Explorer", self.main_window.toggle_explorer, True, "Ctrl+Shift+E")
        panel_menu.add_checkable("Chat", self.main_window.toggle_chat, True, "Ctrl+Shift+J")
        panel_menu.add_separator()
        panel_menu.add_checkable("Problems", self.main_window.toggle_problems, True, "Ctrl+Shift+M")
        panel_menu.add_checkable("Output", self.main_window.toggle_output, True, "Ctrl+Shift+U")
        panel_menu.add_checkable("Debug Console", self.main_window.toggle_debug_console, True, "Ctrl+Shift+Y")
        panel_menu.add_checkable("Terminal", self.main_window.toggle_terminal, True, "Ctrl+`")
        view_menu.items.append(MenuItem(name="Panels", submenu=panel_menu))
        
        # Go Menüsü
        go_menu = MenuCategory("Go")
        go_menu.add_command("Back", self.main_window.go_back, "Alt+Left")
        go_menu.add_command("Forward", self.main_window.go_forward, "Alt+Right")
        go_menu.add_separator()
        go_menu.add_command("Go to File...", self.main_window.go_to_file, "Ctrl+P")
        go_menu.add_command("Go to Symbol in File...", self.main_window.go_to_symbol, "Ctrl+Shift+O")
        
        # Run Menüsü
        run_menu = MenuCategory("Run")
        run_menu.add_command("Run Task", self.main_window.run_task, "Ctrl+Shift+P")
        run_menu.add_command("Run Build Task", self.main_window.run_build_task, "Ctrl+Shift+B")
        run_menu.add_separator()
        run_menu.add_command("Start Debugging", self.main_window.start_debugging, "F5")
        run_menu.add_command("Run Without Debugging", self.main_window.run_no_debug, "Ctrl+F5")
        run_menu.add_separator()
        run_menu.add_command("Stop Debugging", self.main_window.stop_debugging, "Shift+F5")
        run_menu.add_command("Restart Debugging", self.main_window.restart_debugging, "Ctrl+Shift+F5")
        
        # Terminal Menüsü
        terminal_menu = MenuCategory("Terminal")
        terminal_menu.add_command("New Terminal", self.main_window.new_terminal, "Ctrl+Shift+`")
        terminal_menu.add_command("Split Terminal", self.main_window.split_terminal, "Ctrl+\\")
        terminal_menu.add_separator()
        terminal_menu.add_command("Clear Terminal", self.main_window.clear_terminal)
        terminal_menu.add_separator()
        terminal_menu.add_checkable("Show Active Terminal", self.main_window.show_active_terminal, True)
        
        # Help Menüsü
        help_menu = MenuCategory("Help")
        help_menu.add_command("Welcome", self.main_window.show_welcome)
        help_menu.add_command("Documentation", self.main_window.show_documentation, "F1")
        help_menu.add_command("Keyboard Shortcuts", self.main_window.show_shortcuts, "Ctrl+K Ctrl+S")
        help_menu.add_separator()
        help_menu.add_command("Check for Updates", self.main_window.check_updates)
        help_menu.add_separator()
        help_menu.add_command("Clear All Data", self.main_window.clear_all_data, "Ctrl+Shift+Del")
        help_menu.add_separator()
        help_menu.add_command("About", self.main_window.show_about)
        
        # Kategorileri kaydet
        self.categories = {
            "File": file_menu,
            "Edit": edit_menu,
            "View": view_menu,
            "Go": go_menu,
            "Run": run_menu,
            "Terminal": terminal_menu,
            "Help": help_menu
        }
    
    def create_menu_bar(self):
        """Menü çubuğunu oluşturur"""
        self._menu_frame = ctk.CTkFrame(self.parent, fg_color=self._menu_bg, corner_radius=0, height=26)
        try:
            if hasattr(self.main_window, "toolbar"):
                self._menu_frame.pack(side="top", fill="x", before=self.main_window.toolbar)
            else:
                self._menu_frame.pack(side="top", fill="x")
        except Exception:
            self._menu_frame.pack(side="top", fill="x")

        row = ctk.CTkFrame(self._menu_frame, fg_color="transparent")
        row.pack(side="left", padx=6, pady=2)

        title = "Vato AI Agent"
        try:
            get_title = getattr(self.main_window, "_app_title", None)
            if callable(get_title):
                title = str(get_title() or title)
            if hasattr(self.main_window, "toolbar_label"):
                title = str(self.main_window.toolbar_label.cget("text") or title)
        except Exception:
            pass

        self._title_label = ctk.CTkLabel(
            self._menu_frame,
            text=title,
            text_color=self._menu_fg,
            font=("Arial", 11),
        )
        self._title_label.place(relx=0.5, rely=0.5, anchor="center")

        for category_name, category in self.categories.items():
            menu = Menu(self.parent, tearoff=0)
            self._apply_popup_theme(menu)
            self.menus[category_name] = menu

            for item in category.items:
                if item.separator:
                    menu.add_separator()
                elif item.submenu:
                    submenu = self.create_submenu(menu, item.submenu)
                    menu.add_cascade(label=item.name, menu=submenu)
                elif item.checkable:
                    menu.add_checkbutton(label=item.name, command=item.command or _noop_command,
                                         variable=tk.BooleanVar(value=item.checked))
                else:
                    menu.add_command(label=item.name, command=item.command or _noop_command,
                                     accelerator=item.accelerator)

            btn = ctk.CTkButton(
                row,
                text=category_name,
                width=54,
                height=22,
                fg_color=self._menu_bg,
                hover_color=self._menu_hover_bg,
                text_color=self._menu_fg,
                font=("Arial", 11),
                corner_radius=0,
                command=lambda n=category_name: self._show_menu(n),
            )
            btn.pack(side="left", padx=(0, 2))
            self._menu_buttons[category_name] = btn

    def set_title(self, text: str):
        try:
            if self._title_label:
                self._title_label.configure(text=str(text or ""))
        except Exception:
            pass

    def _apply_popup_theme(self, menu: Menu):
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

    def _show_menu(self, category_name: str):
        menu = self.menus.get(category_name)
        btn = self._menu_buttons.get(category_name)
        if not menu or not btn:
            return
        try:
            x = int(btn.winfo_rootx())
            y = int(btn.winfo_rooty() + btn.winfo_height())
        except Exception:
            return
        try:
            menu.tk_popup(x, y)
        finally:
            try:
                menu.grab_release()
            except Exception:
                pass
    
    def create_submenu(self, parent_menu: Menu, category: MenuCategory) -> Menu:
        """Alt menü oluşturur"""
        submenu = Menu(parent_menu, tearoff=0)
        self._apply_popup_theme(submenu)
        
        # Eğer bu Open Recent menüsü ise dinamik olarak doldur
        if category.name == "Open Recent":
            self.populate_recent_menu(submenu)
        else:
            for item in category.items:
                if item.separator:
                    submenu.add_separator()
                elif item.submenu:
                    sub_submenu = self.create_submenu(submenu, item.submenu)
                    submenu.add_cascade(label=item.name, menu=sub_submenu)
                elif item.checkable:
                    submenu.add_checkbutton(label=item.name, command=item.command or _noop_command,
                                          variable=tk.BooleanVar(value=item.checked))
                else:
                    submenu.add_command(label=item.name, command=item.command or _noop_command,
                                      accelerator=item.accelerator)
        
        return submenu
    
    def populate_recent_menu(self, submenu: Menu):
        """Open Recent menüsünü doldurur"""
        recent_items = self.main_window.recent_manager.get_all_recent()
        
        if not recent_items:
            submenu.add_command(label="No recent items", state="disabled")
            return
        
        # Son açılanları ekle
        for item in recent_items[:10]:  # Son 10 öğe
            display_text = item.name
            if item.type == "file":
                display_text += self.main_window.recent_manager.format_size(item.size)
            
            # Zaman bilgisini ekle
            time_ago = self.main_window.recent_manager.format_last_opened(item.last_opened)
            display_text += f" - {time_ago}"
            
            submenu.add_command(
                label=display_text,
                command=lambda path=item.path, item_type=item.type: self.main_window.open_recent_item(path, item_type)
            )
        
        submenu.add_separator()
        
        # Ek seçenekler
        submenu.add_command(
            label="Reopen Closed Editor",
            command=self.main_window.reopen_closed_editor,
            accelerator="Ctrl+Shift+T"
        )
        
        submenu.add_command(
            label="More...",
            command=self.main_window.show_more_recent,
            accelerator="Ctrl+R"
        )
        
        submenu.add_separator()
        
        submenu.add_command(
            label="Clear Recently Opened...",
            command=self.main_window.clear_recent_items
        )
    
    def setup_shortcuts(self):
        """Klavye kısayollarını ayarlar"""
        shortcuts = {
            "Ctrl+n": self.main_window.new_file,
            "Ctrl+o": self.main_window.open_file,
            "Ctrl+s": self.main_window.save_file,
            "Ctrl+Shift+s": self.main_window.save_file_as,
            "Ctrl+z": self.main_window.undo,
            "Ctrl+y": self.main_window.redo,
            "Ctrl+x": self.main_window.cut,
            "Ctrl+c": self.main_window.copy,
            "Ctrl+v": self.main_window.paste,
            "Ctrl+f": self.main_window.find,
            "Ctrl+h": self.main_window.replace,
            "Alt+z": self.main_window.toggle_word_wrap,
            "Ctrl+Shift+p": self.main_window.show_command_palette,
            "Ctrl+p": self.main_window.show_open_view,
            "Ctrl+Shift+e": self.main_window.toggle_explorer,
            "Ctrl+Shift+j": self.main_window.toggle_chat,
            "Ctrl+Shift+m": self.main_window.toggle_problems,
            "Ctrl+Shift+u": self.main_window.toggle_output,
            "Ctrl+Shift+y": self.main_window.toggle_debug_console,
            "Ctrl+`": self.main_window.toggle_terminal,
            "Ctrl+Shift+t": self.main_window.reopen_closed_editor,
            "Ctrl+r": self.main_window.show_more_recent,
            "F5": self.main_window.start_debugging,
            "Ctrl+f5": self.main_window.run_no_debug,
            "Shift+f5": self.main_window.stop_debugging,
            "F1": self.main_window.show_documentation,
            "Ctrl+Shift+Del": self.main_window.clear_all_data,
        }
        
        for shortcut, command in shortcuts.items():
            self.parent.bind(shortcut, lambda e, cmd=command: cmd())
    
    def update_menu_state(self, menu_name: str, item_name: str, enabled: Optional[bool] = None, checked: Optional[bool] = None):
        """Menü öğesi durumunu günceller"""
        if menu_name in self.menus:
            # Menu state update logic buraya eklenecek
            pass
