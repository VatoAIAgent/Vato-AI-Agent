"""
Settings Dialog - VSCode/Cursor benzeri ayarlar menüsü
Kullanıcı dostu, kolay ayarlanabilir arayüz
"""

import tkinter as tk
from tkinter import ttk, filedialog, messagebox
import customtkinter as ctk
from typing import Any, Optional
from collections.abc import Callable
from core.lsp_manager import get_lsp_server_status
from core.settings_manager import settings_manager, set_model_context_length, set_model_max_tokens
from core.spellcheck import is_spellcheck_available
from ui.themed_toplevel import ThemedToplevel

class SettingsDialog:
    """Settings dialog penceresi"""

    AVAILABLE_THEMES = ("dark",)
    
    def __init__(self, parent, on_settings_changed: Optional[Callable[[dict[str, Any]], None]] = None):
        self.parent = parent
        self.on_settings_changed = on_settings_changed
        self.dialog: Optional[ThemedToplevel] = None
        self.settings_vars: dict[str, Any] = {}
        self.category_buttons: dict[str, ctk.CTkButton] = {}
        
        # Kategori renkleri
        self.category_colors = {
            'ui': '#2563eb',
            'ai': '#10a37f', 
            'run': '#f59e0b',
            'file': '#8b5cf6',
            'lsp': '#06b6d4',
            'network': '#dc2626',
            'performance': '#ea580c',
            'autonomy': '#8b5cf6',  # Mor renk - AI Autonomy
            'notifications': '#059669'
        }
    
    def show(self):
        """Settings dialog'unu göster"""
        if self.dialog:
            self.dialog.lift()
            return
        
        self.dialog = ThemedToplevel(self.parent, title="Settings", width=800, height=600, accent_color="#2563eb")

        # Apply dark ttk styling BEFORE any ttk.Frame/Entry/Combobox/Scrollbar
        # in this dialog is constructed. Without this the widgets render with
        # the native Windows light theme (white comboboxes, #f0f0f0 frames,
        # white scrollbar) — visibly inconsistent with the rest of the app.
        try:
            self._apply_dark_ttk_styles()
        except Exception:
            pass

        # ESC tuşuyla dialog'u kapat
        self.dialog.bind("<Escape>", lambda e: self.close_dialog())
        
        # Ana frame - grid layout kullanarak butonlar için yer ayır
        main_frame = ctk.CTkFrame(self.dialog.content_frame)
        main_frame.pack(fill="both", expand=True, padx=10, pady=10)
        main_frame.grid_columnconfigure(1, weight=1)
        main_frame.grid_rowconfigure(0, weight=1)
        
        # Sol panel - Kategoriler
        left_panel = ctk.CTkFrame(main_frame, width=200)
        left_panel.grid(row=0, column=0, sticky="ns", padx=(0, 10))
        
        # Sağ panel - Ayarlar
        right_panel = ctk.CTkFrame(main_frame)
        right_panel.grid(row=0, column=1, sticky="nsew")
        
        # Alt butonlar
        button_frame = self.create_bottom_buttons(main_frame)
        button_frame.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(10, 0))
        
        # Kategori butonları
        self.category_frame = left_panel
        self.create_category_buttons()
        
        # Ayarlar frame'i
        self.settings_frame = right_panel
        
        # Kategori frame'lerini oluştur
        self.category_frames = {}
        self.create_all_category_frames()
        
        # Varsayılan olarak UI kategorisini seç
        self.show_category('ui')
        
        # Dialog'u ortala
        self.dialog.show_modal(self.parent)
    
    def create_category_buttons(self):
        """Kategori butonlarını oluştur"""
        categories = [
            ('🎨 UI', 'ui'),
            ('🧠 AI', 'ai'),
            ('🚀 Run', 'run'),
            ('📁 File', 'file'),
            ('🔍 LSP', 'lsp'),
            ('🌐 Network', 'network'),
            ('⚡ Performance', 'performance'),
            ('🤖 AI Autonomy', 'autonomy'),
            ('🔔 Notifications', 'notifications')
        ]
        
        for _i, (title, key) in enumerate(categories):
            btn = ctk.CTkButton(
                self.category_frame,
                text=title,
                width=180,
                height=35,
                command=lambda k=key: self.show_category(k),
                font=("Arial", 11),
                fg_color="transparent",
                text_color="#ffffff",
                hover_color=self.category_colors.get(key, "#666666")
            )
            btn.pack(pady=2, padx=5, fill="x")
            self.category_buttons[key] = btn
    
    def create_all_category_frames(self):
        """Tüm kategori frame'lerini oluştur"""
        # UI
        self.category_frames['ui'] = self.create_ui_frame()
        # AI
        self.category_frames['ai'] = self.create_ai_frame()
        # Run
        self.category_frames['run'] = self.create_run_frame()
        # File
        self.category_frames['file'] = self.create_file_frame()
        # LSP
        self.category_frames['lsp'] = self.create_lsp_frame()
        # Network
        self.category_frames['network'] = self.create_network_frame()
        # Performance
        self.category_frames['performance'] = self.create_performance_frame()
        # Autonomy
        self.category_frames['autonomy'] = self.create_autonomy_frame()
        # Notifications
        self.category_frames['notifications'] = self.create_notifications_frame()
    
    def show_category(self, category: str):
        """Kategoriyi göster"""
        # Tüm buton renklerini sıfırla
        for button in self.category_buttons.values():
            button.configure(fg_color="transparent")
        
        # Seçili kategoriyi vurgula
        selected_button = self.category_buttons.get(category)
        if selected_button:
            selected_button.configure(fg_color=self.category_colors.get(category, "#666666"))
        
        # Mevcut içeriği gizle (destroy değil, pack_forget)
        for widget in self.settings_frame.winfo_children():
            widget.pack_forget()
        
        # Yeni kategori frame'ini göster
        if category in self.category_frames:
            frame = self.category_frames[category]
            frame.pack(fill="both", expand=True)

    def _apply_dark_ttk_styles(self):
        """Configure ttk widget styles to match the dark theme of this dialog.

        Called once from show() before any ttk child widget is created so the
        first paint already uses dark colors. Without this, ttk.Frame/Entry/
        Combobox/Scrollbar render with the native Windows light theme.
        """
        bg = "#1e1e1e"
        surface = "#252526"
        fg = "#d4d4d4"
        border = "#3c3c3c"
        selection_bg = "#094771"
        style = ttk.Style()
        try:
            style.configure("TFrame", background=bg, borderwidth=0)
            style.configure("TLabel", background=bg, foreground=fg)
            style.configure(
                "TEntry",
                fieldbackground=surface,
                foreground=fg,
                background=surface,
                bordercolor=border,
                lightcolor=border,
                darkcolor=border,
                insertcolor=fg,
            )
            style.map(
                "TEntry",
                fieldbackground=[("readonly", surface), ("disabled", "#2a2a2a")],
                foreground=[("disabled", "#777777")],
            )
            style.configure(
                "TCombobox",
                fieldbackground=surface,
                background=surface,
                foreground=fg,
                arrowcolor=fg,
                bordercolor=border,
                lightcolor=border,
                darkcolor=border,
                selectbackground=selection_bg,
                selectforeground=fg,
            )
            style.map(
                "TCombobox",
                fieldbackground=[("readonly", surface), ("disabled", "#2a2a2a")],
                background=[("readonly", surface)],
                foreground=[("disabled", "#777777")],
            )
            # Combobox dropdown listbox (rendered via option database)
            try:
                dialog = self.dialog
                if dialog is not None:
                    dialog.option_add("*TCombobox*Listbox.background", surface)
                    dialog.option_add("*TCombobox*Listbox.foreground", fg)
                    dialog.option_add("*TCombobox*Listbox.selectBackground", selection_bg)
                    dialog.option_add("*TCombobox*Listbox.selectForeground", fg)
            except Exception:
                pass
            style.configure(
                "TScrollbar",
                background=surface,
                troughcolor=bg,
                bordercolor=bg,
                arrowcolor=fg,
                lightcolor=surface,
                darkcolor=surface,
            )
            style.map(
                "TScrollbar",
                background=[("active", "#3c3c3c")],
            )
            style.configure("TCheckbutton", background=bg, foreground=fg)
            style.map(
                "TCheckbutton",
                background=[("active", bg)],
                foreground=[("disabled", "#777777")],
            )
        except Exception:
            pass

    def _get_ttk_background(self) -> str:
        # Dialog background is dark; return dark so tk.Canvas inside the
        # scrollable frame does not paint a light strip.
        return "#1e1e1e"

    def _normalize_theme_value(self, value: Any) -> str:
        theme_value = str(value or "").strip().lower()
        if theme_value in self.AVAILABLE_THEMES:
            return theme_value
        return "dark"

    def _format_lsp_status(self, language: str, selection: str) -> tuple[str, str]:
        status = get_lsp_server_status(language, selection)
        command = str(status.get("command") or "").strip()
        resolved_path = str(status.get("resolved_path") or "").strip()

        if not command:
            return ("Enter an executable name or absolute path.", "#666666")

        if status.get("available"):
            return (f"Available on PATH: {command} -> {resolved_path}", "#0f766e")

        return (f"Not found on PATH: {command}", "#b91c1c")

    def _update_lsp_status_label(self, label: tk.Label, language: str, selection: str):
        text, color = self._format_lsp_status(language, selection)
        label.configure(text=text, foreground=color)

    def _create_scrollable_settings_frame(self):
        frame = ttk.Frame(self.settings_frame)
        canvas_bg = self._get_ttk_background()

        canvas = tk.Canvas(
            frame,
            highlightthickness=0,
            borderwidth=0,
            background=canvas_bg,
        )
        scrollbar = ttk.Scrollbar(frame, orient="vertical", command=canvas.yview)
        content = ttk.Frame(canvas)

        frame.grid_rowconfigure(0, weight=1)
        frame.grid_columnconfigure(0, weight=1)

        content_window = canvas.create_window((0, 0), window=content, anchor="nw")
        canvas.configure(yscrollcommand=scrollbar.set)

        canvas.grid(row=0, column=0, sticky="nsew")
        scrollbar.grid(row=0, column=1, sticky="ns")

        def _toggle_scrollbar(_event=None):
            bbox = canvas.bbox("all")
            content_height = (bbox[3] - bbox[1]) if bbox else 0
            needs_scroll = content_height > max(canvas.winfo_height(), 1) + 2
            if needs_scroll:
                if not scrollbar.winfo_ismapped():
                    scrollbar.grid()
            else:
                if scrollbar.winfo_ismapped():
                    scrollbar.grid_remove()
                canvas.yview_moveto(0.0)

        def _sync_scrollregion(_event=None):
            canvas.configure(scrollregion=canvas.bbox("all"))
            _toggle_scrollbar()

        def _fit_content_width(event):
            canvas.itemconfigure(content_window, width=event.width)
            _toggle_scrollbar()

        def _on_mousewheel(event):
            if scrollbar.winfo_ismapped() and event.delta:
                canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")

        content.bind("<Configure>", _sync_scrollregion)
        canvas.bind("<Configure>", _fit_content_width)
        canvas.bind("<MouseWheel>", _on_mousewheel)
        content.bind("<MouseWheel>", _on_mousewheel)
        scrollbar.grid_remove()
        frame.after_idle(_toggle_scrollbar)

        return frame, content
    
    def create_ui_frame(self):
        """UI ayarları frame'i"""
        frame = ttk.Frame(self.settings_frame)
        
        # Theme
        ttk.Label(frame, text="Theme:").grid(row=0, column=0, sticky="w", padx=10, pady=5)
        theme_var = tk.StringVar(value=self._normalize_theme_value(settings_manager.get_setting('theme')))
        theme_combo = ttk.Combobox(frame, textvariable=theme_var, values=list(self.AVAILABLE_THEMES), width=20, state="readonly")
        theme_combo.grid(row=0, column=1, padx=10, pady=5)
        self.settings_vars['theme'] = theme_var
        
        # Font
        ttk.Label(frame, text="Font Family:").grid(row=1, column=0, sticky="w", padx=10, pady=5)
        font_var = tk.StringVar(value=settings_manager.get_setting('font_family'))
        font_combo = ttk.Combobox(frame, textvariable=font_var, values=["Consolas", "Courier New", "Monaco", "Fira Code"], width=20)
        font_combo.grid(row=1, column=1, padx=10, pady=5)
        self.settings_vars['font_family'] = font_var
        
        # Font Size - DÜZELTİLMİŞ
        ttk.Label(frame, text="Font Size:").grid(row=2, column=0, sticky="w", padx=10, pady=5)
        font_size_var = tk.IntVar(value=settings_manager.get_setting('font_size'))
        font_size_spin = ttk.Spinbox(frame, from_=8, to=24, textvariable=font_size_var, width=18)
        font_size_spin.grid(row=2, column=1, padx=10, pady=5)
        self.settings_vars['font_size'] = font_size_var
        
        # Word Wrap
        word_wrap_var = tk.BooleanVar(value=settings_manager.get_setting('word_wrap'))
        word_wrap_cb = ttk.Checkbutton(frame, text="Word Wrap", variable=word_wrap_var)
        word_wrap_cb.grid(row=3, column=0, columnspan=2, sticky="w", padx=10, pady=5)
        self.settings_vars['word_wrap'] = word_wrap_var
        
        # Line Numbers
        line_numbers_var = tk.BooleanVar(value=settings_manager.get_setting('line_numbers'))
        line_numbers_cb = ttk.Checkbutton(frame, text="Show Line Numbers", variable=line_numbers_var)
        line_numbers_cb.grid(row=4, column=0, columnspan=2, sticky="w", padx=10, pady=5)
        self.settings_vars['line_numbers'] = line_numbers_var
        
        return frame
    
    def create_ai_frame(self):
        """AI ayarları frame'i"""
        frame, content = self._create_scrollable_settings_frame()

        # Default Context Length
        ttk.Label(content, text="Default Context Length:").grid(row=0, column=0, sticky="w", padx=10, pady=5)
        ctx_var = tk.IntVar(value=settings_manager.get_setting('ai_context_length', 16000))
        ctx_spin = ttk.Spinbox(content, from_=1024, to=262144, textvariable=ctx_var, width=18)
        ctx_spin.grid(row=0, column=1, padx=10, pady=5)
        self.settings_vars['ai_context_length'] = ctx_var

        # Max Tokens - DÜZELTİLMİŞ
        ttk.Label(content, text="Default Max Tokens:").grid(row=1, column=0, sticky="w", padx=10, pady=5)
        tokens_var = tk.IntVar(value=settings_manager.get_setting('ai_max_tokens', 4096))
        tokens_spin = ttk.Spinbox(content, from_=256, to=65536, textvariable=tokens_var, width=18)
        tokens_spin.grid(row=1, column=1, padx=10, pady=5)
        self.settings_vars['ai_max_tokens'] = tokens_var

        ttk.Label(content, text="Prompt Fidelity:").grid(row=2, column=0, sticky="w", padx=10, pady=5)
        fidelity_var = tk.StringVar(value=settings_manager.get_setting('ai_prompt_fidelity_mode', 'balanced'))
        fidelity_combo = ttk.Combobox(content, textvariable=fidelity_var, values=["balanced", "high_fidelity"], width=18)
        fidelity_combo.grid(row=2, column=1, padx=10, pady=5, sticky="w")
        self.settings_vars['ai_prompt_fidelity_mode'] = fidelity_var

        # Auto Apply
        auto_apply_var = tk.BooleanVar(value=settings_manager.get_setting('auto_apply'))
        auto_apply_cb = ttk.Checkbutton(content, text="Auto Apply AI Commands", variable=auto_apply_var)
        auto_apply_cb.grid(row=3, column=0, columnspan=2, sticky="w", padx=10, pady=5)
        self.settings_vars['auto_apply'] = auto_apply_var

        # Real-time Updates - DÜZELTİLMİŞ
        ttk.Label(content, text="Real-time Updates (chunks):").grid(row=4, column=0, sticky="w", padx=10, pady=5)
        updates_var = tk.IntVar(value=settings_manager.get_setting('realtime_updates'))
        updates_spin = ttk.Spinbox(content, from_=1, to=10, textvariable=updates_var, width=18)
        updates_spin.grid(row=4, column=1, padx=10, pady=5)
        self.settings_vars['realtime_updates'] = updates_var

        ttk.Label(content, text="Anthropic Speed:").grid(row=5, column=0, sticky="w", padx=10, pady=5)
        anthropic_speed_var = tk.StringVar(value=settings_manager.get_setting('anthropic_speed', 'standard'))
        anthropic_speed_combo = ttk.Combobox(content, textvariable=anthropic_speed_var, values=["standard", "fast"], width=18)
        anthropic_speed_combo.grid(row=5, column=1, padx=10, pady=5, sticky="w")
        self.settings_vars['anthropic_speed'] = anthropic_speed_var

        cache_var = tk.BooleanVar(value=settings_manager.get_setting('anthropic_cache_system', True))
        cache_cb = ttk.Checkbutton(content, text="Anthropic: cache system prompt", variable=cache_var)
        cache_cb.grid(row=6, column=0, columnspan=2, sticky="w", padx=10, pady=5)
        self.settings_vars['anthropic_cache_system'] = cache_var

        ttk.Label(content, text="Anthropic Cache Mode:").grid(row=7, column=0, sticky="w", padx=10, pady=5)
        anth_cache_mode_var = tk.StringVar(value=settings_manager.get_setting('anthropic_cache_mode', 'auto'))
        anth_cache_mode_combo = ttk.Combobox(
            content,
            textvariable=anth_cache_mode_var,
            values=["off", "system", "auto", "aggressive"],
            width=18,
        )
        anth_cache_mode_combo.grid(row=7, column=1, padx=10, pady=5, sticky="w")
        self.settings_vars['anthropic_cache_mode'] = anth_cache_mode_var

        ttk.Label(content, text="Anthropic Cache TTL (e.g. 5m):").grid(row=8, column=0, sticky="w", padx=10, pady=5)
        anth_cache_ttl_var = tk.StringVar(value=settings_manager.get_setting('anthropic_cache_ttl', ''))
        anth_cache_ttl_entry = ttk.Entry(content, textvariable=anth_cache_ttl_var, width=22)
        anth_cache_ttl_entry.grid(row=8, column=1, padx=10, pady=5, sticky="w")
        self.settings_vars['anthropic_cache_ttl'] = anth_cache_ttl_var

        ttk.Label(content, text="Anthropic Cache Min Chars:").grid(row=9, column=0, sticky="w", padx=10, pady=5)
        anth_cache_min_chars_var = tk.IntVar(value=settings_manager.get_setting('anthropic_cache_min_chars', 256))
        anth_cache_min_chars_spin = ttk.Spinbox(content, from_=32, to=50000, textvariable=anth_cache_min_chars_var, width=18)
        anth_cache_min_chars_spin.grid(row=9, column=1, padx=10, pady=5, sticky="w")
        self.settings_vars['anthropic_cache_min_chars'] = anth_cache_min_chars_var

        ttk.Label(content, text="Anthropic Cached User Blocks:").grid(row=10, column=0, sticky="w", padx=10, pady=5)
        anth_cache_blocks_var = tk.IntVar(value=settings_manager.get_setting('anthropic_cache_max_user_messages', 2))
        anth_cache_blocks_spin = ttk.Spinbox(content, from_=0, to=20, textvariable=anth_cache_blocks_var, width=18)
        anth_cache_blocks_spin.grid(row=10, column=1, padx=10, pady=5, sticky="w")
        self.settings_vars['anthropic_cache_max_user_messages'] = anth_cache_blocks_var

        ttk.Label(content, text="Kimi API Flavor:").grid(row=11, column=0, sticky="w", padx=10, pady=5)
        kimi_flavor_var = tk.StringVar(value=settings_manager.get_setting('kimi_api_flavor', 'openai_chat'))
        kimi_flavor_combo = ttk.Combobox(
            content,
            textvariable=kimi_flavor_var,
            values=["openai_chat", "openai_responses", "compat_responses"],
            width=18,
        )
        kimi_flavor_combo.grid(row=11, column=1, padx=10, pady=5, sticky="w")
        self.settings_vars['kimi_api_flavor'] = kimi_flavor_var

        problems_ctx_var = tk.BooleanVar(value=settings_manager.get_setting('include_problems_in_ai_context', True))
        problems_ctx_cb = ttk.Checkbutton(content, text="Include Problems in AI context", variable=problems_ctx_var)
        problems_ctx_cb.grid(row=12, column=0, columnspan=2, sticky="w", padx=10, pady=5)
        self.settings_vars['include_problems_in_ai_context'] = problems_ctx_var

        # Interactive Options (DeepSeek style)
        interactive_var = tk.BooleanVar(value=settings_manager.get_setting('interactive_options_enabled', True))
        interactive_cb = ttk.Checkbutton(content, text="Enable Interactive Options (DeepSeek style)", variable=interactive_var)
        interactive_cb.grid(row=13, column=0, columnspan=2, sticky="w", padx=10, pady=5)
        self.settings_vars['interactive_options_enabled'] = interactive_var

        ttk.Separator(content, orient="horizontal").grid(row=14, column=0, columnspan=2, sticky="ew", padx=10, pady=10)

        remote_auto_model_var = tk.BooleanVar(value=settings_manager.get_setting('remote_auto_model_enabled', True))
        remote_auto_model_cb = ttk.Checkbutton(content, text="Enable website-managed Auto Model", variable=remote_auto_model_var)
        remote_auto_model_cb.grid(row=15, column=0, columnspan=2, sticky="w", padx=10, pady=5)
        self.settings_vars['remote_auto_model_enabled'] = remote_auto_model_var

        ttk.Label(content, text="Remote Auto Model Temperature:").grid(row=16, column=0, sticky="w", padx=10, pady=5)
        remote_temp_var = tk.DoubleVar(value=float(settings_manager.get_setting('remote_auto_model_temperature', 0.1)))
        remote_temp_spin = ttk.Spinbox(content, from_=0.0, to=1.0, increment=0.05, textvariable=remote_temp_var, width=18)
        remote_temp_spin.grid(row=16, column=1, padx=10, pady=5, sticky="w")
        self.settings_vars['remote_auto_model_temperature'] = remote_temp_var

        remote_guest_var = tk.BooleanVar(value=settings_manager.get_setting('remote_guest_mode_enabled', True))
        remote_guest_cb = ttk.Checkbutton(content, text="Allow guest fallback for remote config", variable=remote_guest_var)
        remote_guest_cb.grid(row=17, column=0, columnspan=2, sticky="w", padx=10, pady=5)
        self.settings_vars['remote_guest_mode_enabled'] = remote_guest_var
        
        return frame
    
    def create_run_frame(self):
        """Run ayarları frame'i"""
        frame = ttk.Frame(self.settings_frame)
        
        # Python Command
        ttk.Label(frame, text="Python Command:").grid(row=0, column=0, sticky="w", padx=10, pady=5)
        python_var = tk.StringVar(value=settings_manager.get_setting('python_command'))
        python_entry = ttk.Entry(frame, textvariable=python_var, width=30)
        python_entry.grid(row=0, column=1, padx=10, pady=5)
        self.settings_vars['python_command'] = python_var
        
        # Node Command
        ttk.Label(frame, text="Node.js Command:").grid(row=1, column=0, sticky="w", padx=10, pady=5)
        node_var = tk.StringVar(value=settings_manager.get_setting('node_command'))
        node_entry = ttk.Entry(frame, textvariable=node_var, width=30)
        node_entry.grid(row=1, column=1, padx=10, pady=5)
        self.settings_vars['node_command'] = node_var
        
        # Auto Run on Save
        auto_run_var = tk.BooleanVar(value=settings_manager.get_setting('auto_run_on_save'))
        auto_run_cb = ttk.Checkbutton(frame, text="Auto Run on Save", variable=auto_run_var)
        auto_run_cb.grid(row=2, column=0, columnspan=2, sticky="w", padx=10, pady=5)
        self.settings_vars['auto_run_on_save'] = auto_run_var
        
        return frame
    
    def create_file_frame(self):
        """File ayarları frame'i"""
        frame = ttk.Frame(self.settings_frame)
        
        # Auto Save
        auto_save_var = tk.BooleanVar(value=settings_manager.get_setting('auto_save'))
        auto_save_cb = ttk.Checkbutton(frame, text="Auto Save", variable=auto_save_var)
        auto_save_cb.grid(row=0, column=0, columnspan=2, sticky="w", padx=10, pady=5)
        self.settings_vars['auto_save'] = auto_save_var
        
        # Auto Save Interval - DÜZELTİLMİŞ
        ttk.Label(frame, text="Auto Save Interval (seconds):").grid(row=1, column=0, sticky="w", padx=10, pady=5)
        interval_var = tk.IntVar(value=settings_manager.get_setting('auto_save_interval'))
        interval_spin = ttk.Spinbox(frame, from_=10, to=300, textvariable=interval_var, width=18)
        interval_spin.grid(row=1, column=1, padx=10, pady=5)
        self.settings_vars['auto_save_interval'] = interval_var
        
        # Tab Size - DÜZELTİLMİŞ
        ttk.Label(frame, text="Tab Size:").grid(row=2, column=0, sticky="w", padx=10, pady=5)
        tab_var = tk.IntVar(value=settings_manager.get_setting('tab_size'))
        tab_spin = ttk.Spinbox(frame, from_=2, to=8, textvariable=tab_var, width=18)
        tab_spin.grid(row=2, column=1, padx=10, pady=5)
        self.settings_vars['tab_size'] = tab_var
        
        # Insert Spaces
        spaces_var = tk.BooleanVar(value=settings_manager.get_setting('insert_spaces'))
        spaces_cb = ttk.Checkbutton(frame, text="Insert Spaces Instead of Tabs", variable=spaces_var)
        spaces_cb.grid(row=3, column=0, columnspan=2, sticky="w", padx=10, pady=5)
        self.settings_vars['insert_spaces'] = spaces_var
        
        return frame
    
    def create_lsp_frame(self):
        """LSP ayarları frame'i"""
        frame = ttk.Frame(self.settings_frame)
        status_background = self._get_ttk_background()
        
        # LSP Enabled
        lsp_var = tk.BooleanVar(value=settings_manager.get_setting('lsp_enabled'))
        lsp_cb = ttk.Checkbutton(frame, text="Enable Language Server Protocol", variable=lsp_var)
        lsp_cb.grid(row=0, column=0, columnspan=2, sticky="w", padx=10, pady=5)
        self.settings_vars['lsp_enabled'] = lsp_var
        
        # Python LSP
        ttk.Label(frame, text="Python LSP Server:").grid(row=1, column=0, sticky="w", padx=10, pady=5)
        python_lsp_var = tk.StringVar(value=settings_manager.get_setting('python_lsp'))
        python_lsp_combo = ttk.Combobox(frame, textvariable=python_lsp_var, values=["pylsp", "pylsp-ms", "jedi-language-server"], width=30)
        python_lsp_combo.grid(row=1, column=1, padx=10, pady=5)
        self.settings_vars['python_lsp'] = python_lsp_var
        python_lsp_status = tk.Label(
            frame,
            text="",
            background=status_background,
            foreground="#666666",
            anchor="w",
            justify="left",
            wraplength=430,
            font=("Arial", 9),
        )
        python_lsp_status.grid(row=2, column=1, sticky="w", padx=10, pady=(0, 5))
        python_lsp_var.trace_add("write", lambda *_args: self._update_lsp_status_label(python_lsp_status, "python", python_lsp_var.get()))
        self._update_lsp_status_label(python_lsp_status, "python", python_lsp_var.get())
        
        # JavaScript LSP
        ttk.Label(frame, text="JavaScript LSP Server:").grid(row=3, column=0, sticky="w", padx=10, pady=5)
        js_lsp_var = tk.StringVar(value=settings_manager.get_setting('javascript_lsp'))
        js_lsp_combo = ttk.Combobox(frame, textvariable=js_lsp_var, values=["typescript-language-server", "eslint-language-server"], width=30)
        js_lsp_combo.grid(row=3, column=1, padx=10, pady=5)
        self.settings_vars['javascript_lsp'] = js_lsp_var
        js_lsp_status = tk.Label(
            frame,
            text="",
            background=status_background,
            foreground="#666666",
            anchor="w",
            justify="left",
            wraplength=430,
            font=("Arial", 9),
        )
        js_lsp_status.grid(row=4, column=1, sticky="w", padx=10, pady=(0, 5))
        js_lsp_var.trace_add("write", lambda *_args: self._update_lsp_status_label(js_lsp_status, "javascript", js_lsp_var.get()))
        self._update_lsp_status_label(js_lsp_status, "javascript", js_lsp_var.get())

        spell_available = is_spellcheck_available()
        spell_var = tk.BooleanVar(value=settings_manager.get_setting('spellcheck_enabled', False) if spell_available else False)
        spell_label = "Enable Spell Check (comments & strings)"
        if not spell_available:
            spell_label += " [wordfreq not installed]"
        spell_cb = ttk.Checkbutton(frame, text=spell_label, variable=spell_var)
        spell_cb.grid(row=5, column=0, columnspan=2, sticky="w", padx=10, pady=8)
        self.settings_vars['spellcheck_enabled'] = spell_var

        ttk.Label(frame, text="Spell Check Mode:").grid(row=6, column=0, sticky="w", padx=10, pady=5)
        spell_mode_var = tk.StringVar(value=settings_manager.get_setting('spellcheck_mode', "comments_strings"))
        spell_mode_combo = ttk.Combobox(frame, textvariable=spell_mode_var, values=["comments_strings", "all_text"], width=30)
        spell_mode_combo.grid(row=6, column=1, padx=10, pady=5)
        self.settings_vars['spellcheck_mode'] = spell_mode_var

        ttk.Label(frame, text="Spell Check Sensitivity:").grid(row=7, column=0, sticky="w", padx=10, pady=5)
        spell_thr_var = tk.DoubleVar(value=float(settings_manager.get_setting('spellcheck_threshold', 3.0)))
        spell_thr_spin = ttk.Spinbox(frame, from_=1.5, to=5.0, increment=0.1, textvariable=spell_thr_var, width=18)
        spell_thr_spin.grid(row=7, column=1, padx=10, pady=5, sticky="w")
        self.settings_vars['spellcheck_threshold'] = spell_thr_var

        ruff_var = tk.BooleanVar(value=settings_manager.get_setting('ruff_enabled', True))
        ruff_cb = ttk.Checkbutton(frame, text="Enable Ruff (lint)", variable=ruff_var)
        ruff_cb.grid(row=8, column=0, columnspan=2, sticky="w", padx=10, pady=5)
        self.settings_vars['ruff_enabled'] = ruff_var

        pyright_var = tk.BooleanVar(value=settings_manager.get_setting('pyright_enabled', True))
        pyright_cb = ttk.Checkbutton(frame, text="Enable Pyright (type check)", variable=pyright_var)
        pyright_cb.grid(row=9, column=0, columnspan=2, sticky="w", padx=10, pady=5)
        self.settings_vars['pyright_enabled'] = pyright_var

        if not spell_available:
            spell_cb.state(["disabled"])
            spell_mode_combo.state(["disabled"])
            spell_thr_spin.state(["disabled"])

        on_type_var = tk.BooleanVar(value=settings_manager.get_setting('python_analysis_on_type', False))
        on_type_cb = ttk.Checkbutton(frame, text="Run analysis while typing", variable=on_type_var)
        on_type_cb.grid(row=10, column=0, columnspan=2, sticky="w", padx=10, pady=5)
        self.settings_vars['python_analysis_on_type'] = on_type_var

        on_save_var = tk.BooleanVar(value=settings_manager.get_setting('python_analysis_on_save', True))
        on_save_cb = ttk.Checkbutton(frame, text="Run analysis on save", variable=on_save_var)
        on_save_cb.grid(row=11, column=0, columnspan=2, sticky="w", padx=10, pady=5)
        self.settings_vars['python_analysis_on_save'] = on_save_var
        
        return frame
    
    def create_network_frame(self):
        """Network ayarları frame'i"""
        frame = ttk.Frame(self.settings_frame)
        
        # Ollama Host
        ttk.Label(frame, text="Ollama Host:").grid(row=0, column=0, sticky="w", padx=10, pady=5)
        host_var = tk.StringVar(value=settings_manager.get_setting('ollama_host'))
        host_entry = ttk.Entry(frame, textvariable=host_var, width=30)
        host_entry.grid(row=0, column=1, padx=10, pady=5)
        self.settings_vars['ollama_host'] = host_var
        
        # Ollama Port - DÜZELTİLMİŞ
        ttk.Label(frame, text="Ollama Port:").grid(row=1, column=0, sticky="w", padx=10, pady=5)
        port_var = tk.IntVar(value=settings_manager.get_setting('ollama_port'))
        port_spin = ttk.Spinbox(frame, from_=1000, to=65535, textvariable=port_var, width=18)
        port_spin.grid(row=1, column=1, padx=10, pady=5)
        self.settings_vars['ollama_port'] = port_var
        
        ttk.Label(frame, text="Network Timeout (seconds):").grid(row=2, column=0, sticky="w", padx=10, pady=5)
        timeout_var = tk.IntVar(value=settings_manager.get_setting('network_timeout', 30))
        timeout_spin = ttk.Spinbox(frame, from_=5, to=300, textvariable=timeout_var, width=18)
        timeout_spin.grid(row=2, column=1, padx=10, pady=5)
        self.settings_vars['network_timeout'] = timeout_var
        
        return frame
    
    def create_performance_frame(self):
        """Performance ayarları frame'i"""
        frame = ttk.Frame(self.settings_frame)
        content = frame

        def apply_large_context_preset(analyze_large_files: bool, limit_mb: int):
            large_analysis_var.set(analyze_large_files)
            large_limit_var.set(limit_mb)
        
        # Performance Mode
        ttk.Label(content, text="Performance Mode:", font=("Arial", 10, "bold")).grid(row=0, column=0, sticky="w", padx=10, pady=10)
        
        perf_mode_var = tk.StringVar(value=settings_manager.get_setting('performance_mode', 'balanced'))
        perf_modes = ["Fast", "Balanced", "Full-Featured"]
        perf_combo = ttk.Combobox(content, textvariable=perf_mode_var, values=perf_modes, width=20)
        perf_combo.grid(row=0, column=1, sticky="w", padx=10, pady=10)
        self.settings_vars['performance_mode'] = perf_mode_var
        
        # Separator
        ttk.Separator(content, orient="horizontal").grid(row=1, column=0, columnspan=2, sticky="ew", padx=10, pady=10)
        
        ttk.Label(content, text="Terminal Controls:", font=("Arial", 10, "bold")).grid(row=2, column=0, columnspan=2, sticky="w", padx=10, pady=5)

        terminal_var = tk.BooleanVar(value=settings_manager.get_setting('enable_terminal_commands', True))
        terminal_cb = ttk.Checkbutton(content, text="Enable Terminal Commands", variable=terminal_var)
        terminal_cb.grid(row=3, column=0, columnspan=2, sticky="w", padx=10, pady=5)
        self.settings_vars['enable_terminal_commands'] = terminal_var

        approval_var = tk.BooleanVar(value=settings_manager.get_setting('terminal_command_approval_required', False))
        approval_cb = ttk.Checkbutton(content, text="Require approval for AI terminal commands", variable=approval_var)
        approval_cb.grid(row=4, column=0, columnspan=2, sticky="w", padx=28, pady=5)
        self.settings_vars['terminal_command_approval_required'] = approval_var
        ttk.Label(
            content,
            text="Bu sekmede sadece runtime'da gercekten enforce edilen tool izinleri gosterilir.",
            foreground="#666666",
            wraplength=430,
            justify="left",
        ).grid(row=5, column=0, columnspan=2, sticky="w", padx=10, pady=(0, 5))
        
        # Separator
        ttk.Separator(content, orient="horizontal").grid(row=6, column=0, columnspan=2, sticky="ew", padx=10, pady=10)

        # Project Context Large File Analysis
        ttk.Label(content, text="Project Context Analysis:", font=("Arial", 10, "bold")).grid(row=7, column=0, columnspan=2, sticky="w", padx=10, pady=5)

        large_analysis_var = tk.BooleanVar(value=settings_manager.get_setting('project_context_analyze_large_files', False))
        large_analysis_cb = ttk.Checkbutton(
            content,
            text="Buyuk dosyalari AI proje baglami icin kismi tara (daha yavas)",
            variable=large_analysis_var,
        )
        large_analysis_cb.grid(row=8, column=0, columnspan=2, sticky="w", padx=10, pady=5)
        self.settings_vars['project_context_analyze_large_files'] = large_analysis_var
        self.create_tooltip(
            large_analysis_cb,
            "Kapaliysa limit ustu dosyalar atlanir. Aciksa sadece ilk kisim okunur; AI baglami zenginlesir ama tarama yavaslar.",
        )

        large_limit_label = ttk.Label(content, text="Buyuk dosya analiz limiti (MB):")
        large_limit_label.grid(row=9, column=0, sticky="w", padx=10, pady=5)
        large_limit_var = tk.IntVar(value=settings_manager.get_setting('project_context_max_content_analysis_mb', 2))
        large_limit_spin = ttk.Spinbox(content, from_=1, to=100, textvariable=large_limit_var, width=18)
        large_limit_spin.grid(row=9, column=1, padx=10, pady=5)
        self.settings_vars['project_context_max_content_analysis_mb'] = large_limit_var
        self.create_tooltip(
            large_limit_label,
            "Proje baglami kurulurken dosya basina okunacak azami kisim. Dusuk tutmak hiz kazandirir.",
        )
        self.create_tooltip(
            large_limit_spin,
            "1-100 MB arasi. Bu deger sadece AI proje baglami icin okunacak ust siniri belirler.",
        )

        ttk.Label(
            content,
            text="Kapaliysa limit ustu dosyalar atlanir. Aciksa sadece ilk parca analiz edilir; kalite ve hiz dengesi burada yonetilir.",
            foreground="#666666",
            wraplength=430,
            justify="left",
        ).grid(row=10, column=0, columnspan=2, sticky="w", padx=10, pady=(0, 5))

        recommended_frame = ttk.LabelFrame(content, text="Recommended Defaults")
        recommended_frame.grid(row=11, column=0, columnspan=2, sticky="ew", padx=10, pady=(8, 5))

        ttk.Label(
            recommended_frame,
            text="Hiz odakli: buyuk dosya analizi kapali, limit 2 MB.",
            foreground="#666666",
        ).grid(row=0, column=0, sticky="w", padx=10, pady=(6, 2))
        ttk.Button(
            recommended_frame,
            text="Use Fast Default",
            command=lambda: apply_large_context_preset(False, 2),
        ).grid(row=0, column=1, sticky="e", padx=10, pady=(6, 2))

        ttk.Label(
            recommended_frame,
            text="Kalite dengeli: buyuk dosya analizi acik, limit 4 MB.",
            foreground="#666666",
        ).grid(row=1, column=0, sticky="w", padx=10, pady=2)
        ttk.Button(
            recommended_frame,
            text="Use Balanced Default",
            command=lambda: apply_large_context_preset(True, 4),
        ).grid(row=1, column=1, sticky="e", padx=10, pady=2)

        ttk.Label(
            recommended_frame,
            text="400MB+ buyuk artifact iceren projelerde once Fast, kalite eksigi gorursen Balanced dene.",
            foreground="#666666",
            wraplength=430,
            justify="left",
        ).grid(row=2, column=0, columnspan=2, sticky="w", padx=10, pady=(2, 6))
        
        return frame
    
    def create_autonomy_frame(self):
        """AI Autonomy ayarları frame'i"""
        frame, content = self._create_scrollable_settings_frame()
        
        # Title
        ttk.Label(content, text="🤖 AI Autonomy Settings", font=("Arial", 12, "bold")).grid(
            row=0, column=0, columnspan=2, sticky="w", padx=10, pady=10)
        
        # 1. Auto-Fix
        ttk.Label(content, text="1. Auto-Fix", font=("Arial", 10, "bold")).grid(
            row=1, column=0, sticky="w", padx=10, pady=5)
        
        auto_fix_var = tk.BooleanVar(value=settings_manager.get_setting('ai_autonomy_auto_fix', True))
        auto_fix_cb = ttk.Checkbutton(content, text="AI can auto-fix errors", variable=auto_fix_var)
        auto_fix_cb.grid(row=2, column=0, columnspan=2, sticky="w", padx=20, pady=2)
        self.settings_vars['ai_autonomy_auto_fix'] = auto_fix_var
        
        ttk.Label(content, text="Confidence Threshold:").grid(row=3, column=0, sticky="w", padx=20, pady=2)
        auto_fix_thresh_var = tk.DoubleVar(value=settings_manager.get_setting('ai_autonomy_auto_fix_threshold', 0.75))
        auto_fix_thresh_scale = ttk.Scale(content, from_=0.0, to=1.0, variable=auto_fix_thresh_var, orient="horizontal", length=150)
        auto_fix_thresh_scale.grid(row=3, column=1, padx=10, pady=2)
        self.settings_vars['ai_autonomy_auto_fix_threshold'] = auto_fix_thresh_var
        
        # Separator
        ttk.Separator(content, orient="horizontal").grid(row=4, column=0, columnspan=2, sticky="ew", padx=10, pady=10)
        
        # 2-9. Other autonomy features
        autonomy_features = [
            ('ai_autonomy_test_strategy', "2. Test Strategy Selection", "AI chooses test types"),
            ('ai_autonomy_review_depth', "3. Code Review Depth", "AI decides review thoroughness"),
            ('ai_autonomy_refactor_timing', "4. Refactoring Timing", "AI decides when to refactor"),
            ('ai_autonomy_doc_generation', "5. Documentation Level", "AI decides docstring detail"),
            ('ai_autonomy_import_management', "6. Import Management", "AI manages imports automatically"),
            ('ai_autonomy_optimization', "7. Optimization Level", "AI chooses optimization level"),
            ('ai_autonomy_security_level', "8. Security Audit Level", "AI decides security check depth"),
            ('ai_autonomy_context_selection', "9. Context Management", "AI selects relevant files"),
        ]
        
        row = 5
        for setting_key, label, description in autonomy_features:
            ttk.Label(content, text=label, font=("Arial", 10, "bold")).grid(
                row=row, column=0, sticky="w", padx=10, pady=2)
            
            var = tk.BooleanVar(value=settings_manager.get_setting(setting_key, True))
            cb = ttk.Checkbutton(content, text=description, variable=var)
            cb.grid(row=row+1, column=0, columnspan=2, sticky="w", padx=20, pady=2)
            self.settings_vars[setting_key] = var
            
            row += 2
        
        # 10. Confidence Threshold & Full Control
        ttk.Separator(content, orient="horizontal").grid(row=row, column=0, columnspan=2, sticky="ew", padx=10, pady=10)
        row += 1
        
        ttk.Label(content, text="10. Confidence Threshold", font=("Arial", 10, "bold")).grid(
            row=row, column=0, sticky="w", padx=10, pady=5)
        
        ttk.Label(content, text="Minimum confidence for auto-execute:").grid(row=row+1, column=0, sticky="w", padx=20, pady=2)
        conf_thresh_var = tk.DoubleVar(value=settings_manager.get_setting('ai_autonomy_confidence_threshold', 0.70))
        conf_thresh_scale = ttk.Scale(content, from_=0.0, to=1.0, variable=conf_thresh_var, orient="horizontal", length=150)
        conf_thresh_scale.grid(row=row+1, column=1, padx=10, pady=2)
        self.settings_vars['ai_autonomy_confidence_threshold'] = conf_thresh_var
        
        full_control_var = tk.BooleanVar(value=settings_manager.get_setting('ai_autonomy_full_control', True))
        full_control_cb = ttk.Checkbutton(content, text="AI Full Control (no user confirmation)", variable=full_control_var)
        full_control_cb.grid(row=row+2, column=0, columnspan=2, sticky="w", padx=20, pady=5)
        self.settings_vars['ai_autonomy_full_control'] = full_control_var
        
        return frame
    
    def create_notifications_frame(self):
        """Bildirim ayarları frame'i"""
        frame = ttk.Frame(self.settings_frame)
        
        # Show Notifications
        notif_var = tk.BooleanVar(value=settings_manager.get_setting('show_notifications'))
        notif_cb = ttk.Checkbutton(frame, text="Show Notifications", variable=notif_var)
        notif_cb.grid(row=0, column=0, columnspan=2, sticky="w", padx=10, pady=5)
        self.settings_vars['show_notifications'] = notif_var
        
        # Sound Enabled
        sound_var = tk.BooleanVar(value=settings_manager.get_setting('sound_enabled'))
        sound_cb = ttk.Checkbutton(frame, text="Enable Sound", variable=sound_var)
        sound_cb.grid(row=1, column=0, columnspan=2, sticky="w", padx=10, pady=5)
        self.settings_vars['sound_enabled'] = sound_var
        
        # Notification Level
        ttk.Label(frame, text="Notification Level:").grid(row=2, column=0, sticky="w", padx=10, pady=5)
        level_var = tk.StringVar(value=settings_manager.get_setting('notification_level'))
        level_combo = ttk.Combobox(frame, textvariable=level_var, values=["error", "warning", "info", "debug"], width=20)
        level_combo.grid(row=2, column=1, padx=10, pady=5)
        self.settings_vars['notification_level'] = level_var
        
        return frame
    
    def create_bottom_buttons(self, parent):
        """Alt butonları oluştur - frame'i döndürür"""
        button_frame = ctk.CTkFrame(parent)
        
        # Sol butonlar frame (Apply, Reset, Export, Import)
        left_buttons = ctk.CTkFrame(button_frame, fg_color="transparent")
        left_buttons.pack(side="left", fill="y")
        
        # Sağ butonlar frame (Close)
        right_buttons = ctk.CTkFrame(button_frame, fg_color="transparent")
        right_buttons.pack(side="right", fill="y")
        
        # Apply button
        apply_btn = ctk.CTkButton(
            left_buttons,
            text="✅ Apply",
            width=90,
            command=self.apply_settings,
            fg_color="#10a37f",
            hover_color="#0e8a6b"
        )
        apply_btn.pack(side="left", padx=3)
        
        # Reset button
        reset_btn = ctk.CTkButton(
            left_buttons,
            text="🔄 Reset",
            width=90,
            command=self.reset_settings,
            fg_color="#f59e0b",
            hover_color="#d97706"
        )
        reset_btn.pack(side="left", padx=3)
        
        # Export button
        export_btn = ctk.CTkButton(
            left_buttons,
            text="📤 Export",
            width=90,
            command=self.export_settings,
            fg_color="#8b5cf6",
            hover_color="#7c3aed"
        )
        export_btn.pack(side="left", padx=3)
        
        # Import button
        import_btn = ctk.CTkButton(
            left_buttons,
            text="📥 Import",
            width=90,
            command=self.import_settings,
            fg_color="#06b6d4",
            hover_color="#0891b2"
        )
        import_btn.pack(side="left", padx=3)
        
        # Close button
        close_btn = ctk.CTkButton(
            right_buttons,
            text="❌ Close",
            width=90,
            command=self.close_dialog,
            fg_color="#dc2626",
            hover_color="#b91c1c"
        )
        close_btn.pack(side="right", padx=3)
        
        return button_frame
    
    
    def apply_settings(self):
        """Ayarları uygula"""
        try:
            # Tüm değişkenleri al
            updates = {}
            for key, var in self.settings_vars.items():
                if hasattr(var, 'get'):
                    updates[key] = var.get()
                elif hasattr(var, 'variable'):
                    updates[key] = var.variable.get()

            try:
                model_name = updates.get("ai_model")
                ai_ctx_var = getattr(self, "ai_ctx_var", None)
                ctx_label = ai_ctx_var.get() if ai_ctx_var is not None and hasattr(ai_ctx_var, "get") else None
                if model_name and ctx_label:
                    s = str(ctx_label).strip().lower()
                    if s.endswith("k"):
                        s = s[:-1].strip()
                        ctx_tokens = int(s) * 1024
                    else:
                        ctx_tokens = int(s)
                    set_model_context_length(model_name, ctx_tokens)
            except Exception:
                pass
            try:
                model_name = updates.get("ai_model")
                ai_mt_var = getattr(self, "ai_mt_var", None)
                mt_label = ai_mt_var.get() if ai_mt_var is not None and hasattr(ai_mt_var, "get") else None
                if model_name and mt_label:
                    s = str(mt_label).strip().lower()
                    if s.endswith("k"):
                        s = s[:-1].strip()
                        mt_tokens = int(s) * 1024
                    else:
                        mt_tokens = int(s)
                    set_model_max_tokens(model_name, mt_tokens)
            except Exception:
                pass
            
            # Ayarları güncelle
            settings_manager.update_settings(updates)
            
            # Callback'i çağır
            if self.on_settings_changed:
                self.on_settings_changed(updates)
            
            messagebox.showinfo("Success", "Settings applied successfully!")
            
        except Exception as e:
            messagebox.showerror("Error", f"Failed to apply settings: {e}")
    
    def reset_settings(self):
        """Ayarları sıfırla"""
        if messagebox.askyesno("Reset Settings", "Are you sure you want to reset all settings to defaults?"):
            settings_manager.reset_to_defaults()
            
            # Dialog'u yenile
            self.close_dialog()
            self.show()
    
    def export_settings(self):
        """Ayarları dışa aktar"""
        file_path = filedialog.asksaveasfilename(
            title="Export Settings",
            defaultextension=".json",
            filetypes=[("JSON files", "*.json"), ("All files", "*.*")]
        )
        
        if file_path:
                if settings_manager.export_settings(file_path):
                    messagebox.showinfo("Success", f"Settings exported to {file_path}")
                else:
                    messagebox.showerror("Error", "Failed to export settings")
    
    def import_settings(self):
        """Ayarları içe aktar"""
        file_path = filedialog.askopenfilename(
            title="Import Settings",
            filetypes=[("JSON files", "*.json"), ("All files", "*.*")]
        )
        
        if file_path:
                if settings_manager.import_settings(file_path):
                    # Dialog'u yenile
                    self.close_dialog()
                    self.show()
                    messagebox.showinfo("Success", f"Settings imported from {file_path}")
                else:
                    messagebox.showerror("Error", "Failed to import settings")
    
    def close_dialog(self):
        """Dialog'u kapat"""
        if self.dialog:
            self.dialog.destroy()
            self.dialog = None
        # Clear reference from main window so it can be reopened
        if hasattr(self.parent, 'settings_dialog'):
            setattr(self.parent, 'settings_dialog', None)
    
    def create_tooltip(self, widget, text):
        """Tooltip oluştur"""
        state: dict[str, Any] = {"after_id": None, "tip": None}

        def show(event):
            state["after_id"] = None
            if state["tip"] is not None:
                try:
                    state["tip"].destroy()
                except Exception:
                    pass
                state["tip"] = None
            tip_parent = self.dialog if self.dialog is not None else widget
            tip = tk.Toplevel(tip_parent)
            tip.wm_overrideredirect(True)
            tip.attributes("-topmost", True)
            tip.wm_geometry(f"+{event.x_root+12}+{event.y_root+14}")
            label = tk.Label(tip, text=text, background="#111827", foreground="#f9fafb", relief="solid", borderwidth=1, font=("Arial", 9), padx=8, pady=4)
            label.pack()
            state["tip"] = tip

        def on_enter(event):
            if state["after_id"] is not None:
                try:
                    widget.after_cancel(state["after_id"])
                except Exception:
                    pass
                state["after_id"] = None
            state["after_id"] = widget.after(400, lambda e=event: show(e))

        def on_leave(event):
            if state["after_id"] is not None:
                try:
                    widget.after_cancel(state["after_id"])
                except Exception:
                    pass
                state["after_id"] = None
            if state["tip"] is not None:
                try:
                    state["tip"].destroy()
                except Exception:
                    pass
                state["tip"] = None

        widget.bind("<Enter>", on_enter, add="+")
        widget.bind("<Leave>", on_leave, add="+")
