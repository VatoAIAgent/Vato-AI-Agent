from __future__ import annotations

from typing import Any


def get_text_component(widget: Any) -> Any:
    if widget is None:
        return None
    try:
        inner = getattr(widget, "_textbox", None)
    except Exception:
        inner = None
    return inner if inner is not None else widget


def get_entry_component(widget: Any) -> Any:
    if widget is None:
        return None
    try:
        inner = getattr(widget, "_entry", None)
    except Exception:
        inner = None
    return inner if inner is not None else widget


def configure_selection_colors(
    widget: Any,
    *,
    is_entry: bool = False,
    selectbackground: str = "#555555",
    selectforeground: str = "#ffffff",
    inactiveselectbackground: str = "#444444",
) -> bool:
    target = get_entry_component(widget) if is_entry else get_text_component(widget)
    if target is None or not hasattr(target, "configure"):
        return False

    try:
        target.configure(
            selectbackground=selectbackground,
            selectforeground=selectforeground,
            inactiveselectbackground=inactiveselectbackground,
        )
        return True
    except Exception:
        return False