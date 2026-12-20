"""
Modern Chat UI Components
Cursor/Trae/VS Code tarzında profesyonel chat arayüzü bileşenleri
"""

import tkinter as tk
import customtkinter as ctk
from typing import Optional, Any, List
from collections.abc import Callable
import re

# Compiled regex cache for _filter_ai_content performance
_FILTER_RE_THOUGHT = re.compile(r'<thought>(.*?)</thought>', re.DOTALL | re.IGNORECASE)
_FILTER_RE_TODO = re.compile(r'<TODO_LIST>.*?</TODO_LIST>', re.DOTALL | re.IGNORECASE)
_FILTER_RE_INVOKE = re.compile(r'<invoke[^>]*>.*?</invoke>', re.DOTALL | re.IGNORECASE)
_FILTER_RE_CALL = re.compile(r'<call[^>]*>.*?</call>', re.DOTALL | re.IGNORECASE)
_FILTER_RE_BLANK = re.compile(r'\s*\n\s*\n\s*\n+', re.DOTALL)
_FILTER_RE_AI_PREFIX = re.compile(r'^[\s]*AI:\s*', re.IGNORECASE)
_FILTER_RE_USER_PREFIX = re.compile(r'^[\s]*You:\s*', re.IGNORECASE)


def _filter_ai_content(content: str, role: str = "ai") -> str:
    """
    AI mesajlarındaki dahili XML etiketlerini filtrele.
    Thought içeriğini koruyarak göster, diğer etiketleri gizle.
    Kullanıcı mesajlarındaki 'You:' önekini de kaldır.
    """
    result = content

    # Thought içeriğini ayıkla ve formatla (etiketleri kaldır ama içeriği göster)
    def format_thought(match):
        thought_content = match.group(1).strip()
        if thought_content:
            return f"\n[Thinking] {thought_content}\n"
        return ""

    result = _FILTER_RE_THOUGHT.sub(format_thought, result)
    result = _FILTER_RE_TODO.sub('', result)
    result = _FILTER_RE_INVOKE.sub('', result)
    result = _FILTER_RE_CALL.sub('', result)
    result = _FILTER_RE_BLANK.sub('\n\n', result)

    # Başlangıçtaki rol öneklerini kaldır (artık mesaj balonunda gösteriliyor)
    if role == "ai":
        result = _FILTER_RE_AI_PREFIX.sub('', result)
    elif role == "user":
        result = _FILTER_RE_USER_PREFIX.sub('', result)

    # Başlangıç ve sondaki boşlukları temizle
    result = result.strip()

    return result


class ChatMessageBubble(ctk.CTkFrame):
    """
    Modern chat mesaj balonu bileşeni.
    Kullanıcı mesajları sağda, AI mesajları solda gösterilir.
    """
    
    def __init__(
        self,
        parent,
        role: str,
        content: str,
        message_id: Optional[int] = None,
        on_restore: Optional[Callable] = None,
        on_initial_layout_ready: Optional[Callable[[], None]] = None,
        **kwargs
    ):
        # Rol bazlı renk şeması
        self.role = role
        self.is_user = role == "user"
        
        # Arka plan renkleri
        if self.is_user:
            bg_color = "#2d2d2d"
            border_color = "#3d3d3d"
            text_color = "#f3f3f3"
        elif role == "ai":
            bg_color = "#1e1e1e"
            border_color = "#2d2d2d"
            text_color = "#d4d4d4"
        elif role == "error":
            bg_color = "#3d1f1f"
            border_color = "#5d2f2f"
            text_color = "#ff6b6b"
        elif role == "warning":
            bg_color = "#3d3015"
            border_color = "#5d4820"
            text_color = "#ffb74d"
        elif role == "system":
            bg_color = "#252525"
            border_color = "#353535"
            text_color = "#9a9a9a"
        else:
            bg_color = "#1e1e1e"
            border_color = "#2d2d2d"
            text_color = "#d4d4d4"
        
        super().__init__(
            parent,
            fg_color=bg_color,
            border_color=border_color,
            border_width=1,
            corner_radius=12,
            **kwargs
        )
        
        self.message_id = message_id
        self.on_restore = on_restore
        self._on_initial_layout_ready = on_initial_layout_ready
        self._initial_layout_reported = False
        self._is_expanded = False
        self._full_line_count = 1

        # İçerik çerçevesi
        self.content_frame = ctk.CTkFrame(self, fg_color="transparent")
        self.content_frame.pack(fill="both", expand=True, padx=12, pady=10)
        
        # Başlık satırı (rol ve aksiyonlar için)
        self.header_frame = ctk.CTkFrame(self.content_frame, fg_color="transparent")
        self.header_frame.pack(fill="x", pady=(0, 6))
        
        # Rol etiketi
        role_text = "You" if self.is_user else "AI" if role == "ai" else role.capitalize()
        role_font = ("Arial", 11, "bold") if self.is_user else ("Arial", 11)
        
        self.role_label = ctk.CTkLabel(
            self.header_frame,
            text=role_text,
            font=role_font,
            text_color=text_color
        )
        self.role_label.pack(side="left")

        # Expand/collapse butonu (başlangıçta gizli)
        self.expand_btn = ctk.CTkButton(
            self.header_frame,
            text="⬇",
            width=24,
            height=24,
            font=("Arial", 12),
            fg_color="transparent",
            hover_color="#3d3d3d",
            text_color="#8e8e8e",
            command=self._toggle_expand
        )

        # Restore butonu (sadece kullanıcı mesajları için)
        if self.is_user and on_restore:
            self.restore_btn = ctk.CTkButton(
                self.header_frame,
                text="↺",
                width=24,
                height=24,
                font=("Arial", 12),
                fg_color="transparent",
                hover_color="#3d3d3d",
                text_color="#8e8e8e",
                command=self._on_restore_click
            )
            self.restore_btn.pack(side="right")
        
        # Mesaj içeriği - XML etiketlerini ve rol öneklerini filtrele
        display_content = _filter_ai_content(content, role)
        
        # Text widget için frame (scroll bar için) - her zaman oluştur
        self.text_frame = ctk.CTkFrame(self.content_frame, fg_color="transparent")
        self.text_frame.pack(fill="both", expand=True)
        
        self.message_text = tk.Text(
            self.text_frame,
            wrap="word",
            font=("Arial", 11),
            bg=bg_color,
            fg=text_color,
            borderwidth=0,
            highlightthickness=0,
            padx=0,
            pady=0,
            height=1
        )
        self.message_text.pack(side="left", fill="both", expand=True)
        
        # Scroll bar ekle (başlangıçta gizli)
        self.scrollbar = ctk.CTkScrollbar(
            self.text_frame,
            command=self.message_text.yview,
            width=8
        )
        self.scrollbar.pack(side="right", fill="y")
        self.message_text.configure(yscrollcommand=self.scrollbar.set)
        
        # İçeriği dosya linkleriyle birlikte ekle
        self._insert_with_file_links(display_content)
        self.message_text.configure(state="disabled")
        
        # Yüksekliği içeriğe göre ayarla ve scroll bar gerekip gerekmediğini kontrol et
        # NOTE: defer initial height adjust to avoid update_idletasks storm during batch rebuild
        self._height_scheduled = False
        self.after(10, self._adjust_height_safe)
        # Parent genişliği değiştiğinde tekrar hesapla (debounce ile)
        self._configure_timer = None
        self.bind("<Configure>", self._on_configure_debounced)

    def _on_restore_click(self):
        # message_id 0 olabilir (ilk mesaj), bu yüzden None kontrolü yapılmalı
        if self.on_restore and self.message_id is not None:
            self.on_restore(self.message_id)

    def _toggle_expand(self):
        """Balon mesajı genişlet/daralt."""
        self._is_expanded = not self._is_expanded
        if hasattr(self, 'expand_btn'):
            self.expand_btn.configure(text="⬆" if self._is_expanded else "⬇")
        self._adjust_height_safe()

    def _insert_with_file_links(self, content: str):
        """İçeriği dosya linkleriyle birlikte text widget'a ekle"""
        import re
        
        # __file_updated__|dosya.txt|32__ veya __file_written__|dosya.txt__ formatını ara
        file_pattern = r'__file_(updated|written)__\|(.+?)\|(\d*)__'
        
        last_end = 0
        for match in re.finditer(file_pattern, content):
            # Eşleşmeden önceki düz metni ekle
            prefix = content[last_end:match.start()]
            if prefix:
                self.message_text.insert("end", prefix)
            
            _action = match.group(1)  # "updated" veya "written"
            filename = match.group(2)
            lines = match.group(3) or None  # written için boş olabilir
            
            # Link tag'ı oluştur
            tag_name = f"filelink_{filename}_{match.start()}"
            self.message_text.tag_configure(tag_name, foreground="#4a9eff", underline=False)
            
            # Link text'ini ekle
            if lines:
                link_text = f" {filename} (+{lines})"
            else:
                link_text = f" {filename}"
            
            self.message_text.tag_bind(tag_name, "<Button-1>", 
                lambda e, f=filename: self._on_file_link_click(f))
            self.message_text.tag_bind(tag_name, "<Enter>", 
                lambda e, t=tag_name: [self.message_text.tag_configure(t, foreground="#80bfff"), 
                                        self.message_text.configure(cursor="hand2")])
            self.message_text.tag_bind(tag_name, "<Leave>", 
                lambda e, t=tag_name: [self.message_text.tag_configure(t, foreground="#4a9eff"),
                                        self.message_text.configure(cursor="")])
            
            self.message_text.insert("end", link_text, tag_name)
            last_end = match.end()
        
        # Kalan metni ekle
        remaining = content[last_end:]
        if remaining:
            self.message_text.insert("end", remaining)
    
    def _on_file_link_click(self, filename: str):
        """Dosya linkine tıklandığında editörde aç"""
        # Ana pencereden file_manager'a eriş
        parent: Any = self.winfo_toplevel()
        if hasattr(parent, 'file_manager') and hasattr(parent, '_on_file_select'):
            full_path = parent.file_manager.get_full_path(filename)
            if full_path:
                parent._on_file_select(full_path)
    
    def get_data(self) -> dict:
        """Mesaj verisini AI context için dict olarak döndür"""
        try:
            content = self.message_text.get("1.0", "end-1c")
        except Exception:
            content = ""
        return {"role": self.role, "content": content}
    
    def _on_configure_debounced(self, event=None):
        """Parent resize event'ini debounce et; çok sık tetiklenmesin."""
        if self._configure_timer is not None:
            try:
                self.after_cancel(self._configure_timer)
            except Exception:
                pass
        self._configure_timer = self.after(200, self._adjust_height_safe)

    def _adjust_height_safe(self):
        """Text widget yüksekliğini içeriğe göre ayarla (batch/rebuild safe)."""
        self._height_scheduled = False
        try:
            try:
                idx = self.message_text.index("end-1c")
                if idx:
                    num_lines = int(idx.split(".")[0])
                else:
                    num_lines = 1
            except Exception:
                content = self.message_text.get("1.0", "end-1c")
                num_lines = content.count('\n') + 1
        except Exception:
            num_lines = 1

        try:
            self._full_line_count = num_lines
            MAX_LINES = 17

            if self._is_expanded:
                display_lines = num_lines
                if num_lines > MAX_LINES:
                    self.scrollbar.pack(side="right", fill="y")
                else:
                    self.scrollbar.pack_forget()
            else:
                if num_lines > MAX_LINES:
                    display_lines = MAX_LINES
                    self.scrollbar.pack(side="right", fill="y")
                else:
                    display_lines = num_lines
                    self.scrollbar.pack_forget()

            try:
                self.message_text.configure(height=display_lines)
            except Exception:
                pass

            if hasattr(self, 'expand_btn'):
                if num_lines > MAX_LINES:
                    self.expand_btn.pack(side="right", padx=(0, 4))
                else:
                    self.expand_btn.pack_forget()
        finally:
            if not self._initial_layout_reported:
                self._initial_layout_reported = True
                callback = self._on_initial_layout_ready
                if callable(callback):
                    try:
                        callback()
                    except Exception:
                        pass
    
    def append_content(self, text: str):
        """Mesaja içerik ekle (streaming için) - incremental O(1) append"""
        try:
            if not self.winfo_exists():
                return
        except tk.TclError:
            return
        except Exception:
            return

        try:
            self.message_text.configure(state="normal")

            # FAST PATH: just append new text without touching existing content.
            # Full re-filter is expensive (O(n) delete+insert); we only do it
            # when incoming text likely contains a split XML tag, or every N
            # chunks to keep the display clean.
            incremental = True
            self._append_counter = getattr(self, '_append_counter', 0) + 1
            if self._append_counter % 20 == 0:
                incremental = False
            elif '<' in text and not text.strip().endswith('>'):
                # possible broken XML tag boundary
                incremental = False
            elif any(tag in text for tag in ('<thought>', '</thought>', '<invoke', '</invoke>', '<TODO_LIST', '</TODO_LIST>')):
                incremental = False

            if incremental:
                self.message_text.insert("end", text)
            else:
                current_content = self.message_text.get("1.0", "end-1c")
                full_content = current_content + text
                display_text = _filter_ai_content(full_content, self.role)
                self.message_text.delete("1.0", "end")
                self.message_text.insert("1.0", display_text)

            self.message_text.configure(state="disabled")
            self.after(50, self._adjust_height_safe)
        except tk.TclError:
            pass


class CodeBlockWidget(ctk.CTkFrame):
    """
    Collapsible kod bloğu bileşeni.
    Başlık çubuğu + daraltılabilir kod alanı + aksiyon butonları.
    """
    
    LANGUAGE_COLORS = {
        "python": "#3b82f6",
        "javascript": "#f7df1e",
        "typescript": "#3178c6",
        "html": "#e34c26",
        "css": "#264de4",
        "json": "#5d5d5d",
        "sql": "#f29111",
        "bash": "#89e051",
        "powershell": "#012456",
        "php": "#777bb4",
        "java": "#007396",
        "cpp": "#00599c",
        "csharp": "#239120",
        "go": "#00add8",
        "rust": "#dea584",
        "ruby": "#cc342d",
    }
    
    def __init__(
        self,
        parent,
        code: str,
        language: str = "",
        on_apply: Optional[Callable] = None,
        on_insert: Optional[Callable] = None,
        on_append: Optional[Callable] = None,
        **kwargs
    ):
        super().__init__(parent, fg_color="transparent", **kwargs)
        
        self.code = code
        self.language = language.lower() if language else "text"
        self.on_apply = on_apply
        self.on_insert = on_insert
        self.on_append = on_append
        self.is_expanded = True
        
        # Ana konteyner
        self.container = ctk.CTkFrame(
            self,
            fg_color="#0d0d0d",
            border_color="#2d2d2d",
            border_width=1,
            corner_radius=8
        )
        self.container.pack(fill="both", expand=True)
        
        # Başlık çubuğu
        self._create_header()
        
        # Kod içeriği
        self._create_code_area()
        
        # İstatistikler
        self._update_stats()
    
    def _create_header(self):
        """Başlık çubuğu oluştur"""
        self.header = ctk.CTkFrame(self.container, fg_color="#1a1a1a", corner_radius=8)
        self.header.pack(fill="x", padx=1, pady=1)
        
        # Sol: Daralt/genişlet butonu + dil etiketi
        self.left_frame = ctk.CTkFrame(self.header, fg_color="transparent")
        self.left_frame.pack(side="left", padx=8, pady=6)
        
        # Toggle butonu
        self.toggle_btn = ctk.CTkButton(
            self.left_frame,
            text="▼",
            width=20,
            height=20,
            font=("Arial", 10),
            fg_color="transparent",
            hover_color="#2d2d2d",
            text_color="#9a9a9a",
            command=self._toggle_expand
        )
        self.toggle_btn.pack(side="left", padx=(0, 8))
        
        # Dil etiketi
        lang_color = self.LANGUAGE_COLORS.get(self.language, "#9a9a9a")
        self.lang_label = ctk.CTkLabel(
            self.left_frame,
            text=self.language.upper() if self.language else "TEXT",
            font=("Arial", 10, "bold"),
            text_color=lang_color
        )
        self.lang_label.pack(side="left")
        
        # İstatistikler (satır sayısı vb.)
        self.stats_label = ctk.CTkLabel(
            self.left_frame,
            text="",
            font=("Arial", 9),
            text_color="#666666"
        )
        self.stats_label.pack(side="left", padx=(8, 0))
        
        # Sağ: Aksiyon butonları
        self.right_frame = ctk.CTkFrame(self.header, fg_color="transparent")
        self.right_frame.pack(side="right", padx=8, pady=6)
        
        # Kopyala butonu
        self.copy_btn = ctk.CTkButton(
            self.right_frame,
            text="📋",
            width=28,
            height=24,
            font=("Arial", 11),
            fg_color="transparent",
            hover_color="#2d2d2d",
            text_color="#cccccc",
            command=self._copy_code
        )
        self.copy_btn.pack(side="left", padx=2)
        
        # Apply butonu (varsa)
        if self.on_apply:
            self.apply_btn = ctk.CTkButton(
                self.right_frame,
                text="Apply",
                width=60,
                height=24,
                font=("Arial", 9),
                fg_color="#10a37f",
                hover_color="#0e8a6b",
                text_color="white",
                command=self._on_apply_click
            )
            self.apply_btn.pack(side="left", padx=2)
        
        # Insert butonu (varsa)
        if self.on_insert:
            self.insert_btn = ctk.CTkButton(
                self.right_frame,
                text="Insert",
                width=60,
                height=24,
                font=("Arial", 9),
                fg_color="#3b82f6",
                hover_color="#2563eb",
                text_color="white",
                command=self._on_insert_click
            )
            self.insert_btn.pack(side="left", padx=2)
    
    def _create_code_area(self):
        """Kod gösterim alanı oluştur"""
        self.code_frame = ctk.CTkFrame(self.container, fg_color="#0d0d0d")
        self.code_frame.pack(fill="both", expand=True, padx=1, pady=(0, 1))

        # Kod text widget
        self.code_text = tk.Text(
            self.code_frame,
            wrap="none",
            font=("Consolas", 11),
            bg="#0d0d0d",
            fg="#d4d4d4",
            borderwidth=0,
            highlightthickness=0,
            padx=12,
            pady=10,
            height=1
        )
        self.code_text.pack(fill="both", expand=True)

        # Pygments syntax highlighting (already in requirements.txt)
        self._apply_syntax_highlighting()

        # Yüksekliği ayarla
        self._adjust_code_height()

    def _apply_syntax_highlighting(self):
        """Apply Pygments syntax highlighting to code_text widget."""
        try:
            from pygments import lex
            from pygments.lexers import get_lexer_by_name, guess_lexer
            from pygments.token import Comment, Keyword, Name, String, Number, Operator, Punctuation, Literal
        except ImportError:
            # Fallback: plain text
            self.code_text.insert("1.0", self.code)
            self.code_text.configure(state="disabled")
            return

        lexer = None
        if self.language and self.language != "text":
            try:
                lexer = get_lexer_by_name(self.language)
            except Exception:
                pass
        if lexer is None and self.code.strip():
            try:
                lexer = guess_lexer(self.code)
            except Exception:
                pass

        if lexer is None:
            self.code_text.insert("1.0", self.code)
            self.code_text.configure(state="disabled")
            return

        # VS Code dark theme inspired color map
        TAG_COLORS = {
            Keyword: "#569cd6",
            Name.Function: "#dcdcaa",
            Name.Class: "#4ec9b0",
            Name.Tag: "#569cd6",
            Name.Attribute: "#9cdcfe",
            Name.Builtin: "#4ec9b0",
            String: "#ce9178",
            String.Doc: "#ce9178",
            Number: "#b5cea8",
            Comment: "#6a9955",
            Operator: "#d4d4d4",
            Punctuation: "#d4d4d4",
            Literal: "#ce9178",
        }

        self.code_text.configure(state="normal")
        self.code_text.delete("1.0", "end")

        # Create a small tag cache to avoid re-configuring identical tags
        configured_tags = set()

        for token_type, value in lex(self.code, lexer):
            # Find closest parent token type for color mapping
            color = None
            for t, c in TAG_COLORS.items():
                if token_type in t:
                    color = c
                    break
            if color is None:
                color = "#d4d4d4"

            tag_name = f"hl_{token_type}"
            if tag_name not in configured_tags:
                self.code_text.tag_configure(tag_name, foreground=color)
                configured_tags.add(tag_name)

            self.code_text.insert("end", value, tag_name)

        self.code_text.configure(state="disabled")
    
    def _adjust_code_height(self):
        """Kod alanı yüksekliğini ayarla"""
        lines = self.code.count("\n") + 1
        # Maksimum 20 satır göster, fazlası için scroll
        display_lines = min(lines, 20)
        self.code_text.configure(height=display_lines)
    
    def _update_stats(self):
        """İstatistikleri güncelle"""
        lines = self.code.count("\n") + 1
        chars = len(self.code)
        self.stats_label.configure(text=f"{lines} lines, {chars} chars")
    
    def _toggle_expand(self):
        """Daralt/genişlet"""
        self.is_expanded = not self.is_expanded
        if self.is_expanded:
            self.toggle_btn.configure(text="▼")
            self.code_frame.pack(fill="both", expand=True, padx=1, pady=(0, 1))
        else:
            self.toggle_btn.configure(text="▶")
            self.code_frame.pack_forget()
    
    def _copy_code(self):
        """Kodu panoya kopyala"""
        self.clipboard_clear()
        self.clipboard_append(self.code)
        self.copy_btn.configure(text="✓")
        self.after(1500, lambda: self.copy_btn.configure(text="📋"))
    
    def _on_apply_click(self):
        if self.on_apply:
            self.on_apply(self.code)
            self.apply_btn.configure(text="Applied!", state="disabled")
    
    def _on_insert_click(self):
        if self.on_insert:
            self.on_insert(self.code)
            self.insert_btn.configure(text="Inserted!", state="disabled")


class ModernChatContainer(ctk.CTkFrame):
    """
    Modern chat konteyneri.
    Mesaj balonlarını ve kod bloklarını yönetir.
    """
    
    def __init__(self, parent, **kwargs):
        super().__init__(parent, fg_color="transparent", **kwargs)
        
        # Canvas + Scrollbar setup
        self.canvas = tk.Canvas(
            self,
            bg="#1e1e1e",
            highlightthickness=0,
            borderwidth=0
        )
        self.scrollbar = ctk.CTkScrollbar(
            self,
            width=16,
            command=self._on_scrollbar
        )
        
        self.canvas.configure(yscrollcommand=self._on_canvas_yscroll)
        
        self.scrollbar.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)
        
        # Mesajlar için iç çerçeve
        self.messages_frame = ctk.CTkFrame(self.canvas, fg_color="transparent")
        self.canvas_window = self.canvas.create_window(
            (0, 0),
            window=self.messages_frame,
            anchor="nw",
            tags="messages_frame"
        )
        
        # Canvas boyutlandırma
        self.messages_frame.bind("<Configure>", self._on_frame_configure)
        self.canvas.bind("<Configure>", self._on_canvas_configure)
        
        # Mouse wheel scrolling
        self.canvas.bind("<MouseWheel>", self._on_mousewheel)
        self.messages_frame.bind("<MouseWheel>", self._on_mousewheel)
        
        # Mesaj listesi
        self.messages: List[ChatMessageBubble] = []
        self.current_ai_message: Optional[ChatMessageBubble] = None
        
        # Scroll için cached değerler
        self._cached_content_height = 0
        self._cached_canvas_height = 0
        
        # 🆕 Sticky-bottom: kullanıcı en alttaysa her layout değişikliğinde en altta kal
        self._sticky_bottom = True
        self._in_yscroll_callback = False
        
        # Debounce frame configure to avoid storm during rapid scroll / batch rebuild
        self._frame_configure_timer = None
        self._batch_layout_token = 0
        self._pending_batch_layouts = 0
    
    def get_all_messages_data(self) -> list:
        """Tüm mesajları AI context için dict formatında döndür"""
        result = []
        for i, bubble in enumerate(self.messages):
            try:
                if bubble.winfo_exists():
                    data = bubble.get_data()
                    if data:
                        data['id'] = i
                        result.append(data)
            except Exception:
                pass
        return result
        
    def _on_scrollbar(self, *args):
        """Scrollbar hareket ettiğinde - kullanıcı manuel kaydırdıysa sticky'yi kapat"""
        self.canvas.yview(*args)
        # Hızlı scrollbar kaydırmada tk.Text widget'larının hemen yeniden çizilmesini sağla
        try:
            self.update_idletasks()
        except Exception:
            pass
        # Kullanıcı scrollbar'ı hareket ettiriyorsa sticky bottom'ı belirle
        if args[0] == "moveto":
            fraction = float(args[1])
            self._sticky_bottom = (fraction >= 0.98)
    
    def _on_canvas_yscroll(self, *args):
        """Canvas scroll değiştiğinde scrollbar'ı güncelle"""
        self.scrollbar.set(*args)

    def _on_frame_configure(self, event=None):
        """İç çerçeve boyutu değiştiğinde canvas scroll region güncelle (debounced)."""
        if self._frame_configure_timer is not None:
            try:
                self.after_cancel(self._frame_configure_timer)
            except Exception:
                pass
        self._frame_configure_timer = self.after(50, self._do_frame_configure)

    def _do_frame_configure(self):
        """Debounced frame configure – scroll region'ı gerçek widget boyutlarına göre güncelle."""
        self._frame_configure_timer = None
        try:
            # Widget boyutlarının hesaplanması için idle task'leri bitir
            self.messages_frame.update_idletasks()

            # Canvas window item'ın genişliğini messages_frame'in gerçek genişliğine eşitle
            # (Yüksekliği itemconfig ile SET ETME; create_window zaten messages_frame'i
            # sarmalar ve scrollregion clipping'i yönetir.)
            frame_width = self.messages_frame.winfo_width()
            self.canvas.itemconfig(self.canvas_window, width=frame_width)

            # Scroll region'ı bbox("all") üzerinden hesapla; messages_frame henüz
            # tam layout almadıysa update_idletasks() üst satırda çalıştı.
            bbox = self.canvas.bbox("all")
            if bbox:
                x1, y1, x2, y2 = bbox
                self._cached_content_height = y2
                self._cached_canvas_height = self.canvas.winfo_height()
                self.canvas.configure(scrollregion=(x1, 0, x2, y2))

            # 🆕 Sticky-bottom: kullanıcı en alttaysa, her layout değişikliğinde en alta kaydır
            if self._sticky_bottom:
                self._scroll_to_bottom_now()
        except Exception:
            pass
    
    def _on_canvas_configure(self, event):
        """Canvas boyutu değiştiğinde iç çerçeve genişliğini ayarla"""
        canvas_width = event.width
        self.canvas.itemconfig(self.canvas_window, width=canvas_width)
        self._cached_canvas_height = self.canvas.winfo_height()
        
        # 🆕 Canvas boyutu değiştiğinde de sticky bottom
        if self._sticky_bottom:
            self.canvas.after(10, self._scroll_to_bottom_now)
    
    def _on_mousewheel(self, event):
        """Mouse wheel ile scroll"""
        widget = event.widget
        if isinstance(widget, tk.Text):
            return
        
        if self._cached_content_height > 0 and self._cached_canvas_height > 0:
            if self._cached_content_height <= self._cached_canvas_height:
                return
        else:
            bbox = self.canvas.bbox("all")
            if bbox:
                content_height = bbox[3] - bbox[1]
                canvas_height = self.canvas.winfo_height()
                self._cached_content_height = content_height
                self._cached_canvas_height = canvas_height
                if content_height <= canvas_height:
                    return
        
        self.canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")

        # Hızlı kaydırmada tk.Text widget'larının hemen yeniden çizilmesini sağla
        # (aksi halde text glitch/ghosting oluşur)
        try:
            self.update_idletasks()
        except Exception:
            pass

        # Kullanıcı manuel scroll yaptı - pozisyonu kontrol et
        self.canvas.after(20, self._check_sticky_after_scroll)
    
    def _check_sticky_after_scroll(self):
        """Mouse scroll sonrası sticky durumunu güncelle"""
        try:
            yview = self.canvas.yview()
            # Eğer en alttaysa (%98+) sticky'yi aç, değilse kapat
            self._sticky_bottom = (yview[1] >= 0.98)
        except Exception:
            pass
    
    def _scroll_to_bottom_now(self):
        """Şu anda en alta scroll yap (scroll region'ın güncel olduğunu varsay)"""
        try:
            self.canvas.update_idletasks()
            self.canvas.yview_moveto(1.0)
        except Exception:
            pass

    def _scroll_to_top_now(self):
        """Şu anda en üste scroll yap (başlangıç/load sırasında kullan)"""
        try:
            self.canvas.update_idletasks()
            self.canvas.yview_moveto(0.0)
        except Exception:
            pass

    def _scroll_to_bottom(self):
        """En alta scroll yap (sticky'yi aç ve çağır)"""
        self._sticky_bottom = True
        self._on_frame_configure()  # scroll region'ı güncelle
        self._scroll_to_bottom_now()
        self._cached_content_height = 0
        self._cached_canvas_height = 0
    
    def append_to_last_message(self, text: str):
        """Son AI mesajına içerik ekle (streaming). Widget yoksa yeni oluşturur."""
        try:
            if self.current_ai_message and self.current_ai_message.winfo_exists():
                self.current_ai_message.append_content(text)
                if self._sticky_bottom:
                    self._scroll_to_bottom()
            else:
                self.current_ai_message = None
        except Exception:
            self.current_ai_message = None
    
    def add_message(
        self,
        role: str,
        content: str,
        message_id: Optional[int] = None,
        on_restore: Optional[Callable] = None,
        scroll: bool = True,
    ) -> ChatMessageBubble:
        """Yeni mesaj ekle"""
        if role == "ai" and self.current_ai_message:
            self.current_ai_message = None

        bubble = ChatMessageBubble(
            self.messages_frame,
            role=role,
            content=content,
            message_id=message_id,
            on_restore=on_restore,
        )

        if role == "user":
            bubble.pack(fill="x", padx=(50, 10), pady=5, anchor="e")
        else:
            bubble.pack(fill="x", padx=(10, 50), pady=5, anchor="w")

        self.messages.append(bubble)

        if role == "ai":
            self.current_ai_message = bubble

        if scroll:
            self._scroll_to_bottom()
        else:
            # sticky bottom'u kapat; restore/load gibi transient mesajlar
            # kaydırmayı bozmasın
            self._sticky_bottom = False

        # Mesaj limiti: 300'den fazla olursa eski balonları temizle
        self._trim_old_messages()

        return bubble

    def add_messages_batch(
        self,
        items: list[dict[str, Any]]
    ) -> list[ChatMessageBubble]:
        """Toplu mesaj ekle (restore/rebuild sırasında UI donmasını önler)."""
        # Önce sticky bottom'u kapat — loop içinde her bubble.pack()
        # messages_frame'in <Configure> event'ini tetikler ve
        # _on_frame_configure çağrılır. Eğer sticky_bottom True kalırsa
        # her pack() sonrası alta scroll edilir, sonra tekrar üste
        # çekmeye çalışırız; bu kaydırma çubuğunun zıplamasına neden olur.
        self._sticky_bottom = False
        bubbles: list[ChatMessageBubble] = []
        if not items:
            self._finalize_batch_layout()
            return bubbles
        batch_token = self._begin_batch_layout(len(items))
        for item in items:
            role = item.get("role", "")
            content = item.get("content", "")
            msg_id = item.get("message_id")
            on_restore = item.get("on_restore")

            if role == "ai" and self.current_ai_message:
                self.current_ai_message = None

            bubble = ChatMessageBubble(
                self.messages_frame,
                role=role,
                content=content,
                message_id=msg_id,
                on_restore=on_restore,
                on_initial_layout_ready=lambda token=batch_token: self._on_batch_bubble_layout_ready(token),
            )
            if role == "user":
                bubble.pack(fill="x", padx=(50, 10), pady=5, anchor="e")
            else:
                bubble.pack(fill="x", padx=(10, 50), pady=5, anchor="w")
            self.messages.append(bubble)
            bubbles.append(bubble)

            if role == "ai":
                self.current_ai_message = bubble

        # Tek seferde layout güncelle; restore/load sırasında scroll en üste kalsın
        try:
            self.messages_frame.update_idletasks()
        except Exception:
            pass
        self._on_frame_configure()
        self._scroll_to_top_now()
        return bubbles

    def _begin_batch_layout(self, expected_count: int) -> int:
        self._batch_layout_token += 1
        self._pending_batch_layouts = max(0, int(expected_count))
        return self._batch_layout_token

    def _on_batch_bubble_layout_ready(self, token: int) -> None:
        if token != self._batch_layout_token:
            return
        if self._pending_batch_layouts <= 0:
            return
        self._pending_batch_layouts -= 1
        if self._pending_batch_layouts == 0:
            self._finalize_batch_layout()

    def _finalize_batch_layout(self) -> None:
        self._pending_batch_layouts = 0
        self._trim_old_messages()
        try:
            self.messages_frame.update_idletasks()
        except Exception:
            pass
        self._on_frame_configure()
        self._scroll_to_top_now()

    def _trim_old_messages(self, max_messages: int = 300):
        """Eski mesaj balonlarını temizle (UI)"""
        if len(self.messages) > max_messages:
            excess = len(self.messages) - max_messages
            for i in range(excess):
                try:
                    if self.messages[i].winfo_exists():
                        self.messages[i].destroy()
                except Exception:
                    pass
            self.messages = self.messages[excess:]
    
    def add_code_block(
        self,
        code: str,
        language: str = "",
        on_apply: Optional[Callable] = None,
        on_insert: Optional[Callable] = None,
        on_append: Optional[Callable] = None
    ) -> CodeBlockWidget:
        """Kod bloğu ekle"""
        code_block = CodeBlockWidget(
            self.messages_frame,
            code=code,
            language=language,
            on_apply=on_apply,
            on_insert=on_insert,
            on_append=on_append
        )
        code_block.pack(fill="x", padx=(10, 50), pady=5, anchor="w")
        self._scroll_to_bottom()
        return code_block
    
    def clear(self):
        """Tüm mesajları temizle"""
        for widget in self.messages_frame.winfo_children():
            widget.destroy()
        self.messages.clear()
        self.current_ai_message = None
        self._batch_layout_token += 1
        self._pending_batch_layouts = 0


class ModernChatInput(ctk.CTkFrame):
    """
    Modern chat input bileşeni.
    Çok satırlı, genişletilebilir input alanı.
    """
    
    def __init__(
        self,
        parent,
        on_send: Optional[Callable[[str], None]] = None,
        on_mode_change: Optional[Callable[[str], None]] = None,
        on_attach: Optional[Callable[[], None]] = None,
        **kwargs
    ):
        super().__init__(parent, fg_color="transparent", **kwargs)

        self.on_send = on_send
        self.on_mode_change = on_mode_change
        self.on_attach = on_attach

        # Ana surface
        self.surface = ctk.CTkFrame(
            self,
            fg_color="#252525",
            border_color="#3d3d3d",
            border_width=1,
            corner_radius=16
        )
        self.surface.pack(fill="both", expand=True, padx=5, pady=5)

        # Input text
        self.input_text = ctk.CTkTextbox(
            self.surface,
            height=50,
            font=("Arial", 12),
            fg_color="transparent",
            border_width=0,
            wrap="word",
            activate_scrollbars=False
        )
        self.input_text.pack(fill="both", expand=True, padx=12, pady=(10, 5))

        # Footer
        self.footer = ctk.CTkFrame(self.surface, fg_color="transparent")
        self.footer.pack(fill="x", padx=8, pady=(0, 8))

        # Sol: Aksesuar butonları
        self.left_frame = ctk.CTkFrame(self.footer, fg_color="transparent")
        self.left_frame.pack(side="left")

        self.attach_btn = ctk.CTkButton(
            self.left_frame,
            text="+",
            width=28,
            height=28,
            font=("Arial", 16),
            fg_color="transparent",
            hover_color="#3d3d3d",
            text_color="#9a9a9a",
            command=self._on_attach_click
        )
        self.attach_btn.pack(side="left", padx=2)
        
        # Orta: Mod seçici
        self.mode_var = tk.StringVar(value="Auto")
        self.mode_btn = ctk.CTkLabel(
            self.footer,
            text="Auto Mode",
            text_color="#9a9a9a",
            cursor="hand2"
        )
        self.mode_btn.bind("<Button-1>", lambda e: self._show_mode_menu())
        self.mode_btn.pack(side="left", padx=(10, 0))
        
        # Sağ: Gönder butonu
        self.right_frame = ctk.CTkFrame(self.footer, fg_color="transparent")
        self.right_frame.pack(side="right")
        
        self.send_btn = ctk.CTkButton(
            self.right_frame,
            text="↑",
            width=32,
            height=32,
            font=("Arial", 14, "bold"),
            fg_color="#10a37f",
            hover_color="#0e8a6b",
            text_color="white",
            command=self._on_send
        )
        self.send_btn.pack(side="right", padx=2)
        
        # Bindings
        self.input_text.bind("<Return>", self._on_return)
        self.input_text.bind("<Shift-Return>", self._on_shift_return)
        self.input_text.bind("<FocusIn>", self._on_focus_in)
        self.input_text.bind("<FocusOut>", self._on_focus_out)
        self.input_text.bind("<KeyRelease>", self._on_key_release)
        self.input_text.bind("<<Paste>>", self._on_paste)
    
    def _on_attach_click(self):
        if self.on_attach:
            self.on_attach()

    def _on_focus_in(self, event):
        pass

    def _on_focus_out(self, event):
        pass

    def _on_key_release(self, event):
        """Input yüksekliğini içeriğe göre ayarla"""
        lines = int(self.input_text.index("end-1c").split(".")[0])
        new_height = min(max(lines * 20 + 20, 50), 200)
        self.input_text.configure(height=new_height)
    
    def _on_paste(self, event):
        """Yapıştırma sonrası yüksekliği ayarla"""
        self.after(10, self._adjust_input_height_from_paste)
    
    def _adjust_input_height_from_paste(self):
        """Yapıştırma sonrası yüksekliği ayarla"""
        try:
            lines = int(self.input_text.index("end-1c").split(".")[0])
            new_height = min(max(lines * 20 + 20, 50), 200)
            self.input_text.configure(height=new_height)
        except Exception:
            pass
    
    def _on_return(self, event):
        """Enter ile gönder"""
        if not event.state & 0x1:  # Shift değilse
            self._on_send()
            return "break"
    
    def _on_shift_return(self, event):
        """Shift+Enter yeni satır"""
        pass  # Varsayılan davranış
    
    def _on_send(self):
        """Mesaj gönder"""
        content = self.input_text.get("1.0", "end-1c").strip()
        if content:
            if self.on_send:
                self.on_send(content)
            self.input_text.delete("1.0", "end")
            self.input_text.configure(height=50)

    def _show_mode_menu(self):
        """Mod seçim menüsü göster"""
        menu = tk.Menu(self, tearoff=0, bg="#2d2d2d", fg="#f3f3f3")
        # Orijinal mod seçenekleri
        modes = ["Auto", "Chat", "Analyze", "Edit", "Debug/Fix", "Test/Run", "Create"]
        for mode in modes:
            menu.add_command(
                label=mode,
                command=lambda m=mode: self._set_mode(m)
            )
        menu.tk_popup(
            self.mode_btn.winfo_rootx(),
            self.mode_btn.winfo_rooty() - 100
        )

    def _set_mode(self, mode: str):
        """Mod ayarla"""
        self.mode_var.set(mode)
        self.mode_btn.configure(text=f"{mode} Mode")
        if self.on_mode_change:
            self.on_mode_change(mode)

    def get_content(self) -> str:
        """Mevcut içeriği al"""
        return self.input_text.get("1.0", "end-1c").strip()

    def set_content(self, text: str):
        """İçerik ayarla"""
        self.input_text.configure(state="normal")
        self.input_text.delete("1.0", "end")
        self.input_text.insert("1.0", text)
        self.input_text.delete("end-1c", "end")  # Sondaki otomatik newline'ı sil
        self.input_text.mark_set("insert", "end")
        # Restore sonrası veya paste sonrası yüksekliği içeriğe göre ayarla
        try:
            lines = int(self.input_text.index("end-1c").split(".")[0])
            new_height = min(max(lines * 20 + 20, 50), 200)
            self.input_text.configure(height=new_height)
        except Exception:
            pass

    def focus(self):
        """Input'a odaklan"""
        self.input_text.focus_set()
