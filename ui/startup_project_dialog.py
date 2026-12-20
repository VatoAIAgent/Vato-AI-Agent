import tkinter as tk
from typing import Optional
from collections.abc import Callable, Sequence

import customtkinter as ctk

from core.recent_manager import RecentItem
from ui.themed_toplevel import ThemedToplevel


class StartupProjectDialog:
    def __init__(
        self,
        parent,
        default_project_name: str,
        projects_root: str,
        recent_projects: Sequence[RecentItem],
        format_last_opened: Callable[[str], str],
        on_create_project: Callable[[str], tuple[bool, Optional[str]]],
        on_open_folder: Callable[[], bool],
        on_open_recent: Callable[[str], bool],
        on_close: Optional[Callable[[], None]] = None,
    ):
        self.parent = parent
        self.default_project_name = default_project_name
        self.projects_root = projects_root
        self.recent_projects = list(recent_projects)
        self.format_last_opened = format_last_opened
        self.on_create_project = on_create_project
        self.on_open_folder = on_open_folder
        self.on_open_recent = on_open_recent
        self.on_close = on_close

        self.dialog: Optional[ThemedToplevel] = None
        self.project_name_var = tk.StringVar(value=default_project_name)
        self.feedback_var = tk.StringVar(value="")
        self.project_name_entry = None
        self.create_card = None
        self.open_card = None

    def show(self):
        if self.dialog and self.dialog.winfo_exists():
            self.dialog.lift()
            return

        self.dialog = ThemedToplevel(
            self.parent,
            title="Start Project",
            width=860,
            height=820,
            accent_color="#10a37f",
            bg_color="#1e1e1e",
            title_bar_color="#252526",
            border_color="#3c3c3c",
            text_color="#f3f3f3",
            resizable=(False, False),
        )
        self.dialog.protocol("WM_DELETE_WINDOW", self.close)
        self.dialog.bind("<Escape>", lambda _event: self.close())

        self._build_ui()
        self.dialog.after(0, self._sync_action_card_heights)
        self.dialog.show_modal(self.parent)

        try:
            self.dialog.grab_set()
        except Exception:
            pass

        if self.project_name_entry is not None:
            try:
                self.project_name_entry.focus_set()
                self.project_name_entry.select_range(0, tk.END)
                self.project_name_entry.icursor(tk.END)
            except Exception:
                pass

    def close(self):
        dialog = self.dialog
        self.dialog = None
        try:
            if dialog is not None and dialog.winfo_exists():
                try:
                    dialog.grab_release()
                except Exception:
                    pass
                dialog.destroy()
        finally:
            if self.on_close:
                try:
                    self.on_close()
                except Exception:
                    pass

    def _sync_action_card_heights(self):
        try:
            cards = [
                card
                for card in (self.create_card, self.open_card)
                if card is not None and card.winfo_exists()
            ]
            if len(cards) < 2:
                return

            for card in cards:
                try:
                    card.pack_propagate(True)
                    card.configure(height=1)
                except Exception:
                    pass

            if self.dialog is not None and self.dialog.winfo_exists():
                self.dialog.update_idletasks()

            target_height = max(card.winfo_reqheight() for card in cards)
            for card in cards:
                try:
                    card.configure(height=target_height)
                    card.pack_propagate(False)
                except Exception:
                    pass
        except Exception:
            pass

    def _build_ui(self):
        dialog = self.dialog
        if dialog is None:
            return
        surface_primary = "#252526"
        surface_secondary = "#2d2d30"
        surface_tertiary = "#1f1f1f"
        border_color = "#3c3c3c"
        text_primary = "#f3f3f3"
        text_secondary = "#b6b6b6"
        accent_color = "#10a37f"
        accent_hover = "#0e8a6b"
        button_neutral = "#3a3d41"
        button_neutral_hover = "#4a4d52"

        main_frame = ctk.CTkFrame(dialog.content_frame, fg_color="transparent")
        main_frame.pack(fill="both", expand=True, padx=20, pady=20)
        main_frame.grid_columnconfigure(0, weight=1)
        main_frame.grid_rowconfigure(2, weight=1)

        hero = ctk.CTkFrame(
            main_frame,
            fg_color=surface_primary,
            corner_radius=18,
            border_width=1,
            border_color=border_color,
        )
        hero.grid(row=0, column=0, sticky="ew", pady=(0, 16))

        title_label = ctk.CTkLabel(
            hero,
            text="Start with a project",
            font=("Arial", 26, "bold"),
            text_color=text_primary,
        )
        title_label.pack(anchor="w", padx=22, pady=(20, 6))

        subtitle_label = ctk.CTkLabel(
            hero,
            text="Create a new workspace in your user folder, open an existing folder, or continue from a recent project.",
            font=("Arial", 13),
            text_color=text_secondary,
            justify="left",
            wraplength=760,
        )
        subtitle_label.pack(anchor="w", padx=22, pady=(0, 20))

        actions_frame = ctk.CTkFrame(main_frame, fg_color="transparent")
        actions_frame.grid(row=1, column=0, sticky="ew", pady=(0, 16))
        actions_frame.grid_columnconfigure(0, weight=1)
        actions_frame.grid_columnconfigure(1, weight=1)

        create_card = ctk.CTkFrame(
            actions_frame,
            fg_color=surface_primary,
            corner_radius=18,
            border_width=1,
            border_color=border_color,
        )
        create_card.grid(row=0, column=0, sticky="new", padx=(0, 8))
        self.create_card = create_card

        create_title = ctk.CTkLabel(
            create_card,
            text="New Object",
            font=("Arial", 18, "bold"),
            text_color=text_primary,
        )
        create_title.pack(anchor="w", padx=18, pady=(18, 6))

        create_desc = ctk.CTkLabel(
            create_card,
            text="A new folder is created under your user folder in VatoAiEditorProject. The suggested name continues from Proje1.",
            font=("Arial", 12),
            text_color=text_secondary,
            justify="left",
            wraplength=340,
        )
        create_desc.pack(anchor="w", padx=18, pady=(0, 12))

        location_chip = ctk.CTkFrame(create_card, fg_color=surface_tertiary, corner_radius=12)
        location_chip.pack(fill="x", padx=18, pady=(0, 14))

        location_label = ctk.CTkLabel(
            location_chip,
            text=self.projects_root,
            font=("Consolas", 11),
            text_color="#d4d4d4",
            justify="left",
            wraplength=320,
        )
        location_label.pack(anchor="w", padx=12, pady=10)

        name_label = ctk.CTkLabel(
            create_card,
            text="Project name",
            font=("Arial", 12, "bold"),
            text_color=text_primary,
        )
        name_label.pack(anchor="w", padx=18, pady=(0, 6))

        self.project_name_entry = ctk.CTkEntry(
            create_card,
            textvariable=self.project_name_var,
            height=38,
            fg_color=surface_tertiary,
            border_color="#4a4a4a",
            text_color=text_primary,
        )
        self.project_name_entry.pack(fill="x", padx=18)
        self.project_name_entry.bind("<Return>", lambda _event: self._handle_create_project())

        feedback_label = ctk.CTkLabel(
            create_card,
            textvariable=self.feedback_var,
            font=("Arial", 11),
            text_color="#ff9d9d",
            justify="left",
            wraplength=340,
        )
        feedback_label.pack(anchor="w", padx=18, pady=(8, 0))

        create_button = ctk.CTkButton(
            create_card,
            text="Create Project",
            height=40,
            fg_color=accent_color,
            hover_color=accent_hover,
            text_color=text_primary,
            command=self._handle_create_project,
        )
        create_button.pack(fill="x", padx=18, pady=(14, 18), side="bottom")

        open_card = ctk.CTkFrame(
            actions_frame,
            fg_color=surface_primary,
            corner_radius=18,
            border_width=1,
            border_color=border_color,
        )
        open_card.grid(row=0, column=1, sticky="new", padx=(8, 0))
        self.open_card = open_card

        open_title = ctk.CTkLabel(
            open_card,
            text="Open Folder",
            font=("Arial", 18, "bold"),
            text_color=text_primary,
        )
        open_title.pack(anchor="w", padx=18, pady=(18, 6))

        open_desc = ctk.CTkLabel(
            open_card,
            text="Choose any existing folder and load it as the active project without creating extra files.",
            font=("Arial", 12),
            text_color=text_secondary,
            justify="left",
            wraplength=340,
        )
        open_desc.pack(anchor="w", padx=18, pady=(0, 12))

        open_hint = ctk.CTkFrame(open_card, fg_color=surface_tertiary, corner_radius=12)
        open_hint.pack(fill="x", padx=18, pady=(0, 14))

        open_hint_label = ctk.CTkLabel(
            open_hint,
            text="Use this if you already have a workspace on disk.",
            font=("Arial", 12),
            text_color="#d4d4d4",
            justify="left",
            wraplength=320,
        )
        open_hint_label.pack(anchor="w", padx=12, pady=10)

        open_spacer = ctk.CTkFrame(open_card, fg_color="transparent", height=102)
        open_spacer.pack(fill="x", padx=18, pady=(0, 8))
        open_spacer.pack_propagate(False)

        open_button = ctk.CTkButton(
            open_card,
            text="Choose Folder",
            height=40,
            fg_color=button_neutral,
            hover_color=button_neutral_hover,
            text_color=text_primary,
            command=self._handle_open_folder,
        )
        open_button.pack(fill="x", padx=18, pady=(0, 18), side="bottom")

        recent_section = ctk.CTkFrame(
            main_frame,
            fg_color=surface_primary,
            corner_radius=18,
            border_width=1,
            border_color=border_color,
        )
        recent_section.grid(row=2, column=0, sticky="nsew")

        recent_title = ctk.CTkLabel(
            recent_section,
            text="Recent Projects",
            font=("Arial", 18, "bold"),
            text_color=text_primary,
        )
        recent_title.pack(anchor="w", padx=18, pady=(18, 4))

        recent_desc = ctk.CTkLabel(
            recent_section,
            text="Open one of the folders you worked on recently.",
            font=("Arial", 12),
            text_color=text_secondary,
        )
        recent_desc.pack(anchor="w", padx=18, pady=(0, 12))

        recent_list = ctk.CTkScrollableFrame(
            recent_section,
            fg_color=surface_tertiary,
            corner_radius=12,
            height=280,
            scrollbar_button_color="#5a5a5a",
            scrollbar_button_hover_color="#787878",
        )
        recent_list.pack(fill="both", expand=True, padx=12, pady=(0, 12))

        if not self.recent_projects:
            empty_label = ctk.CTkLabel(
                recent_list,
                text="No recent projects yet. Open a folder or create a project to see it here.",
                font=("Arial", 12),
                text_color=text_secondary,
                justify="center",
                wraplength=600,
            )
            empty_label.pack(anchor="center", pady=48, padx=18)
            return

        for item in self.recent_projects:
            item_frame = ctk.CTkFrame(
                recent_list,
                fg_color=surface_secondary,
                corner_radius=14,
                border_width=1,
                border_color=border_color,
            )
            item_frame.pack(fill="x", padx=4, pady=6)
            item_frame.grid_columnconfigure(0, weight=1)

            name_label = ctk.CTkLabel(
                item_frame,
                text=item.name,
                font=("Arial", 13, "bold"),
                text_color=text_primary,
                anchor="w",
            )
            name_label.grid(row=0, column=0, sticky="ew", padx=(14, 10), pady=(12, 2))

            path_label = ctk.CTkLabel(
                item_frame,
                text=item.path,
                font=("Consolas", 10),
                text_color=text_secondary,
                justify="left",
                anchor="w",
                wraplength=560,
            )
            path_label.grid(row=1, column=0, sticky="ew", padx=(14, 10), pady=2)

            time_label = ctk.CTkLabel(
                item_frame,
                text=f"Last opened: {self.format_last_opened(item.last_opened)}",
                font=("Arial", 11),
                text_color=accent_color,
                anchor="w",
            )
            time_label.grid(row=2, column=0, sticky="ew", padx=(14, 10), pady=(2, 12))

            open_recent_button = ctk.CTkButton(
                item_frame,
                text="Open",
                width=88,
                height=34,
                fg_color=button_neutral,
                hover_color=button_neutral_hover,
                text_color=text_primary,
                command=lambda target=item.path: self._handle_open_recent(target),
            )
            open_recent_button.grid(row=0, column=1, rowspan=3, padx=(0, 12), pady=12)

    def _handle_create_project(self):
        self.feedback_var.set("")
        project_name = self.project_name_var.get().strip()
        if not project_name:
            self.feedback_var.set("Project name is required.")
            return

        success, error_message = self.on_create_project(project_name)
        if success:
            self.close()
            return

        if error_message:
            self.feedback_var.set(error_message)

    def _handle_open_folder(self):
        self.feedback_var.set("")
        if self.on_open_folder():
            self.close()

    def _handle_open_recent(self, path: str):
        self.feedback_var.set("")
        if self.on_open_recent(path):
            self.close()