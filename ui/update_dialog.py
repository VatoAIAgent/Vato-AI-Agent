import customtkinter as ctk
from typing import Dict, Any, Optional
from ui.themed_toplevel import ThemedToplevel
from core.update_checker import update_checker
import webbrowser


class UpdateDialog:
    """Update dialog for checking and downloading updates"""

    def __init__(self, parent, update_info: Dict[str, Any]):
        self.parent = parent
        self.update_info = update_info
        self.dialog: Optional[ThemedToplevel] = None

    def show(self):
        """Show the update dialog"""
        self.dialog = ThemedToplevel(self.parent, title="Update - Vato AI Agent", width=500, height=450, resizable=(False, False))

        self._build_ui()

        # Show as modal
        self.dialog.show_modal(self.parent)

    def _build_ui(self):
        """Build the dialog UI"""
        dialog = self.dialog
        if dialog is None:
            return
        main_frame = ctk.CTkFrame(dialog.content_frame, fg_color="transparent")
        main_frame.pack(fill="both", expand=True, padx=20, pady=20)

        if self.update_info.get('success'):
            if self.update_info.get('has_update'):
                self._build_update_available_ui(main_frame)
            else:
                self._build_up_to_date_ui(main_frame)
        else:
            self._build_error_ui(main_frame)

    def _build_update_available_ui(self, parent):
        """Build UI when update is available"""
        # Title
        title_label = ctk.CTkLabel(
            parent,
            text="New Update Available!",
            font=("Arial", 20, "bold"),
            text_color="#4CAF50"
        )
        title_label.pack(pady=(10, 5))

        # Version info
        version_frame = ctk.CTkFrame(parent, fg_color="#2b2b2b")
        version_frame.pack(fill="x", pady=15, padx=10)

        current_version_label = ctk.CTkLabel(
            version_frame,
            text=f"Current Version: {self.update_info.get('current_version', 'N/A')}",
            font=("Arial", 12)
        )
        current_version_label.pack(pady=5, padx=10, anchor="w")

        latest_version_label = ctk.CTkLabel(
            version_frame,
            text=f"Latest Version: {self.update_info.get('latest_version', 'N/A')}",
            font=("Arial", 12, "bold"),
            text_color="#4CAF50"
        )
        latest_version_label.pack(pady=5, padx=10, anchor="w")

        # Critical update warning
        if self.update_info.get('is_critical'):
            warning_label = ctk.CTkLabel(
                parent,
                text="⚠️ This is a critical update. It is highly recommended to update.",
                font=("Arial", 11),
                text_color="#ff9800",
                wraplength=400
            )
            warning_label.pack(pady=5)

        # Changelog
        changelog_frame = ctk.CTkFrame(parent, fg_color="#1e1e1e")
        changelog_frame.pack(fill="both", expand=True, pady=15, padx=10)

        changelog_label = ctk.CTkLabel(
            changelog_frame,
            text="What's New:",
            font=("Arial", 12, "bold")
        )
        changelog_label.pack(pady=(10, 5), padx=10, anchor="w")

        changelog_text = ctk.CTkLabel(
            changelog_frame,
            text=self.update_info.get('changelog', 'No changelog available.'),
            font=("Arial", 11),
            wraplength=400,
            justify="left"
        )
        changelog_text.pack(pady=5, padx=10, anchor="w")

        # File size info
        file_size = self.update_info.get('file_size', 0)
        if file_size > 0:
            size_mb = file_size / (1024 * 1024)
            size_label = ctk.CTkLabel(
                parent,
                text=f"Download Size: {size_mb:.1f} MB",
                font=("Arial", 10),
                text_color="#888888"
            )
            size_label.pack(pady=5)

        # Buttons
        button_frame = ctk.CTkFrame(parent, fg_color="transparent")
        button_frame.pack(pady=20)

        download_btn = ctk.CTkButton(
            button_frame,
            text="Download Update",
            fg_color="#4CAF50",
            hover_color="#45a049",
            width=150,
            command=self._download_update
        )
        download_btn.pack(side="left", padx=5)

        later_btn = ctk.CTkButton(
            button_frame,
            text="Later",
            fg_color="transparent",
            hover_color="#333333",
            width=100,
            command=self.close_dialog
        )
        later_btn.pack(side="left", padx=5)

    def _build_up_to_date_ui(self, parent):
        """Build UI when already up to date"""
        # Title
        title_label = ctk.CTkLabel(
            parent,
            text="You're Up to Date!",
            font=("Arial", 20, "bold"),
            text_color="#4CAF50"
        )
        title_label.pack(pady=(30, 10))

        # Version info
        version_label = ctk.CTkLabel(
            parent,
            text=f"Current Version: {self.update_info.get('current_version', 'N/A')}",
            font=("Arial", 14)
        )
        version_label.pack(pady=10)

        # Message
        message_label = ctk.CTkLabel(
            parent,
            text="You have the latest version of Vato AI Agent.",
            font=("Arial", 12),
            wraplength=400
        )
        message_label.pack(pady=10)

        # Close button
        close_btn = ctk.CTkButton(
            parent,
            text="Close",
            fg_color="transparent",
            hover_color="#333333",
            width=100,
            command=self.close_dialog
        )
        close_btn.pack(pady=30)

    def _build_error_ui(self, parent):
        """Build UI when update check failed"""
        # Title
        title_label = ctk.CTkLabel(
            parent,
            text="Update Check Failed",
            font=("Arial", 18, "bold"),
            text_color="#dc3545"
        )
        title_label.pack(pady=(30, 10))

        # Error message
        error_label = ctk.CTkLabel(
            parent,
            text=self.update_info.get('error', 'Unknown error occurred'),
            font=("Arial", 12),
            text_color="#dc3545",
            wraplength=400
        )
        error_label.pack(pady=10)

        # Retry button
        retry_btn = ctk.CTkButton(
            parent,
            text="Retry",
            fg_color="#007bff",
            hover_color="#0056b3",
            width=100,
            command=self._retry_check
        )
        retry_btn.pack(pady=20)

        # Close button
        close_btn = ctk.CTkButton(
            parent,
            text="Close",
            fg_color="transparent",
            hover_color="#333333",
            width=100,
            command=self.close_dialog
        )
        close_btn.pack(pady=5)

    def _download_update(self):
        """Download the update"""
        download_url = self.update_info.get('download_url')
        if download_url:
            # Open download URL in default browser
            webbrowser.open(download_url)
            self.close_dialog()

    def _retry_check(self):
        """Retry update check"""
        result = update_checker.check_for_updates()
        self.update_info = result
        dialog = self.dialog
        if dialog is None:
            return
        # Clear existing widgets
        for widget in dialog.content_frame.winfo_children():
            widget.destroy()
        # Rebuild UI
        self._build_ui()

    def close_dialog(self):
        dialog = self.dialog
        self.dialog = None
        if dialog is None:
            return
        try:
            if dialog.winfo_exists():
                dialog.destroy()
        except Exception:
            pass
