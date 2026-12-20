import tkinter as tk
from typing import Optional

class LineNumbers(tk.Canvas):
    def __init__(self, master, text_widget: Optional[tk.Text], **kwargs):
        super().__init__(master, **kwargs)
        self.text_widget: Optional[tk.Text] = text_widget
        self.configure(bg="#1e1e1e", highlightthickness=0, width=40)
        
    def redraw(self):
        """Satır numaralarını yeniden çizer."""
        if self.text_widget is None:
            return
        self.delete("all")
        
        i = self.text_widget.index("@0,0")
        while True:
            dline = self.text_widget.dlineinfo(i)
            if dline is None: break
            
            y = dline[1]
            linenum = str(i).split(".")[0]
            self.create_text(35, y, anchor="ne", text=linenum, fill="#858585", font=("Consolas", 10))
            
            i = self.text_widget.index(f"{i}+1line")
            
    def set_width(self, lines):
        """Satır sayısına göre genişliği ayarlar."""
        width = 40
        if lines >= 100: width = 50
        if lines >= 1000: width = 60
        self.configure(width=width)
