import tkinter as tk
import customtkinter as ctk
import os
from typing import Any, cast

from core.settings_manager import get_resource_path


class ThemedToplevel(tk.Toplevel):
    def __init__(
        self,
        parent,
        title="",
        width=800,
        height=600,
        accent_color="#10a37f",
        bg_color="#1e1e1e",
        title_bar_color="#18181b",
        border_color="#2b2b2b",
        text_color="#f3f4f6",
        resizable=(True, True),
    ):
        self._title_text = title
        self._accent_color = accent_color
        self._bg_color = bg_color
        self._title_bar_color = title_bar_color
        self._border_color = border_color
        self._text_color = text_color
        self._resizable_x, self._resizable_y = resizable
        self._min_width = min(width, 360)
        self._min_height = min(height, 220)
        self._title_label = None
        self._parent_map_bind_id = None
        self._drag_data: dict[str, int] = {"x": 0, "y": 0}

        super().__init__(parent)
        self.withdraw()

        super().title(title)
        self.configure(bg=self._bg_color)
        self.geometry(f"{width}x{height}")
        self.resizable(self._resizable_x, self._resizable_y)
        self.minsize(self._min_width, self._min_height)

        # Use standard title bar instead of custom title bar
        # self.overrideredirect(True)  # Disabled - using standard title bar

        try:
            icon_path = get_resource_path(os.path.join("assets", "icon.ico"))
            if os.path.exists(icon_path):
                self.iconbitmap(icon_path)
        except Exception:
            pass

        # Custom title bar disabled - using standard title bar
        # self._outer_frame = tk.Frame(self, bg=self._border_color, bd=0, highlightthickness=0)
        # self._outer_frame.pack(fill="both", expand=True)

        # self._title_bar = ctk.CTkFrame(self._outer_frame, fg_color=self._title_bar_color, corner_radius=0, height=40)
        # self._title_bar.pack(fill="x", padx=1, pady=(1, 0))
        # self._title_bar.pack_propagate(False)

        # # Enable window dragging via custom title bar
        # self._drag_data = {"x": 0, "y": 0}
        # self._title_bar.bind("<ButtonPress-1>", self._start_drag)
        # self._title_bar.bind("<B1-Motion>", self._on_drag)

        # self._title_left = ctk.CTkFrame(self._title_bar, fg_color="transparent")
        # self._title_left.pack(side="left", fill="y", padx=12)

        # # Try to load and display icon
        # try:
        #     icon_path = os.path.join(get_app_dir(), "assets", "icon.ico")
        #     if os.path.exists(icon_path):
        #         pil_image = Image.open(icon_path)
        #         # Resize to 16x16 for title bar
        #         pil_image = pil_image.resize((16, 16), Image.Resampling.LANCZOS)
        #         ctk_image = ctk.CTkImage(light_image=pil_image, dark_image=pil_image, size=(16, 16))
        #         self._icon_label = ctk.CTkLabel(self._title_left, image=ctk_image, text="")
        #         self._icon_label.pack(side="left", padx=(0, 10), pady=8)
        #     else:
        #         # Fallback to accent color square
        #         self._accent = tk.Frame(self._title_left, bg=self._accent_color, width=10, height=10, bd=0, highlightthickness=0)
        #         self._accent.pack(side="left", padx=(0, 10), pady=15)
        # except Exception:
        #     # Fallback to accent color square
        #     self._accent = tk.Frame(self._title_left, bg=self._accent_color, width=10, height=10, bd=0, highlightthickness=0)
        #     self._accent.pack(side="left", padx=(0, 10), pady=15)

        # self._title_label = ctk.CTkLabel(
        #     self._title_left,
        #     text=self._title_text,
        #     text_color=self._text_color,
        #     font=("Arial", 12, "bold"),
        # )
        # self._title_label.pack(side="left", pady=8)

        # self._button_frame = ctk.CTkFrame(self._title_bar, fg_color="transparent")
        # self._button_frame.pack(side="right", fill="y", padx=6)

        # self._close_button = ctk.CTkButton(
        #     self._button_frame,
        #     text="✕",
        #     width=34,
        #     height=28,
        #     corner_radius=6,
        #     fg_color="transparent",
        #     hover_color="#7f1d1d",
        #     text_color=self._text_color,
        #     command=self.destroy,
        # )
        # self._close_button.pack(side="right", padx=(6, 0), pady=6)

        # self._body_frame = ctk.CTkFrame(self._outer_frame, fg_color=self._bg_color, corner_radius=0)
        # self._body_frame.pack(fill="both", expand=True, padx=1, pady=(0, 1))

        # self.content_frame = ctk.CTkFrame(self._body_frame, fg_color="transparent", corner_radius=0)
        # self.content_frame.pack(fill="both", expand=True)

        # Use standard content frame without custom title bar
        self.content_frame = ctk.CTkFrame(self, fg_color=self._bg_color, corner_radius=0)
        self.content_frame.pack(fill="both", expand=True)

    def title(self, string=None):
        if string is None:
            return self._title_text
        self._title_text = string
        # Custom title bar disabled - no need to update _title_label
        # if self._title_label is not None:
        #     self._title_label.configure(text=string)
        return tk.Toplevel.title(self, string)

    def center_on_parent(self, parent=None):
        target = parent or self.master
        self.update_idletasks()
        width = self.winfo_width()
        height = self.winfo_height()
        try:
            if target is not None and target.winfo_exists():
                target.update_idletasks()
                base_x = target.winfo_rootx()
                base_y = target.winfo_rooty()
                base_w = target.winfo_width()
                base_h = target.winfo_height()
                x = base_x + max((base_w - width) // 2, 0)
                y = base_y + max((base_h - height) // 2, 0)
            else:
                raise RuntimeError
        except Exception:
            x = (self.winfo_screenwidth() - width) // 2
            y = (self.winfo_screenheight() - height) // 2
        self.geometry(f"{width}x{height}+{x}+{y}")

    def _start_drag(self, event):
        """Start window drag"""
        self._drag_data["x"] = event.x_root - self.winfo_x()
        self._drag_data["y"] = event.y_root - self.winfo_y()

    def _on_drag(self, event):
        """Handle window drag"""
        x = event.x_root - self._drag_data["x"]
        y = event.y_root - self._drag_data["y"]
        self.geometry(f"+{x}+{y}")

    def show_modal(self, parent=None):
        host = parent or self.master
        if isinstance(host, (tk.Tk, tk.Toplevel)):
            try:
                self.transient(cast(Any, host))
            except Exception:
                pass
            # Track parent window restore events
            try:
                self._parent_map_bind_id = host.bind("<Map>", self._on_parent_mapped, add="+")
            except Exception:
                pass
        self.center_on_parent(host)
        self.deiconify()
        self.lift()
        try:
            self.focus_force()
        except Exception:
            pass

    def _on_parent_mapped(self, event=None):
        """Bring dialog to front when parent window is restored/mapped"""
        try:
            if self.winfo_exists() and self.winfo_viewable():
                self.after(100, self._do_lift)
        except Exception:
            pass

    def _do_lift(self):
        """Perform lift operation safely"""
        try:
            if self.winfo_exists():
                self.lift()
                self.focus_force()
        except Exception:
            pass

    def destroy(self):
        """Clean up event bindings before destroying"""
        try:
            host = self.master
            if host is not None and self._parent_map_bind_id:
                host.unbind("<Map>", self._parent_map_bind_id)
        except Exception:
            pass
        super().destroy()
