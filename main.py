import sys
import os
import logging
from typing import Callable, cast

# PyInstaller compatibility
def get_app_dir():
    executable_path = getattr(sys, "executable", None)
    if bool(getattr(sys, "frozen", False)) and isinstance(executable_path, str) and executable_path:
        return os.path.dirname(os.path.abspath(executable_path))
    return os.path.abspath(os.path.dirname(__file__))


def get_resource_path(relative_path: str) -> str:
    """Get absolute path to resource, works for dev and for PyInstaller"""
    base_path = getattr(sys, "_MEIPASS", None)
    if not isinstance(base_path, str):
        base_path = get_app_dir()
    return os.path.join(base_path, relative_path)

# Add the project root to sys.path so we can import from 'ui' and 'core'
sys.path.append(os.path.dirname(os.path.abspath(__file__)))
from core.log_tail_handler import LastNFileHandler

_log_format = logging.Formatter(
    '%(asctime)s.%(msecs)03d - %(name)s - %(levelname)s - %(message)s',
    datefmt='%Y-%m-%d %H:%M:%S',
)
_root_logger = logging.getLogger()
_root_logger.setLevel(logging.DEBUG)
_root_logger.handlers.clear()

# Console handler removed for .exe (no console window)
# _stream_handler = logging.StreamHandler()
# _stream_handler.setLevel(logging.WARNING)
# _stream_handler.setFormatter(_log_format)

_log_file_path = os.path.join(get_app_dir(), 'logs', 'app.log')
_file_handler = LastNFileHandler(_log_file_path, max_records=1000)
_file_handler.setLevel(logging.DEBUG)
_file_handler.setFormatter(_log_format)

# _root_logger.addHandler(_stream_handler)
_root_logger.addHandler(_file_handler)

from ui.main_window import MainWindow
import customtkinter as ctk

# Monkey-patch CTkScrollbar to prevent RecursionError on Python 3.14
# caused by canvas.update_idletasks() triggering recursive scrollbar redraws
def _patch_ctk_scrollbar():
    import customtkinter.windows.widgets.ctk_scrollbar as _sb

    _base_cls = _sb.CTkScrollbar.__mro__[1]

    _orig_set = _sb.CTkScrollbar.set
    def _patched_set(self, start_value: float, end_value: float):
        new_start = float(start_value)
        new_end = float(end_value)
        if getattr(self, '_start_value', None) == new_start and getattr(self, '_end_value', None) == new_end:
            return
        self._start_value = new_start
        self._end_value = new_end
        self._draw()
    _sb.CTkScrollbar.set = _patched_set

    def _patched_draw(self, no_color_updates=False):
        _base_cls._draw(self, no_color_updates)

        corrected_start_value, corrected_end_value = self._get_scrollbar_values_for_minimum_pixel_size()
        requires_recoloring = self._draw_engine.draw_rounded_scrollbar(
            self._apply_widget_scaling(self._current_width),
            self._apply_widget_scaling(self._current_height),
            self._apply_widget_scaling(self._corner_radius),
            self._apply_widget_scaling(self._border_spacing),
            corrected_start_value,
            corrected_end_value,
            self._orientation,
        )

        if no_color_updates is False or requires_recoloring:
            if self._hover_state is True:
                self._canvas.itemconfig(
                    "scrollbar_parts",
                    fill=self._apply_appearance_mode(self._button_hover_color),
                    outline=self._apply_appearance_mode(self._button_hover_color),
                )
            else:
                self._canvas.itemconfig(
                    "scrollbar_parts",
                    fill=self._apply_appearance_mode(self._button_color),
                    outline=self._apply_appearance_mode(self._button_color),
                )

            if self._fg_color == "transparent":
                self._canvas.configure(bg=self._apply_appearance_mode(self._bg_color))
                self._canvas.itemconfig(
                    "border_parts",
                    fill=self._apply_appearance_mode(self._bg_color),
                    outline=self._apply_appearance_mode(self._bg_color),
                )
            else:
                self._canvas.configure(bg=self._apply_appearance_mode(self._fg_color))
                self._canvas.itemconfig(
                    "border_parts",
                    fill=self._apply_appearance_mode(self._fg_color),
                    outline=self._apply_appearance_mode(self._fg_color),
                )

        # self._canvas.update_idletasks()  # REMOVED: triggers RecursionError on Python 3.14

    _sb.CTkScrollbar._draw = _patched_draw

_patch_ctk_scrollbar()

from core.update_checker import update_checker
import threading

def main():
    # Set theme
    ctk.set_appearance_mode("dark")
    ctk.set_default_color_theme("blue")
    ctk.deactivate_automatic_dpi_awareness()
    ctk.set_widget_scaling(1.0)

    # Start the application
    app = MainWindow()

    # Check for updates in background (non-blocking)
    def check_updates():
        if update_checker.should_check_for_updates(interval_hours=24):
            result = update_checker.check_for_updates()
            if result.get('success') and result.get('has_update'):
                # Schedule update notification on main thread
                after = cast(Callable[[int, Callable[[], None]], object], getattr(app, "after"))
                notify = cast(Callable[[object], None], getattr(app, "show_update_notification"))
                _ = after(0, lambda: notify(result))
            update_checker.set_last_check_time()

    threading.Thread(target=check_updates, daemon=True).start()

    mainloop = cast(Callable[[], None], getattr(app, "mainloop"))
    mainloop()

if __name__ == "__main__":
    main()

