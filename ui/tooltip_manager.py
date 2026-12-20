import tkinter as tk
from tkinter import ttk
import customtkinter as ctk


class TooltipManager:
    def __init__(self, root, delay_ms: int = 400):
        self.root = root
        self.delay_ms = int(delay_ms)
        self._bound = set()
        self._after_ids = {}
        self._scan_after_id = None
        self._running = False
        self._tip = None
        self._tip_label = None

        self._text_map = {
            "open folder": "Open folder",
            "+ add models...": "Add models",
            "settings": "Settings",
            "auto-apply": "Toggle auto-apply",
            "context length": "Set context length",
            "max tokens": "Set max tokens",
            "apply": "Apply",
            "save": "Save",
            "close": "Close",
            "fetch": "Fetch",
            "test": "Test",
            "run": "Run",
            "stop": "Stop",
            "restart": "Restart",
            "clear": "Clear",
            "import": "Import",
            "export": "Export",
            "↺": "Restore",
            "🔄": "Refresh",
            "▶": "Start",
            "⏹": "Stop",
            "🗑": "Clear",
            "📄": "New file",
            "📁": "New folder",
            "🕐": "Chat history",
            "↶": "Undo",
            "↷": "Redo",
            "↑": "Send",
            "x": "Close",
            "+": "Attach image",
            "🔧": "Tools"
        }

    def start(self, interval_ms: int = 1200):
        self._running = True
        self._schedule_scan(interval_ms)

    def _schedule_scan(self, interval_ms: int):
        if not self._running:
            return
        self._scan_and_bind()
        if self._scan_after_id is not None:
            try:
                self.root.after_cancel(self._scan_after_id)
            except Exception:
                pass
        try:
            self._scan_after_id = self.root.after(int(interval_ms), lambda: self._schedule_scan(interval_ms))
        except Exception:
            self._scan_after_id = None

    def stop(self):
        self._running = False
        if self._scan_after_id is not None:
            try:
                self.root.after_cancel(self._scan_after_id)
            except Exception:
                pass
        self._scan_after_id = None
        for after_id in list(self._after_ids.values()):
            try:
                self.root.after_cancel(after_id)
            except Exception:
                pass
        self._after_ids.clear()
        self._destroy_tip()

    def _scan_and_bind(self):
        def walk(w):
            yield w
            try:
                for ch in w.winfo_children():
                    yield from walk(ch)
            except Exception:
                return

        for w in walk(self.root):
            if not self._should_bind(w):
                continue
            wid = str(w)
            if wid in self._bound:
                continue
            self._bound.add(wid)
            try:
                w.bind("<Enter>", lambda e, ww=w: self._schedule_show(ww), add="+")
                w.bind("<Leave>", lambda e, ww=w: self._hide(ww), add="+")
                w.bind("<Destroy>", lambda e, ww=w: self._hide(ww), add="+")
            except Exception:
                pass

    def _is_target_type(self, w) -> bool:
        return isinstance(
            w,
            (
                ctk.CTkButton,
                ttk.Button,
                tk.Button,
                ctk.CTkCheckBox,
                ctk.CTkOptionMenu,
                ctk.CTkLabel,
                ttk.Label,
                tk.Label,
            ),
        )

    def _has_explicit_tooltip(self, w) -> bool:
        try:
            v = getattr(w, "tooltip_text", None)
            return isinstance(v, str) and bool(v.strip())
        except Exception:
            return False

    def _text_in_map(self, w) -> bool:
        try:
            txt = str(w.cget("text") or "").replace("\ufe0f", "").strip()
        except Exception:
            txt = ""
        if not txt:
            return False
        key = txt.lower()
        return key in self._text_map or txt in self._text_map

    def _should_bind(self, w) -> bool:
        if not self._is_target_type(w):
            return False
        if self._has_explicit_tooltip(w):
            return True
        if isinstance(w, (ctk.CTkButton, ttk.Button, tk.Button)):
            return True
        return self._text_in_map(w)

    def _get_text(self, w) -> str:
        try:
            v = getattr(w, "tooltip_text", None)
            if isinstance(v, str) and v.strip():
                return v.strip()
        except Exception:
            pass

        txt = ""
        try:
            txt = str(w.cget("text") or "").strip()
        except Exception:
            txt = ""

        normalized_txt = (txt or "").replace("\ufe0f", "").strip()

        if normalized_txt:
            key = normalized_txt.lower()
            if key in self._text_map:
                return self._text_map[key]
            if normalized_txt in self._text_map:
                return self._text_map[normalized_txt]
            for k, v in self._text_map.items():
                if not k or any(ch.isalnum() for ch in k):
                    continue
                if k in key:
                    return v
            mostly_symbols = True
            for ch in normalized_txt:
                if ch.isalnum():
                    mostly_symbols = False
                    break
            if mostly_symbols:
                return "Action"
            return normalized_txt
        return "Action"

    def _schedule_show(self, w):
        self._cancel_scheduled(w)
        wid = str(w)
        try:
            after_id = self.root.after(self.delay_ms, lambda ww=w: self._show(ww))
            self._after_ids[wid] = after_id
        except Exception:
            pass

    def _cancel_scheduled(self, w):
        wid = str(w)
        after_id = self._after_ids.pop(wid, None)
        if after_id:
            try:
                self.root.after_cancel(after_id)
            except Exception:
                pass

    def _show(self, w):
        self._cancel_scheduled(w)
        text = self._get_text(w)
        if not text:
            return

        self._destroy_tip()
        tip = tk.Toplevel(self.root)
        tip.wm_overrideredirect(True)
        tip.attributes("-topmost", True)
        label = tk.Label(
            tip,
            text=text,
            background="#111827",
            foreground="#f9fafb",
            relief="solid",
            borderwidth=1,
            font=("Arial", 9),
            padx=8,
            pady=4
        )
        label.pack()

        try:
            tip.update_idletasks()
            tw = int(tip.winfo_reqwidth())
            th = int(tip.winfo_reqheight())
        except Exception:
            tw, th = 120, 32

        margin = 8
        anchor_x = None
        anchor_y_top = None
        widget_bottom = None
        try:
            wx = int(w.winfo_rootx())
            wy = int(w.winfo_rooty())
            ww = int(w.winfo_width() or w.winfo_reqwidth() or 0)
            wh = int(w.winfo_height() or w.winfo_reqheight() or 0)
            if ww > 0:
                anchor_x = wx + (ww // 2)
            else:
                anchor_x = wx
            anchor_y_top = wy
            widget_bottom = wy + wh
        except Exception:
            anchor_x = None
            anchor_y_top = None
            widget_bottom = None

        try:
            px = int(self.root.winfo_pointerx())
            py = int(self.root.winfo_pointery())
        except Exception:
            px, py = 20, 20

        if anchor_x is None or anchor_y_top is None:
            anchor_x = px
            anchor_y_top = py
            widget_bottom = py

        try:
            sw = int(tip.winfo_screenwidth())
            sh = int(tip.winfo_screenheight())
        except Exception:
            sw, sh = 1920, 1080

        x = anchor_x - (tw // 2)
        y = anchor_y_top - th - margin
        if y < 0 and widget_bottom is not None:
            y = widget_bottom + margin

        if x < 0:
            x = 0
        if y < 0:
            y = 0
        if x + tw > sw:
            x = max(0, sw - tw)
        if y + th > sh:
            y = max(0, sh - th)

        tip.geometry(f"+{x}+{y}")
        self._tip = tip
        self._tip_label = label

    def _hide(self, w):
        self._cancel_scheduled(w)
        self._destroy_tip()

    def _destroy_tip(self):
        if self._tip is not None:
            try:
                self._tip.destroy()
            except Exception:
                pass
        self._tip = None
        self._tip_label = None
