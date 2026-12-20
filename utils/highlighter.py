from pygments.lexers import get_lexer_for_filename, get_lexer_by_name
from pygments.util import ClassNotFound
import tkinter as tk
from typing import Optional

class SyntaxHighlighter:
    def __init__(self, text_widget):
        self.text_widget = text_widget
        self.python_path: Optional[str] = None
        self._setup_tags()

    def _setup_tags(self):
        """Tkinter text widget için renk etiketlerini tanımlar."""
        # VS Code benzeri karanlık tema renkleri
        colors = {
            "Token.Keyword": "#569cd6",      # Mavi
            "Token.Keyword.Declaration": "#569cd6",
            "Token.Keyword.Namespace": "#c586c0", # Mor
            "Token.Keyword.Pseudo": "#569cd6",
            "Token.Keyword.Reserved": "#569cd6",
            "Token.Keyword.Type": "#569cd6",
            
            "Token.Name.Class": "#4ec9b0",    # Turkuaz
            "Token.Name.Function": "#dcdcaa", # Sarımsı
            "Token.Name.Variable": "#9cdcfe", # Açık Mavi
            "Token.Name.Builtin": "#4ec9b0",
            
            "Token.Literal.String": "#ce9178", # Turuncu/Kahve
            "Token.Literal.Number": "#b5cea8", # Yeşilimsi
            
            "Token.Comment": "#6a9955",       # Yeşil
            "Token.Operator": "#d4d4d4",      # Beyaz/Gri
            "Token.Punctuation": "#d4d4d4",
        }

        for tag, color in colors.items():
            self.text_widget.tag_configure(tag, foreground=color)

    def highlight(self, filename=None, language=None):
        """Metni analiz eder ve renklendirir."""
        content = self.text_widget.get("1.0", tk.END)
        
        # Uygun lexer'ı bul
        lexer = None
        if filename:
            try:
                lexer = get_lexer_for_filename(filename)
            except ClassNotFound:
                pass
        
        if not lexer and language:
            try:
                lexer = get_lexer_by_name(language)
            except ClassNotFound:
                pass
        
        if not lexer:
            try:
                lexer = get_lexer_by_name("python") # Varsayılan
            except ClassNotFound:
                return

        # Mevcut tüm etiketleri temizle
        for tag in self.text_widget.tag_names():
            if tag.startswith("Token."):
                self.text_widget.tag_remove(tag, "1.0", tk.END)

        # Pygments ile metni parçala ve etiketle
        from pygments import lex
        tokens = lex(content, lexer)
        
        # Tkinter indexleri 'line.column' formatındadır (line 1'den, column 0'dan başlar)
        current_line = 1
        current_column = 0
        
        for ttype, value in tokens:
            start_index = f"{current_line}.{current_column}"
            
            # Token içindeki satır sonlarını işle
            if "\n" in value:
                lines = value.split("\n")
                for i, line in enumerate(lines):
                    if i < len(lines) - 1:
                        # Bu satırı bitir ve alt satıra geç
                        end_index = f"{current_line}.{current_column + len(line)}"
                        self._apply_tag(ttype, start_index, end_index)
                        
                        current_line += 1
                        current_column = 0
                        start_index = f"{current_line}.0"
                    else:
                        # Son parçayı işle (yeni satır yok)
                        end_index = f"{current_line}.{len(line)}"
                        self._apply_tag(ttype, start_index, end_index)
                        current_column = len(line)
            else:
                # Tek satırlık token
                end_index = f"{current_line}.{current_column + len(value)}"
                self._apply_tag(ttype, start_index, end_index)
                current_column += len(value)

    def _apply_tag(self, ttype, start, end):
        """Pygments token tipine göre Tkinter etiketini uygular."""
        current_type = ttype
        while current_type:
            tag_name = str(current_type)
            if tag_name in self.text_widget.tag_names():
                self.text_widget.tag_add(tag_name, start, end)
                break
            current_type = current_type.parent
