import customtkinter as ctk
import json
import os
import requests
import uuid
from typing import Any, Optional
from collections.abc import Callable
from ui.themed_toplevel import ThemedToplevel
from core.settings_manager import clear_runtime_provider_api_keys, get_app_dir, set_setting
from core.remote_model_client import refresh_remote_client


def load_saved_profile_session() -> tuple[Optional[dict[str, Any]], Optional[str]]:
    """Load the saved vato.tr session snapshot from disk."""
    session_path = os.path.join(get_app_dir(), "user_session.json")
    if not os.path.exists(session_path):
        return None, None

    try:
        with open(session_path, encoding='utf-8') as f:
            data = json.load(f)
    except Exception:
        return None, None

    user = data.get('user')
    token = str(data.get('token') or '').strip() or None
    if not isinstance(user, dict):
        user = None
    return user, token


class ProfileDialog:
    """Login/Register dialog for vato.tr integration"""

    def __init__(self, parent, on_login_callback: Optional[Callable] = None, on_session_changed: Optional[Callable] = None):
        self.parent = parent
        self.on_login_callback = on_login_callback
        self.on_session_changed = on_session_changed
        self.dialog: Optional[ThemedToplevel] = None
        self.current_user: Optional[dict[str, Any]] = None
        self.session_token = None
        self.device_id = self._get_device_id()

        # Load saved session if exists
        self._load_session()

    def _get_device_id(self) -> str:
        """Get or create unique device ID for this computer"""
        device_file = os.path.join(get_app_dir(), "device_id.txt")
        if os.path.exists(device_file):
            try:
                with open(device_file) as f:
                    return f.read().strip()
            except Exception:
                pass
        # Create new device ID
        device_id = str(uuid.uuid4())
        try:
            with open(device_file, 'w') as f:
                f.write(device_id)
        except Exception:
            pass
        return device_id

    def _load_session(self):
        """Load saved user session"""
        self.current_user, self.session_token = load_saved_profile_session()

    def _notify_session_changed(self):
        callback = self.on_session_changed
        if not callable(callback):
            return
        try:
            callback(self.current_user, self.session_token)
        except Exception:
            pass

    def _save_session(self, user_data: dict, token: str):
        """Save user session to disk"""
        session_path = os.path.join(get_app_dir(), "user_session.json")
        try:
            with open(session_path, 'w', encoding='utf-8') as f:
                json.dump({'user': user_data, 'token': token}, f, indent=2)
            self.current_user = user_data
            self.session_token = token

            # Keep Auto Model remote auth in sync with profile login state.
            clear_runtime_provider_api_keys()
            set_setting("remote_api_token", token or "")
            refresh_remote_client()
            self._notify_session_changed()
        except Exception as e:
            print(f"Failed to save session: {e}")

    def _clear_session(self):
        """Clear saved session"""
        session_path = os.path.join(get_app_dir(), "user_session.json")
        if os.path.exists(session_path):
            try:
                os.remove(session_path)
            except Exception:
                pass
        self.current_user = None
        self.session_token = None

        # Clear remote auth token as well.
        try:
            clear_runtime_provider_api_keys()
            set_setting("remote_api_token", "")
            refresh_remote_client()
            self._notify_session_changed()
        except Exception:
            pass

    def show(self):
        """Show the profile dialog"""
        self.dialog = ThemedToplevel(self.parent, title="Profile - vato.tr", width=500, height=600, resizable=(False, False))

        self._build_ui()

        # Show as modal
        self.dialog.show_modal(self.parent)

    def _build_ui(self):
        """Build the dialog UI"""
        dialog = self.dialog
        if dialog is None:
            return
        # Main container - use content_frame from ThemedToplevel
        main_frame = ctk.CTkFrame(dialog.content_frame, fg_color="transparent")
        main_frame.pack(fill="both", expand=True, padx=20, pady=20)

        if self.current_user:
            self._build_logged_in_ui(main_frame)
        else:
            self._build_login_ui(main_frame)

    def _build_logged_in_ui(self, parent):
        """Build UI for logged in user"""
        user = self.current_user
        if user is None:
            return
        # Welcome message
        welcome_label = ctk.CTkLabel(
            parent,
            text=f"Welcome, {user.get('username', 'User')}!",
            font=("Arial", 18, "bold")
        )
        welcome_label.pack(pady=(20, 10))

        # User info
        info_frame = ctk.CTkFrame(parent, fg_color="#2b2b2b")
        info_frame.pack(fill="x", pady=20, padx=10)

        # Username
        username_label = ctk.CTkLabel(
            info_frame,
            text=f"Username: {user.get('username', 'N/A')}",
            font=("Arial", 12)
        )
        username_label.pack(pady=5, padx=10, anchor="w")

        # Email
        email_label = ctk.CTkLabel(
            info_frame,
            text=f"Email: {user.get('email', 'N/A')}",
            font=("Arial", 12)
        )
        email_label.pack(pady=5, padx=10, anchor="w")

        # Role
        if 'role' in user:
            role_label = ctk.CTkLabel(
                info_frame,
                text=f"Role: {str(user['role']).capitalize()}",
                font=("Arial", 12)
            )
            role_label.pack(pady=5, padx=10, anchor="w")

        # Account created
        if 'created_at' in user:
            created_label = ctk.CTkLabel(
                info_frame,
                text=f"Member since: {str(user['created_at'])[:10]}",
                font=("Arial", 12)
            )
            created_label.pack(pady=5, padx=10, anchor="w")

        # Status
        has_remote_session = bool(self.current_user and self.session_token)
        status_text = "✓ Signed in to vato.tr" if has_remote_session else "⚠ Session loaded locally"
        status_color = "#4CAF50" if has_remote_session else "#facc15"
        sync_text = (
            "Your vato.tr session is active on this device."
            if has_remote_session
            else "Open the profile dialog again to re-authenticate if sync actions fail."
        )

        status_label = ctk.CTkLabel(
            parent,
            text=status_text,
            font=("Arial", 12),
            text_color=status_color
        )
        status_label.pack(pady=20)

        # Sync info
        sync_label = ctk.CTkLabel(
            parent,
            text=sync_text,
            font=("Arial", 11),
            wraplength=400
        )
        sync_label.pack(pady=10)

        # Logout button
        logout_btn = ctk.CTkButton(
            parent,
            text="Logout",
            fg_color="#dc3545",
            hover_color="#c82333",
            command=self._logout
        )
        logout_btn.pack(pady=30)

        # Close button
        close_btn = ctk.CTkButton(
            parent,
            text="Close",
            fg_color="transparent",
            hover_color="#333333",
            command=self.close_dialog
        )
        close_btn.pack(pady=10)

    def _build_login_ui(self, parent):
        """Build login/register UI"""
        # Title
        title_label = ctk.CTkLabel(
            parent,
            text="Connect to vato.tr",
            font=("Arial", 20, "bold")
        )
        title_label.pack(pady=(10, 5))

        # Subtitle
        subtitle_label = ctk.CTkLabel(
            parent,
            text="Login or create an account to sync with vato.tr",
            font=("Arial", 12),
            wraplength=400
        )
        subtitle_label.pack(pady=(0, 20))

        # Tab view for Login/Register
        tabview = ctk.CTkTabview(parent, width=450)
        tabview.pack(fill="both", expand=True, pady=10)

        # Login Tab
        login_tab = tabview.add("Login")
        self._build_login_tab(login_tab)

        # Register Tab
        register_tab = tabview.add("Register")
        self._build_register_tab(register_tab)

        # Close button
        close_btn = ctk.CTkButton(
            parent,
            text="Close",
            fg_color="transparent",
            hover_color="#333333",
            command=self.close_dialog
        )
        close_btn.pack(pady=15)

    def _build_login_tab(self, parent):
        """Build login form"""
        # Username
        username_label = ctk.CTkLabel(parent, text="Username:", font=("Arial", 12))
        username_label.pack(pady=(20, 5), padx=20, anchor="w")

        self.login_username = ctk.CTkEntry(parent, width=400, placeholder_text="Enter your vato.tr username")
        self.login_username.pack(pady=5, padx=20)

        # Password
        pass_label = ctk.CTkLabel(parent, text="Password:", font=("Arial", 12))
        pass_label.pack(pady=(15, 5), padx=20, anchor="w")

        self.login_password = ctk.CTkEntry(parent, width=400, show="●", placeholder_text="Enter your password")
        self.login_password.pack(pady=5, padx=20)

        # Error message
        self.login_error = ctk.CTkLabel(
            parent,
            text="",
            font=("Arial", 11),
            text_color="#dc3545",
            wraplength=400
        )
        self.login_error.pack(pady=10)

        # Login button
        login_btn = ctk.CTkButton(
            parent,
            text="Login",
            fg_color="#007bff",
            hover_color="#0056b3",
            command=self._do_login
        )
        login_btn.pack(pady=20)

        # Bind Enter key
        self.login_password.bind("<Return>", lambda e: self._do_login())

    def _build_register_tab(self, parent):
        """Build register form"""
        form_frame = ctk.CTkScrollableFrame(parent, width=430, height=320, fg_color="transparent")
        form_frame.pack(fill="both", expand=True, padx=8, pady=6)

        # Username
        username_label = ctk.CTkLabel(form_frame, text="Username:", font=("Arial", 12))
        username_label.pack(pady=(15, 5), padx=20, anchor="w")

        self.register_username = ctk.CTkEntry(form_frame, width=400, placeholder_text="Choose a username (4-25 chars)")
        self.register_username.pack(pady=5, padx=20)

        # Email
        email_label = ctk.CTkLabel(form_frame, text="Email:", font=("Arial", 12))
        email_label.pack(pady=(10, 5), padx=20, anchor="w")

        self.register_email = ctk.CTkEntry(form_frame, width=400, placeholder_text="your@email.com")
        self.register_email.pack(pady=5, padx=20)

        # Password
        pass_label = ctk.CTkLabel(form_frame, text="Password:", font=("Arial", 12))
        pass_label.pack(pady=(10, 5), padx=20, anchor="w")

        self.register_password = ctk.CTkEntry(form_frame, width=400, show="●", placeholder_text="Min 4 characters")
        self.register_password.pack(pady=5, padx=20)

        # Confirm Password
        confirm_label = ctk.CTkLabel(form_frame, text="Confirm Password:", font=("Arial", 12))
        confirm_label.pack(pady=(10, 5), padx=20, anchor="w")

        self.register_confirm = ctk.CTkEntry(form_frame, width=400, show="●", placeholder_text="Re-enter password")
        self.register_confirm.pack(pady=5, padx=20)

        # Error message
        self.register_error = ctk.CTkLabel(
            form_frame,
            text="",
            font=("Arial", 11),
            text_color="#dc3545",
            wraplength=400
        )
        self.register_error.pack(pady=5)

        # Register button
        register_btn = ctk.CTkButton(
            form_frame,
            text="Create Account",
            fg_color="#28a745",
            hover_color="#1e7e34",
            command=self._do_register
        )
        register_btn.pack(pady=15)

        # Bind Enter key
        self.register_confirm.bind("<Return>", lambda e: self._do_register())

    def _do_login(self):
        """Handle login"""
        username = self.login_username.get().strip()
        password = self.login_password.get()

        if not username or not password:
            self.login_error.configure(text="Please enter both username and password")
            return

        try:
            response = self._call_auth_api("login", {"username": username, "password": password})

            if response.get("success"):
                self._save_session(response["user"], response["token"])
                if self.on_login_callback:
                    self.on_login_callback(response["user"])
                self._refresh_dialog()
            else:
                self.login_error.configure(text=response.get("error", "Login failed"))

        except Exception as e:
            self.login_error.configure(text=f"Connection error: {str(e)}")

    def _do_register(self):
        """Handle registration"""
        username = self.register_username.get().strip()
        email = self.register_email.get().strip()
        password = self.register_password.get()
        confirm = self.register_confirm.get()

        # Validation
        if not all([username, email, password]):
            self.register_error.configure(text="Please fill all fields")
            return

        if password != confirm:
            self.register_error.configure(text="Passwords do not match")
            return

        if len(password) < 4:
            self.register_error.configure(text="Password must be at least 4 characters")
            return

        if len(username) < 4:
            self.register_error.configure(text="Username must be at least 4 characters")
            return

        try:
            response = self._call_auth_api("register", {
                "username": username,
                "email": email,
                "password": password
            })

            if response.get("success"):
                # Show success message instead of auto-login
                self.register_error.configure(
                    text=response.get("message", "Registration successful! Check your email."),
                    text_color="#28a745"
                )
            else:
                self.register_error.configure(text=response.get("error", "Registration failed"))

        except Exception as e:
            self.register_error.configure(text=f"Connection error: {str(e)}")

    def _get_auth_url(self) -> str:
        try:
            from core.remote_model_client import get_remote_client
            client = get_remote_client()
            return client.auth_api_url
        except Exception:
            return "https://vato.tr/api/auth.php"

    def _call_auth_api(self, action: str, data: dict) -> dict:
        """Call vato.tr authentication API"""
        api_url = f"{self._get_auth_url()}?action={action}"

        # Add device_id to all requests
        data['device_id'] = self.device_id

        try:
            response = requests.post(api_url, json=data, timeout=30, headers={
                'Content-Type': 'application/json',
                'Accept': 'application/json'
            })
            return response.json()
        except requests.exceptions.ConnectionError:
            return {"success": False, "error": "Cannot connect to vato.tr. Please check your internet connection."}
        except requests.exceptions.Timeout:
            return {"success": False, "error": "Connection timeout. Please try again."}
        except Exception as e:
            return {"success": False, "error": f"API Error: {str(e)}"}

    def _logout(self):
        """Handle logout"""
        self._clear_session()
        self._refresh_dialog()

    def _refresh_dialog(self):
        """Refresh dialog content after login/logout"""
        dialog = self.dialog
        if dialog is None:
            return
        # Clear existing widgets from content_frame only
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

    def is_logged_in(self) -> bool:
        """Check if user is logged in"""
        return self.session_token is not None and self.current_user is not None

    def get_user(self) -> Optional[dict]:
        """Get current user data"""
        return self.current_user

    def get_token(self) -> Optional[str]:
        """Get session token"""
        return self.session_token
