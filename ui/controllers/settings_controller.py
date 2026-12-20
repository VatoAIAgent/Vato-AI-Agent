"""
Settings Controller - Ayarlar ve yapılandırma yönetimi
Tercihleri yükle/kaydet, diyalogları yönet
"""

import os
import json
import logging
import subprocess
import sys
import threading
from .base_controller import BaseController
from ui.themed_toplevel import ThemedToplevel
from core.settings_manager import get_app_dir


if sys.platform == "win32":
    _SUBPROCESS_FLAGS = subprocess.CREATE_NO_WINDOW
else:
    _SUBPROCESS_FLAGS = 0


class SettingsController(BaseController):
    """
    Ayarlar ve yapılandırma
    - Tercih yönetimi
    - Ayarlar diyaloğu
    - Yapılandırma dosyaları
    """
    
    def open_settings_dialog(self):
        """Ayarlar penceresini aç"""
        if hasattr(self.main_window, 'open_settings_dialog'):
            self.main_window.open_settings_dialog()
        else:
            self.show_message("Ayarlar penceresi yok", "info")
    
    def open_prompt_dialog(self):
        """İstem diyalogunu aç"""
        if hasattr(self.main_window, 'open_prompt_dialog'):
            self.main_window.open_prompt_dialog()
    
    def save_preferences(self):
        """Tercihleri kaydet"""
        try:
            if hasattr(self.main_window, 'settings_manager'):
                self.main_window.settings_manager.save()
                self.show_message("Ayarlar kaydedildi")
        except Exception as e:
            self.show_message(f"Ayar kaydı hatası: {e}", "error")
    
    def load_preferences(self):
        """Tercihleri yükle"""
        try:
            if hasattr(self.main_window, 'settings_manager'):
                self.main_window.settings_manager.load()
                self.show_message("Ayarlar yüklendi")
        except Exception as e:
            self.show_message(f"Ayar yükleme hatası: {e}", "error")
    
    def reset_preferences(self):
        """Tercihleri sıfırla"""
        try:
            if hasattr(self.main_window, 'settings_manager'):
                self.main_window.settings_manager.reset()
                self.show_message("Ayarlar sıfırlandı")
        except Exception as e:
            self.show_message(f"Ayar sıfırlama hatası: {e}", "error")
    
    def on_prompt_config_changed(self):
        """İstem konfigürasyonu değiştiğinde çaling"""
        self.show_message("İstem yapılandırması güncellendi")
    
    def on_settings_changed(self):
        """Ayarlar değiştiğinde çalış"""
        # UI'ı yenile
        if hasattr(self.main_window, 'refresh_ui'):
            self.main_window.refresh_ui()
    
    def set_editor_font(self, font_name, font_size):
        """Editor yazı türünü ayarla"""
        editor = self.get_editor()
        if editor:
            try:
                editor.config(font=(font_name, font_size))
                self.show_message(f"Yazı tipi: {font_name} {font_size}pt")
            except Exception as e:
                self.show_message(f"Yazı tipi hatası: {e}", "error")
    
    def get_setting(self, key, default=None):
        """Ayar değeri getir"""
        if hasattr(self.main_window, 'settings_manager'):
            return self.main_window.settings_manager.get(key, default)
        return super().get_setting(key, default)
    
    def set_setting(self, key, value):
        """Ayar değeri ayarla"""
        if hasattr(self.main_window, 'settings_manager'):
            self.main_window.settings_manager.set(key, value)
            return
        super().set_setting(key, value)

    # ========================================================================
    # PYTHON ENVIRONMENT METHODS
    # ========================================================================

    def load_saved_python_interpreter_path(self):
        try:
            settings_file = os.path.join(get_app_dir(), "python_interpreter.json")
            if os.path.exists(settings_file):
                with open(settings_file, encoding='utf-8') as handle:
                    data = json.load(handle)
                return data.get('path')
        except Exception as exc:
            logging.debug(f"Saved interpreter load failed: {exc}")
        return None

    def save_python_interpreter_setting(self, interpreter):
        settings_file = os.path.join(get_app_dir(), "python_interpreter.json")
        with open(settings_file, 'w', encoding='utf-8') as handle:
            json.dump(interpreter, handle, ensure_ascii=False, indent=2)

    def _safe_python_version(self, python_path: str, default: str = "Unknown", timeout: int = 5) -> str:
        try:
            result = subprocess.run(
                [python_path, "--version"],
                capture_output=True,
                text=True,
                timeout=timeout,
                creationflags=_SUBPROCESS_FLAGS,
            )
            output = str(result.stdout or result.stderr or "").strip()
            if result.returncode == 0 and output:
                return output.split()[-1]
        except Exception:
            pass
        return default

    def find_python_interpreters(self):
        interpreters = []
        seen_paths = set()

        def add_interpreter(path: str, name: str, version: str):
            normalized = os.path.abspath(str(path or '').strip()) if path else ''
            if not normalized or normalized in seen_paths or not os.path.exists(normalized):
                return
            seen_paths.add(normalized)
            interpreters.append({
                'path': normalized,
                'name': name,
                'version': version,
            })

        current_python = sys.executable
        add_interpreter(
            current_python,
            f"Current Python ({os.path.basename(current_python)})",
            f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}",
        )

        if sys.platform == "win32":
            try:
                import winreg
            except ImportError:
                winreg = None

            py_launcher = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "py.exe")
            if os.path.exists(py_launcher) and os.path.abspath(py_launcher) != os.path.abspath(current_python):
                add_interpreter(py_launcher, "Python Launcher (py.exe)", "Multiple")

            common_paths = [
                r"C:\Python313\python.exe",
                r"C:\Python312\python.exe",
                r"C:\Python311\python.exe",
                r"C:\Python310\python.exe",
                r"C:\Python39\python.exe",
                r"C:\Program Files\Python313\python.exe",
                r"C:\Program Files\Python312\python.exe",
                r"C:\Program Files\Python311\python.exe",
                r"C:\Program Files\Python310\python.exe",
                r"C:\Program Files\Python39\python.exe",
                r"C:\Program Files (x86)\Python313\python.exe",
                r"C:\Program Files (x86)\Python312\python.exe",
                r"C:\Program Files (x86)\Python311\python.exe",
                r"C:\Program Files (x86)\Python310\python.exe",
                r"C:\Program Files (x86)\Python39\python.exe",
                r"C:\Users\{}\AppData\Local\Programs\Python\Python313\python.exe".format(os.environ.get('USERNAME', '')),
                r"C:\Users\{}\AppData\Local\Programs\Python\Python312\python.exe".format(os.environ.get('USERNAME', '')),
                r"C:\Users\{}\AppData\Local\Programs\Python\Python311\python.exe".format(os.environ.get('USERNAME', '')),
                r"C:\Users\{}\AppData\Local\Programs\Python\Python310\python.exe".format(os.environ.get('USERNAME', '')),
            ]

            for path in common_paths:
                if not os.path.exists(path):
                    continue
                version = self._safe_python_version(
                    path,
                    default=(
                        "3.13" if "313" in path else
                        "3.12" if "312" in path else
                        "3.11" if "311" in path else
                        "3.10" if "310" in path else
                        "3.9" if "39" in path else
                        "Unknown"
                    ),
                )
                add_interpreter(path, f"Python {version}", version)

            if winreg:
                try:
                    python_roots = [
                        r"SOFTWARE\Python\PythonCore",
                        r"SOFTWARE\Python\PythonCore\3.13",
                        r"SOFTWARE\Python\PythonCore\3.12",
                        r"SOFTWARE\Python\PythonCore\3.11",
                        r"SOFTWARE\Python\PythonCore\3.10",
                        r"SOFTWARE\Python\PythonCore\3.9",
                    ]
                    for root_key in [winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER]:
                        for python_root in python_roots:
                            try:
                                with winreg.OpenKey(root_key, python_root) as key:
                                    install_path = winreg.QueryValueEx(key, "InstallPath")[0]
                                    python_exe = os.path.join(install_path, "python.exe")
                                    version = python_root.split('\\')[-1] if '\\' in python_root else "Unknown"
                                    add_interpreter(python_exe, f"Python {version}", version)
                            except Exception:
                                continue
                except Exception as exc:
                    logging.debug(f"Python registry scan failed: {exc}")
        else:
            for path in [
                "/usr/bin/python3",
                "/usr/bin/python",
                "/usr/local/bin/python3",
                "/opt/homebrew/bin/python3",
                "/home/linuxbrew/.linuxbrew/bin/python3",
            ]:
                if not os.path.exists(path):
                    continue
                version = self._safe_python_version(path)
                add_interpreter(path, f"Python {version}" if version != "Unknown" else f"Python ({os.path.basename(path)})", version)

        return interpreters

    def _run_on_ui_thread(self, callback, *args):
        if not callable(callback):
            return
        after = getattr(self.main_window, 'after', None)
        if callable(after):
            after(0, lambda cb=callback, cb_args=args: cb(*cb_args))
            return
        callback(*args)

    def find_python_interpreters_async(self, on_success=None, on_error=None):
        def _worker():
            try:
                interpreters = self.find_python_interpreters()
                self._run_on_ui_thread(on_success, interpreters)
            except Exception as exc:
                self._run_on_ui_thread(on_error, exc)

        threading.Thread(target=_worker, daemon=True).start()

    def create_virtual_environment(
        self,
        *,
        venv_name: str,
        venv_location: str,
        base_python: str,
        upgrade_pip: bool = True,
        install_packages: bool = False,
        common_packages=None,
    ) -> dict:
        normalized_name = str(venv_name or '').strip() or '.venv'
        normalized_location = str(venv_location or '').strip()
        normalized_python = str(base_python or '').strip()
        if not normalized_location:
            raise ValueError("Virtual environment location is required")
        if not normalized_python:
            raise ValueError("Base Python interpreter is required")

        venv_path = os.path.join(normalized_location, normalized_name)
        if os.path.exists(venv_path):
            raise FileExistsError(f"Virtual environment already exists: {venv_path}")

        result = subprocess.run(
            [normalized_python, "-m", "venv", venv_path],
            capture_output=True,
            text=True,
            creationflags=_SUBPROCESS_FLAGS,
        )
        if result.returncode != 0:
            message = str(result.stderr or result.stdout or "Failed to create virtual environment").strip()
            raise RuntimeError(message)

        venv_python = (
            os.path.join(venv_path, "Scripts", "python.exe")
            if sys.platform == "win32"
            else os.path.join(venv_path, "bin", "python")
        )
        if not os.path.exists(venv_python):
            raise RuntimeError(f"Virtual environment created but python executable missing: {venv_python}")

        warnings = []
        if upgrade_pip:
            pip_result = subprocess.run(
                [venv_python, "-m", "pip", "install", "--upgrade", "pip"],
                capture_output=True,
                text=True,
                creationflags=_SUBPROCESS_FLAGS,
            )
            if pip_result.returncode != 0:
                warnings.append(str(pip_result.stderr or pip_result.stdout or "pip upgrade failed").strip())

        packages = list(common_packages or ["requests", "numpy", "pandas"])
        if install_packages and packages:
            package_result = subprocess.run(
                [venv_python, "-m", "pip", "install", *packages],
                capture_output=True,
                text=True,
                creationflags=_SUBPROCESS_FLAGS,
            )
            if package_result.returncode != 0:
                warnings.append(str(package_result.stderr or package_result.stdout or "package installation failed").strip())

        version = self._safe_python_version(
            venv_python,
            default=f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}",
        )
        interpreter = {
            'path': venv_python,
            'name': f"{normalized_name} (virtual environment)",
            'version': version,
        }
        return {
            'venv_path': venv_path,
            'venv_python': venv_python,
            'interpreter': interpreter,
            'warnings': warnings,
        }

    def create_virtual_environment_async(self, *, on_success=None, on_error=None, **config):
        def _worker():
            try:
                result = self.create_virtual_environment(**config)
                self._run_on_ui_thread(on_success, result)
            except Exception as exc:
                self._run_on_ui_thread(on_error, exc)

        threading.Thread(target=_worker, daemon=True).start()
    
    # ========================================================================
    # PHASE 7: SETTINGS & MODEL MANAGEMENT METHODS
    # ========================================================================
    
    # Sub-area A: Settings/Theme Methods (7 methods)
    
    def open_settings_dialog_full(self):
        """Open settings dialog with full functionality"""
        try:
            if hasattr(self.main_window, 'settings_dialog') and self.main_window.settings_dialog:
                # Check if dialog window still exists
                if hasattr(self.main_window.settings_dialog, 'dialog') and self.main_window.settings_dialog.dialog:
                    try:
                        self.main_window.settings_dialog.dialog.lift()
                        self.main_window.settings_dialog.dialog.focus_force()
                        return
                    except Exception:
                        pass
                # Clear invalid reference
                self.main_window.settings_dialog = None
            
            from ui.settings_dialog import SettingsDialog
            dialog = SettingsDialog(
                self.main_window,
                on_settings_changed=self.on_settings_changed_full
            )
            self.main_window.settings_dialog = dialog
            dialog.show()
        except Exception as e:
            self.show_message(f"Settings dialog error: {e}", "error")
    
    def on_prompt_config_changed_full(self):
        """Handle prompt configuration changes"""
        try:
            # Reload prompt configuration
            if hasattr(self.main_window, 'prompt_manager'):
                self.main_window.prompt_manager.reload()
            # Update AI context
            if hasattr(self.main_window, 'ai_engine'):
                self.main_window.ai_engine.update_system_context(reload_prompts=True)
            self.show_message("Prompt configuration updated")
        except Exception as e:
            self.show_message(f"Prompt config update error: {e}", "error")
    
    def on_settings_changed_full(self, updates: dict):
        """Handle settings changes with updates dict"""
        try:
            # Apply theme changes
            if 'theme' in updates:
                import customtkinter as ctk

                theme_name = str(updates['theme']).strip().lower()
                resolved_theme = theme_name if theme_name in {"dark", "light", "system"} else "dark"
                ctk.set_appearance_mode(resolved_theme)
            # Apply font changes
            if 'editor_font' in updates:
                self.set_editor_font(updates['editor_font']['name'], updates['editor_font']['size'])

            project_context_keys = {
                'project_context_analyze_large_files',
                'project_context_max_content_analysis_mb',
            }
            if any(key in updates for key in project_context_keys):
                self._invalidate_project_context_caches()

            remote_state_keys = {
                'remote_auto_model_enabled',
                'remote_auto_model_temperature',
                'remote_guest_mode_enabled',
                'remote_guest_token',
            }
            analysis_state_keys = {
                'lsp_enabled',
                'python_lsp',
                'javascript_lsp',
                'spellcheck_enabled',
                'spellcheck_mode',
                'spellcheck_threshold',
                'ruff_enabled',
                'pyright_enabled',
                'python_analysis_on_type',
                'python_analysis_on_save',
            }
            lsp_config_keys = {
                'python_lsp',
                'javascript_lsp',
            }
            if any(key in updates for key in remote_state_keys):
                from core.remote_model_client import refresh_remote_client

                refresh_remote_client()

                current_model = ""
                try:
                    current_model = str(self.main_window.model_var.get() or "").strip()
                except Exception:
                    current_model = ""

                if current_model == "Auto Model":
                    current_model = "Auto Model 1"
                if current_model in {"Auto Model 1", "Auto Model 2"}:
                    slot = 2 if current_model == "Auto Model 2" else 1
                    self.refresh_auto_model_runtime(slot=slot, announce=False, apply_ui=True)

                if hasattr(self.main_window, '_refresh_model_profile_control_state'):
                    self.main_window._refresh_model_profile_control_state(current_model)
                if hasattr(self.main_window, '_refresh_temperature_control_state'):
                    self.main_window._refresh_temperature_control_state(current_model)
                if hasattr(self.main_window, '_refresh_profile_toolbar_state'):
                    self.main_window._refresh_profile_toolbar_state(current_model)

            if any(key in updates for key in analysis_state_keys):
                if any(key in updates for key in lsp_config_keys):
                    lsp_manager = getattr(self.main_window, 'lsp_manager', None)
                    refresh_lsp_settings = getattr(lsp_manager, 'refresh_settings', None)
                    if callable(refresh_lsp_settings):
                        refresh_lsp_settings()

                refresh_diagnostics = getattr(self.main_window, '_refresh_diagnostics_after_settings_change', None)
                if callable(refresh_diagnostics):
                    refresh_diagnostics()

            self.show_message("Settings applied successfully")
        except Exception as e:
            self.show_message(f"Settings update error: {e}", "error")

    def _invalidate_project_context_caches(self):
        """Force project-understanding caches to refresh after settings changes."""
        try:
            if hasattr(self.main_window, 'project_context'):
                self.main_window.project_context = None
            if hasattr(self.main_window, '_context_last_updated'):
                self.main_window._context_last_updated = 0.0

            ai_engine = getattr(self.main_window, 'ai_engine', None)
            suggestion_engine = getattr(ai_engine, 'suggestion_engine', None)
            context_cache = getattr(suggestion_engine, 'context_cache', None)
            if isinstance(context_cache, dict):
                context_cache.clear()

            try:
                from core.intelligent_suggestion_engine import intelligent_suggestion_engine

                if isinstance(getattr(intelligent_suggestion_engine, 'context_cache', None), dict):
                    intelligent_suggestion_engine.context_cache.clear()
            except Exception as cache_error:
                logging.debug(f"Global intelligent suggestion cache clear skipped: {cache_error}")
        except Exception as e:
            logging.debug(f"Project context cache invalidation skipped: {e}")
    
    def toggle_dark_theme(self):
        """Apply dark theme"""
        try:
            import customtkinter as ctk
            ctk.set_appearance_mode("dark")
            self.set_setting("theme", "dark")
            self.show_message("Dark theme applied")
        except Exception as e:
            self.show_message(f"Theme error: {e}", "error")
    
    def toggle_light_theme(self):
        """Apply light theme"""
        try:
            import customtkinter as ctk
            ctk.set_appearance_mode("light")
            self.set_setting("theme", "light")
            self.show_message("Light theme applied")
        except Exception as e:
            self.show_message(f"Theme error: {e}", "error")
    
    def set_dark_theme_only(self):
        """Set dark theme as only option"""
        try:
            import customtkinter as ctk
            ctk.set_appearance_mode("dark")
            ctk.deactivate_automatic_dpi_awareness()
            self.set_setting("theme", "dark")
            self.set_setting("theme_locked", True)
            self.show_message("Dark theme locked")
        except Exception as e:
            self.show_message(f"Theme lock error: {e}", "error")
    
    def apply_theme(self, theme_name: str):
        """Apply theme by name"""
        try:
            import customtkinter as ctk
            if theme_name in ["dark", "light", "system"]:
                ctk.set_appearance_mode(theme_name)
                self.set_setting("theme", theme_name)
                self.show_message(f"Theme: {theme_name}")
            else:
                self.show_message(f"Unknown theme: {theme_name}", "error")
        except Exception as e:
            self.show_message(f"Theme error: {e}", "error")
    
    def update_tools_status(self, tool_names: list, enabled: bool):
        """Update status of specific tools"""
        try:
            for tool in tool_names:
                self.set_setting(f"tool_{tool}_enabled", enabled)
            status = "enabled" if enabled else "disabled"
            self.show_message(f"Tools {status}: {', '.join(tool_names)}")
        except Exception as e:
            self.show_message(f"Tool update error: {e}", "error")
    
    # Sub-area B: Model Management Methods (16 methods)
    
    def load_models(self):
        """Load available AI models into model_menu"""
        try:
            all_models = []

            # Auto Model slots (1 = existing behavior, 2 = second remote profile)
            all_models.append("Auto Model 1")
            all_models.append("Auto Model 2")

            # 1) Ollama local models
            if hasattr(self.main_window, 'ai_engine'):
                try:
                    ollama_models = self.main_window.ai_engine.get_models()
                    if ollama_models:
                        all_models.extend(ollama_models)
                except Exception:
                    pass

            # 2) Stored provider models
            if hasattr(self.main_window, 'settings_manager'):
                provider_models = self.main_window.settings_manager.get("provider_models", {})
                if isinstance(provider_models, dict):
                    for _prov, models in provider_models.items():
                        if isinstance(models, list):
                            for m in models:
                                if m and m not in all_models:
                                    all_models.append(m)

            # 3) Update UI
            if not all_models:
                all_models = ["Auto Model", "No Models Found"]

            self.main_window.available_models = all_models

            if hasattr(self.main_window, 'model_menu'):
                self.main_window.model_menu.configure(values=all_models)
                # Keep current selection if valid, otherwise pick first
                if hasattr(self.main_window, 'model_var'):
                    current = self.main_window.model_var.get()
                    if current == "Auto Model":
                        current = "Auto Model 1"
                        try:
                            self.set_setting("current_model", current)
                        except Exception:
                            pass
                    if current not in all_models or current == "Loading...":
                        self.main_window.model_var.set(all_models[0])
                    elif current != self.main_window.model_var.get():
                        self.main_window.model_var.set(current)

            return all_models
        except Exception as e:
            self.show_message(f"Model load error: {e}", "error")
            return []
    
    def on_model_change(self, model_name: str):
        """Handle model selection change"""
        if getattr(self, "_model_change_in_progress", False):
            logging.debug(f"Model change ignored during in-progress transition: {model_name}")
            return

        self._model_change_in_progress = True
        try:
            from core.settings_manager import clear_runtime_provider_api_keys

            clear_runtime_provider_api_keys()
            self.set_setting("current_model", model_name)
            logging.info(f"Model change requested: {model_name}")
            
            if model_name == "Auto Model":
                model_name = "Auto Model 1"
                self.set_setting("current_model", model_name)

            if model_name in {"Auto Model 1", "Auto Model 2"}:
                slot = 2 if model_name == "Auto Model 2" else 1
                self.refresh_auto_model_runtime(slot=slot, announce=True, apply_ui=True, clear_runtime_keys=False)
                return
            else:
                # Update AI engine with selected model
                logging.info(f"Setting AI engine model to: {model_name}")
                if hasattr(self.main_window, 'ai_engine'):
                    self.main_window.ai_engine.set_model(model_name)

                self._persist_effective_ai_model_if_changed(model_name)

                # After "Clear All Data", discovered models may exist without
                # per-model token presets. Seed known-safe defaults once.
                from core.settings_manager import get_settings
                settings = get_settings()

                model_key = str(model_name or '').strip()
                if model_key and (
                    model_key not in settings.model_context_lengths
                    or model_key not in settings.model_max_tokens
                ):
                    ctx_default, out_default = self._get_recommended_model_limits(model_key)
                    self._persist_model_limits_if_changed(
                        settings,
                        {model_key: int(ctx_default)},
                        {model_key: int(out_default)},
                    )

                # Use main_window's apply methods that read from model_context_lengths/model_max_tokens
                self.main_window._apply_context_selector_for_model(model_name)
                self.main_window._apply_max_tokens_selector_for_model(model_name)
                self.show_message(f"Model changed to: {model_name}")
        except Exception as e:
            logging.error(f"Model change error: {e}")
            self.show_message(f"Model change error: {e}", "error")
        finally:
            self._model_change_in_progress = False

    def refresh_auto_model_runtime(
        self,
        slot: int = 1,
        announce: bool = False,
        apply_ui: bool = False,
        clear_runtime_keys: bool = True,
    ) -> str:
        """Refresh Auto Model slot from remote config so site-side changes apply immediately."""
        from core.settings_manager import (
            clear_runtime_provider_api_keys,
            get_effective_model_limits,
            get_provider_api_key,
            get_settings,
            set_runtime_provider_api_key,
            set_setting,
        )

        if clear_runtime_keys:
            clear_runtime_provider_api_keys()

        settings = get_settings()

        def _normalize_temperature(value, fallback: float = 0.1) -> float:
            try:
                temp = float(value)
            except Exception:
                temp = float(fallback)
            return max(0.0, min(1.0, temp))

        auto_label = "Auto Model 2" if int(slot or 1) == 2 else "Auto Model 1"
        enabled_field = "remote_auto_model2_enabled" if auto_label == "Auto Model 2" else "remote_auto_model_enabled"
        temp_field = "remote_auto_model2_temperature" if auto_label == "Auto Model 2" else "remote_auto_model_temperature"

        def _apply_resolved_model(default_model: str, resolved_ctx: int, resolved_max: int, resolved_temp: float):
            if hasattr(self.main_window, 'ai_engine'):
                self.main_window.ai_engine.set_model(default_model)
                logging.info(f"AI engine model set to: {default_model}")

            set_setting(temp_field, round(_normalize_temperature(resolved_temp), 2))
            # Sync global ai_temperature so chat pipeline picks the correct value
            # even after the model name is resolved to the actual provider model.
            set_setting("ai_temperature", round(_normalize_temperature(resolved_temp), 2))

            context_updates = {default_model: resolved_ctx, auto_label: resolved_ctx}
            max_updates = {default_model: resolved_max, auto_label: resolved_max}
            if auto_label == "Auto Model 1":
                context_updates["Auto Model"] = resolved_ctx
                max_updates["Auto Model"] = resolved_max
            self._persist_model_limits_if_changed(
                settings,
                context_updates,
                max_updates,
            )

            if apply_ui and hasattr(self.main_window, '_apply_context_selector_for_model'):
                self.main_window._apply_context_selector_for_model(auto_label)
            if apply_ui and hasattr(self.main_window, '_apply_max_tokens_selector_for_model'):
                self.main_window._apply_max_tokens_selector_for_model(auto_label)
            if apply_ui and hasattr(self.main_window, '_refresh_model_profile_control_state'):
                self.main_window._refresh_model_profile_control_state(auto_label)
            if apply_ui and hasattr(self.main_window, '_refresh_temperature_control_state'):
                self.main_window._refresh_temperature_control_state(auto_label)

            self._persist_effective_ai_model_if_changed(default_model)
            return default_model

        if not bool(getattr(settings, enabled_field, True)):
            default_model = str(getattr(settings, 'ai_model', '') or '').strip() or "qwen3.5:2b"
            logging.info(f"{auto_label} remote override disabled; using local model: {default_model}")
            resolved_ctx, resolved_max = get_effective_model_limits(default_model)
            fallback_temp = _normalize_temperature(getattr(settings, 'ai_temperature', 0.1), 0.1)
            _apply_resolved_model(default_model, resolved_ctx, resolved_max, fallback_temp)
            if announce:
                self.show_message(f"{auto_label} selected - using local model: {default_model}")
            return default_model

        try:
            from core.remote_model_client import get_remote_client

            client = get_remote_client()
            remote_config = client.get_config(config_slot=2 if auto_label == "Auto Model 2" else 1)

            if remote_config:
                # Apply remote API keys to runtime overrides so the engine uses them
                api_keys = remote_config.get('api_keys', [])
                if isinstance(api_keys, list):
                    for ak in api_keys:
                        if isinstance(ak, dict):
                            prov = str(ak.get('provider', '')).strip().lower()
                            key = str(ak.get('api_key', '')).strip()
                            key_id = ak.get('api_key_id')
                            if prov and key:
                                set_runtime_provider_api_key(prov, key, key_id)
                                logging.info("Runtime API key set from remote config for provider: %s", prov)

                default_model = remote_config.get('default_model')
                if not default_model:
                    default_model = get_settings().ai_model

                provider_prefixes = {
                    'deepseek:': 'deepseek',
                    'openai:': 'openai',
                    'anthropic:': 'anthropic',
                    'xai:': 'xai',
                    'google:': 'google',
                    'gemini:': 'google',
                    'kimi:': 'kimi',
                }
                model_lower = (default_model or '').lower()
                required_provider = None
                for prefix, provider in provider_prefixes.items():
                    if model_lower.startswith(prefix):
                        required_provider = provider
                        break

                if required_provider:
                    local_api_key = get_provider_api_key(required_provider)
                    proxy_enabled = bool(getattr(settings, "remote_proxy_enabled", True))

                    if not proxy_enabled and not local_api_key:
                        guest_mode = bool(remote_config.get('guest_mode'))
                        logging.warning(
                            f"Remote model {default_model} requires {required_provider} API key but neither local nor remote key is available"
                            f" (guest_mode={guest_mode}). Falling back to local model."
                        )
                        default_model = get_settings().ai_model
                        if announce:
                            if guest_mode:
                                self.show_message(
                                    f"Auto Model guest config only returned model metadata. {required_provider} key not available, using local model: {default_model}"
                                )
                            else:
                                self.show_message(f"API key missing for {required_provider}, using local model: {default_model}")
                    elif not proxy_enabled:
                        logging.info(
                            f"Auto Model remote key unavailable for {required_provider}; using persisted local key as fallback"
                        )

                try:
                    resolved_ctx = int(remote_config.get('default_context_length', 16000))
                except Exception:
                    resolved_ctx = 16000

                try:
                    resolved_max = int(remote_config.get('default_max_tokens', 4096))
                except Exception:
                    resolved_max = 4096

                # PHP API uses 'default_temperature' key for both slots
                # (get_config vs get_config2 endpoints return the same JSON shape)
                resolved_temp = _normalize_temperature(
                    remote_config.get('default_temperature', getattr(settings, 'ai_temperature', 0.1)),
                    getattr(settings, 'ai_temperature', 0.1),
                )

                logging.info(
                    f"Remote config successful ({auto_label}), default_model: {default_model}, context_length: {resolved_ctx}, max_tokens: {resolved_max}, temperature: {resolved_temp:.2f}"
                )
                _apply_resolved_model(default_model, resolved_ctx, resolved_max, resolved_temp)
                if announce:
                    self.show_message(f"{auto_label} selected - using model profile: {default_model}")
                return default_model

            logging.warning("Remote config failed, using local fallback")
        except Exception as e:
            logging.error(f"Remote config fetch failed: {e}, using local fallback")

        default_model = settings.ai_model
        resolved_ctx, resolved_max = get_effective_model_limits(default_model)
        fallback_temp = _normalize_temperature(getattr(settings, 'ai_temperature', 0.1), 0.1)
        _apply_resolved_model(default_model, resolved_ctx, resolved_max, fallback_temp)
        if announce:
            self.show_message(f"{auto_label} selected - using local default: {default_model}")
        return default_model

    def _persist_model_limits_if_changed(self, settings, context_updates: dict, max_token_updates: dict) -> bool:
        """Persist model limits only when values actually change."""
        from core.settings_manager import set_setting

        if not settings.model_context_lengths:
            settings.model_context_lengths = {}
        if not settings.model_max_tokens:
            settings.model_max_tokens = {}

        changed = False

        for model_name, ctx_value in (context_updates or {}).items():
            name = str(model_name or '').strip()
            if not name:
                continue
            try:
                ctx_int = int(ctx_value)
            except Exception:
                continue
            if settings.model_context_lengths.get(name) != ctx_int:
                settings.model_context_lengths[name] = ctx_int
                changed = True

        for model_name, max_value in (max_token_updates or {}).items():
            name = str(model_name or '').strip()
            if not name:
                continue
            try:
                max_int = int(max_value)
            except Exception:
                continue
            if settings.model_max_tokens.get(name) != max_int:
                settings.model_max_tokens[name] = max_int
                changed = True

        if changed:
            set_setting('model_context_lengths', settings.model_context_lengths)
            set_setting('model_max_tokens', settings.model_max_tokens)

        return changed

    def _persist_effective_ai_model_if_changed(self, model_name: str) -> bool:
        """Keep ai_model in sync with the effective runtime model used by Auto/explicit selection."""
        from core.settings_manager import get_settings, set_setting

        name = str(model_name or '').strip()
        if not name:
            return False

        settings = get_settings()
        current = str(getattr(settings, 'ai_model', '') or '').strip()
        if current == name:
            return False

        set_setting('ai_model', name)
        logging.info(f"Effective ai_model synced to: {name}")
        return True

    def _get_recommended_model_limits(self, model_name: str) -> tuple[int, int]:
        """Return practical defaults for discovered models when presets are missing."""
        from core.settings_manager import get_recommended_model_limits
        return get_recommended_model_limits(model_name)
    
    def show_add_models_menu(self):
        """Show popup menu to add models from providers (exact old implementation)"""
        m = None
        try:
            import tkinter as tk
            
            if hasattr(self, "_models_menu"):
                try:
                    self._models_menu.unpost()
                except Exception:
                    pass
            
            m = tk.Menu(self.main_window, tearoff=0)
            
            # Anthropic
            anthropic_menu = tk.Menu(m, tearoff=0)
            anthropic_menu.add_command(label="API Key...", command=lambda: self._open_provider_api_dialog("Anthropic"))
            anthropic_menu.add_command(label="Discover Models", command=self._discover_anthropic_models)
            m.add_cascade(label="Anthropic", menu=anthropic_menu)
            
            # DeepSeek
            deepseek_menu = tk.Menu(m, tearoff=0)
            deepseek_menu.add_command(label="API Key...", command=lambda: self._open_provider_api_dialog("DeepSeek"))
            deepseek_menu.add_command(label="Discover Models", command=self._discover_deepseek_models)
            m.add_cascade(label="DeepSeek", menu=deepseek_menu)
            
            # OpenAI
            openai_menu = tk.Menu(m, tearoff=0)
            openai_menu.add_command(label="API Key...", command=lambda: self._open_provider_api_dialog("OpenAI"))
            openai_menu.add_command(label="Discover Models", command=self._discover_openai_models)
            m.add_cascade(label="OpenAI", menu=openai_menu)
            
            # Kimi
            kimi_menu = tk.Menu(m, tearoff=0)
            kimi_menu.add_command(label="API Key...", command=lambda: self._open_provider_api_dialog("Kimi"))
            kimi_menu.add_command(label="Discover Models", command=self._discover_kimi_models)
            m.add_cascade(label="Kimi", menu=kimi_menu)
            
            # xAI
            xai_menu = tk.Menu(m, tearoff=0)
            xai_menu.add_command(label="API Key...", command=lambda: self._open_provider_api_dialog("xAI"))
            xai_menu.add_command(label="Discover Models", command=self._discover_xai_models)
            m.add_cascade(label="xAI", menu=xai_menu)
            
            # Google
            google_menu = tk.Menu(m, tearoff=0)
            google_menu.add_command(label="API Key...", command=lambda: self._open_provider_api_dialog("Google"))
            google_menu.add_command(label="Discover Models", command=self._discover_google_models)
            m.add_cascade(label="Google", menu=google_menu)
            
            # OpenRouter
            openrouter_menu = tk.Menu(m, tearoff=0)
            openrouter_menu.add_command(label="API Key...", command=lambda: self._open_provider_api_dialog("OpenRouter"))
            openrouter_menu.add_command(label="Discover Models", command=self._discover_openrouter_models)
            m.add_cascade(label="OpenRouter", menu=openrouter_menu)
            
            # Azure
            azure_menu = tk.Menu(m, tearoff=0)
            azure_menu.add_command(label="API Settings...", command=lambda: self._open_provider_api_dialog("Azure"))
            azure_menu.add_command(label="Discover Deployments", command=self._discover_azure_deployments)
            m.add_cascade(label="Azure", menu=azure_menu)
            
            # Ollama
            ollama_menu = tk.Menu(m, tearoff=0)
            ollama_menu.add_command(label="Pull Model...", command=self._open_ollama_pull_dialog)
            ollama_menu.add_command(label="Discover Models", command=self._discover_ollama_models)
            ollama_menu.add_command(label="Test", command=lambda: self._test_provider_key("Ollama"))
            m.add_cascade(label="Ollama", menu=ollama_menu)
            
            # Separator
            m.add_separator()
            
            # Clear options
            m.add_command(label="Clear APIs", command=self._clear_all_apis)
            m.add_command(label="Clear Discoveries", command=self._clear_all_discoveries)
            
            self._models_menu = m
            bx = self.main_window.add_models_btn.winfo_rootx()
            by = self.main_window.add_models_btn.winfo_rooty() + self.main_window.add_models_btn.winfo_height()
            m.tk_popup(bx, by)
        finally:
            try:
                if m is not None:
                    m.grab_release()
            except Exception:
                pass
    
    # Helper methods for classic menu-based add models
    
    def _clear_all_apis(self):
        """Clear all API keys"""
        try:
            from core.settings_manager import clear_runtime_provider_api_keys, settings_manager, set_provider_api_key
            providers = ["anthropic", "deepseek", "openai", "kimi", "xai", "google", "openrouter", "azure"]
            for provider in providers:
                try:
                    set_provider_api_key(provider, "")
                except Exception:
                    pass
            clear_runtime_provider_api_keys()
            settings_manager.save_settings()
            self.main_window._update_chat("System: All API keys cleared\n", "system")
        except Exception as e:
            self.main_window._update_chat(f"System: Failed to clear APIs: {e}\n", "error")
    
    def _clear_all_discoveries(self):
        """Clear all discovered models"""
        try:
            from core.settings_manager import settings_manager, set_provider_models
            providers = ["anthropic", "deepseek", "openai", "kimi", "xai", "google", "openrouter", "azure", "ollama"]
            for provider in providers:
                try:
                    set_provider_models(provider, [])
                except Exception:
                    pass
            # Clear available models list
            if hasattr(self.main_window, 'available_models'):
                self.main_window.available_models = []
                try:
                    self.main_window.model_menu.configure(values=[])
                except Exception:
                    pass
            settings_manager.save_settings()

            reload_models = getattr(self.main_window, '_load_models', None)
            if callable(reload_models):
                reload_models()
            else:
                self.load_models()

            self.main_window._update_chat("System: All discovered models cleared\n", "system")
        except Exception as e:
            self.main_window._update_chat(f"System: Failed to clear discoveries: {e}\n", "error")
    
    def _append_provider_models(self, provider: str, silent: bool = False):
        """Append models from provider to model menu"""
        prov = (provider or "").strip().lower()
        if not prov:
            return
        cached = []
        try:
            from core.settings_manager import get_provider_models
            cached = get_provider_models(prov)
        except Exception:
            cached = []
        if cached:
            # Kimi için prefix ekleme (raw model ID kullanır)
            if prov == "kimi":
                new_vals = list(cached)
            else:
                new_vals = [f"{prov}:{m}" for m in cached]
        else:
            new_vals = None
        suggestions = {
            "anthropic": ["anthropic:claude-opus-4-7", "anthropic:claude-sonnet-4-6", "anthropic:claude-haiku-4-5", "anthropic:claude-3-5-sonnet", "anthropic:claude-3-opus", "anthropic:claude-3-haiku"],
            "deepseek": ["deepseek:deepseek-chat", "deepseek:deepseek-reasoner", "deepseek:deepseek-v4-flash", "deepseek:deepseek-v4-pro"],
            "openai": ["openai:gpt-5.4", "openai:gpt-5.4-mini", "openai:gpt-5.4-nano", "openai:gpt-4.1", "openai:gpt-4o", "openai:gpt-4.1-mini"],
            "kimi": ["kimi-k2.5", "kimi-k2-turbo-preview", "kimi-k2-thinking", "kimi-k2-0905-preview", "kimi-k2-0711-preview", "moonshot-v1-8k", "moonshot-v1-32k", "moonshot-v1-128k"],
            "google": ["google:gemini-2.5-pro", "google:gemini-2.5-flash", "google:gemini-2.5-flash-lite", "google:gemini-2.0-pro", "google:gemini-1.5-pro"],
            "azure": ["azure:openai-gpt-4o"],
            "xai": ["xai:grok-4.3", "xai:grok-4-1-fast-reasoning", "xai:grok-4-1-fast-non-reasoning", "xai:grok-2", "xai:grok-2-latest", "xai:grok-2-1212"],
            "openrouter": ["openrouter:meta-llama-3.1-70b", "openrouter:qwen2.5-72b"]
        }
        if new_vals is None:
            new_vals = suggestions.get(prov, [f"{prov}:default"])
        current = getattr(self.main_window, "available_models", [])
        merged = list(current)
        for m in new_vals:
            if m not in merged:
                merged.append(m)
        self.main_window.available_models = merged
        try:
            self.main_window.after(0, lambda vals=list(self.main_window.available_models): self.main_window.model_menu.configure(values=vals))
        except Exception:
            pass
        if not silent:
            self.main_window._update_chat(f"System: {provider} models added to model menu.\n", "system")
    
    def _test_provider_key(self, provider: str):
        """Test provider API key"""
        prov = (provider or "").strip().lower()
        if prov == "anthropic":
            try:
                ids = self.main_window.ai_engine.list_anthropic_models()
                self.main_window._update_chat(f"System: Anthropic key OK. Models: {len(ids)}\n", "system")
            except Exception as e:
                self.main_window._update_chat(f"System: Anthropic key test failed: {e}\n", "error")
        elif prov == "deepseek":
            try:
                ids = self.main_window.ai_engine.list_deepseek_models()
                self.main_window._update_chat(f"System: DeepSeek key OK. Models: {len(ids)}\n", "system")
            except Exception as e:
                self.main_window._update_chat(f"System: DeepSeek key test failed: {e}\n", "error")
        elif prov == "openai":
            try:
                ids = self.main_window.ai_engine.list_openai_models()
                self.main_window._update_chat(f"System: OpenAI key OK. Models: {len(ids)}\n", "system")
            except Exception as e:
                self.main_window._update_chat(f"System: OpenAI key test failed: {e}\n", "error")
        elif prov == "kimi":
            try:
                ids = self.main_window.ai_engine.list_kimi_models()
                self.main_window._update_chat(f"System: Kimi key OK. Models: {len(ids)}\n", "system")
            except Exception as e:
                self.main_window._update_chat(f"System: Kimi key test failed: {e}\n", "error")
        elif prov == "xai":
            try:
                ids = self.main_window.ai_engine.list_xai_models()
                self.main_window._update_chat(f"System: xAI key OK. Models: {len(ids)}\n", "system")
            except Exception as e:
                self.main_window._update_chat(f"System: xAI key test failed: {e}\n", "error")
        elif prov == "google":
            try:
                ids = self.main_window.ai_engine.list_google_models()
                self.main_window._update_chat(f"System: Google key OK. Models: {len(ids)}\n", "system")
            except Exception as e:
                self.main_window._update_chat(f"System: Google key test failed: {e}\n", "error")
        elif prov == "openrouter":
            try:
                ids = self.main_window.ai_engine.list_openrouter_models()
                self.main_window._update_chat(f"System: OpenRouter key OK. Models: {len(ids)}\n", "system")
            except Exception as e:
                self.main_window._update_chat(f"System: OpenRouter key test failed: {e}\n", "error")
        elif prov == "azure":
            try:
                ids = self.main_window.ai_engine.list_azure_deployments()
                self.main_window._update_chat(f"System: Azure settings OK. Deployments: {len(ids)}\n", "system")
            except Exception as e:
                self.main_window._update_chat(f"System: Azure test failed: {e}\n", "error")
        elif prov == "ollama":
            try:
                ids = self.main_window.ai_engine.get_models()
                self.main_window._update_chat(f"System: Ollama OK. Models: {len(ids)}\n", "system")
            except Exception as e:
                self.main_window._update_chat(f"System: Ollama test failed: {e}\n", "error")
        else:
            self.main_window._update_chat(f"System: {provider} test not implemented.\n", "system")
    
    def _has_api_key(self, provider: str) -> bool:
        """Check if provider has API key configured"""
        try:
            prov_lower = provider.strip().lower()
            
            # Ollama doesn't need API key
            if prov_lower == "ollama":
                return True
            
            # Check settings
            api_key = self.get_setting(f"{provider}_api_key", "")
            if api_key:
                return True
            
            # Check ProviderController
            if hasattr(self.main_window, 'provider_controller'):
                try:
                    api_key = self.main_window.provider_controller.get_provider_api_key(provider)
                    if api_key:
                        return True
                except Exception:
                    pass
            
            # Check environment variables
            env_map = {
                "openai": "OPENAI_API_KEY",
                "anthropic": "ANTHROPIC_API_KEY",
                "google": "GOOGLE_API_KEY",
                "deepseek": "DEEPSEEK_API_KEY",
                "xai": "XAI_API_KEY",
                "kimi": "MOONSHOT_API_KEY",
                "openrouter": "OPENROUTER_API_KEY",
                "azure": "AZURE_API_KEY",
            }
            env_var = env_map.get(prov_lower)
            if env_var and env_var in os.environ:
                return True
            
            return False
        except Exception:
            return False
    
    def _show_api_key_inline(self, provider: str):
        """Show small API key dialog for a provider"""
        try:
            import customtkinter as ctk

            prov = provider.strip()

            # Create dialog using ThemedToplevel
            top = ThemedToplevel(self.main_window, title=f"{prov}: API Key", width=400, height=280, accent_color="#8b5cf6", resizable=(False, False))
            top.bind("<Escape>", lambda e: top.destroy())

            frame = ctk.CTkFrame(top.content_frame)
            frame.pack(fill="both", expand=True, padx=15, pady=15)

            lbl = ctk.CTkLabel(frame, text=f"Enter API Key for {prov}", font=("Arial", 12, "bold"))
            lbl.pack(fill="x", pady=(0, 10))
            
            entry = ctk.CTkEntry(frame, show="*", width=350)
            entry.pack(fill="x", pady=(0, 10))
            
            # Hint
            hint_map = {
                "openai": "platform.openai.com/api-keys",
                "anthropic": "console.anthropic.com",
                "google": "makersuite.google.com/app/apikey",
                "deepseek": "platform.deepseek.com",
                "xai": "console.x.ai",
                "kimi": "platform.moonshot.cn",
                "openrouter": "openrouter.ai/keys",
                "azure": "Azure Portal",
            }
            hint_text = hint_map.get(provider.lower(), "Get key from provider website")
            hint_lbl = ctk.CTkLabel(frame, text=f"💡 Get key from: {hint_text}", font=("Arial", 9), text_color="gray")
            hint_lbl.pack(fill="x", pady=(0, 10))
            
            def save_only():
                key = entry.get().strip()
                if key:
                    self.set_setting(f"{provider}_api_key", key)
                    self.show_message(f"✅ Saved {provider} API key")
                top.destroy()
            
            def save_and_discover():
                key = entry.get().strip()
                if key:
                    self.set_setting(f"{provider}_api_key", key)
                    self.show_message(f"✅ Saved {provider} API key - Discovering models...")
                    top.destroy()
                    # Auto discover after saving
                    self._discover_and_add_provider(provider)
                else:
                    self.show_message("⚠️ Please enter an API key", "warning")
            
            def on_close():
                try:
                    top.grab_release()
                except Exception:
                    pass
                top.destroy()
            
            # Buttons frame
            btn_frame = ctk.CTkFrame(frame, fg_color="transparent")
            btn_frame.pack(fill="x", pady=(5, 0))
            
            save_btn = ctk.CTkButton(btn_frame, text="Save Only", command=save_only, 
                                    width=100, fg_color="transparent")
            save_btn.pack(side="left", padx=(0, 10))
            
            discover_btn = ctk.CTkButton(btn_frame, text="Save & Discover", command=save_and_discover,
                                        width=140, fg_color="#10a37f", hover_color="#0d8a6a")
            discover_btn.pack(side="left")
            
            entry.bind("<Return>", lambda e: save_and_discover())
            top.protocol("WM_DELETE_WINDOW", on_close)

            # Show modal dialog
            top.show_modal(self.main_window)

            # Force focus to entry after window is ready
            top.after(100, lambda: entry.focus_force())

        except Exception as e:
            self.show_message(f"API key dialog error: {e}", "error")
    
    def add_models_provider(self, provider: str):
        """Add models from a specific provider"""
        try:
            models = self.discover_models_for_provider(provider)
            current = self.get_setting("available_models", [])
            current.extend(models)
            self.set_setting("available_models", current)
            self.show_message(f"Added {len(models)} models from {provider}")
        except Exception as e:
            self.show_message(f"Provider add error: {e}", "error")
    
    def append_provider_models(self, provider: str, silent: bool = False):
        """Append models from provider silently"""
        try:
            models = self.discover_models_for_provider(provider)
            current = self.get_setting("available_models", [])
            new_models = [m for m in models if m not in current]
            current.extend(new_models)
            self.set_setting("available_models", current)
            if not silent:
                self.show_message(f"Added {len(new_models)} new models from {provider}")
        except Exception as e:
            if not silent:
                self.show_message(f"Model append error: {e}", "error")
    
    def get_context_length_labels(self) -> list:
        """Get available context length labels"""
        return ["4K", "8K", "16K", "32K", "64K", "128K", "256K", "512K", "1M", "2M"]
    
    def get_max_tokens_labels(self) -> list:
        """Get available max tokens labels"""
        return ["256", "512", "1K", "2K", "4K", "8K", "16K", "32K", "64K", "128K"]
    
    def context_label_to_tokens(self, label: str) -> int:
        """Convert context length label to tokens"""
        mapping = {
            "1k": 1024, "1K": 1024,
            "2k": 2048, "2K": 2048,
            "4k": 4096, "4K": 4096,
            "8k": 8192, "8K": 8192,
            "16k": 16384, "16K": 16384,
            "32k": 32768, "32K": 32768,
            "64k": 65536, "64K": 65536,
            "128k": 131072, "128K": 131072,
            "256k": 262144, "256K": 262144,
            "512k": 524288, "512K": 524288,
            "1m": 1048576, "1M": 1048576,
            "2m": 2097152, "2M": 2097152
        }
        return mapping.get(label, 4096)
    
    def context_tokens_to_label(self, tokens: int) -> str:
        """Convert token count to context length label"""
        mapping = {
            1024: "1K",
            2048: "2K",
            4096: "4K",
            8192: "8K",
            16384: "16K",
            32768: "32K",
            65536: "64K",
            131072: "128K",
            262144: "256K",
            524288: "512K",
            1048576: "1M",
            2097152: "2M",
        }
        try:
            tokens_int = int(tokens)
        except Exception:
            tokens_int = 4096
        nearest = min(mapping.keys(), key=lambda t: abs(t - tokens_int))
        return mapping.get(nearest, "4K")
    
    def max_tokens_label_to_tokens(self, label: str) -> int:
        """Convert max tokens label to token count"""
        mapping = {
            "256": 256,
            "512": 512,
            "1k": 1024, "1K": 1024,
            "2k": 2048, "2K": 2048,
            "4k": 4096, "4K": 4096,
            "8k": 8192, "8K": 8192,
            "16k": 16384, "16K": 16384,
            "32k": 32768, "32K": 32768,
            "64k": 65536, "64K": 65536,
            "128k": 131072, "128K": 131072,
            "256k": 262144, "256K": 262144
        }
        return mapping.get(label, 1024)
    
    def max_tokens_tokens_to_label(self, tokens: int) -> str:
        """Convert token count to max tokens label"""
        mapping = {
            256: "256",
            512: "512",
            1024: "1K",
            2048: "2K",
            4096: "4K",
            8192: "8K",
            16384: "16K",
            32768: "32K",
            65536: "64K",
            131072: "128K",
            262144: "256K",
        }
        try:
            tokens_int = int(tokens)
        except Exception:
            tokens_int = 1024
        nearest = min(mapping.keys(), key=lambda t: abs(t - tokens_int))
        return mapping.get(nearest, "1K")
    
    def apply_context_selector_for_model(self, model_name: str):
        """Apply context selector settings for specific model"""
        try:
            # Load model-specific context length settings
            model_config = self.get_setting(f"model_{model_name}_config", {})
            if 'context_length' in model_config:
                self.set_setting("current_context_length", model_config['context_length'])
        except Exception as e:
            self.show_message(f"Context selector error: {e}", "error")
    
    def apply_max_tokens_selector_for_model(self, model_name: str):
        """Apply max tokens selector settings for specific model"""
        try:
            # Load model-specific max tokens settings
            model_config = self.get_setting(f"model_{model_name}_config", {})
            if 'max_tokens' in model_config:
                self.set_setting("current_max_tokens", model_config['max_tokens'])
        except Exception as e:
            self.show_message(f"Max tokens selector error: {e}", "error")
    
    def on_context_length_change_combined(self, selected_value: str):
        """Handle context length change"""
        try:
            tokens = self.context_label_to_tokens(selected_value)
            self.set_setting("current_context_length", tokens)
            self.set_setting("current_context_label", selected_value)
            self.update_context_length_display()
        except Exception as e:
            self.show_message(f"Context change error: {e}", "error")
    
    def on_max_tokens_change_combined(self, selected_value: str):
        """Handle max tokens change"""
        try:
            tokens = self.max_tokens_label_to_tokens(selected_value)
            self.set_setting("current_max_tokens", tokens)
            self.set_setting("current_max_tokens_label", selected_value)
            self.update_max_tokens_display()
        except Exception as e:
            self.show_message(f"Max tokens change error: {e}", "error")
    
    def update_context_length_display(self):
        """Update context length display in UI"""
        try:
            if hasattr(self.main_window, 'context_display_label'):
                tokens = self.get_setting("current_context_length", 4096)
                label = self.context_tokens_to_label(tokens)
                self.main_window.context_display_label.configure(text=f"Context: {label}")
        except Exception as e:
            logging.debug(f"Context display update error: {e}")
    
    def update_max_tokens_display(self):
        """Update max tokens display in UI"""
        try:
            if hasattr(self.main_window, 'max_tokens_display_label'):
                tokens = self.get_setting("current_max_tokens", 1024)
                label = self.max_tokens_tokens_to_label(tokens)
                self.main_window.max_tokens_display_label.configure(text=f"Max: {label}")
        except Exception as e:
            logging.debug(f"Max tokens display update error: {e}")
    
    def discover_models_for_provider(self, provider: str) -> list:
        """Discover available models for a provider via ProviderController or ai_engine"""
        try:
            # Try ProviderController first
            if hasattr(self.main_window, 'provider_controller'):
                models = self.main_window.provider_controller.list_provider_models(provider)
                if models:
                    return models

            # Fallback: call ai_engine methods directly
            if not hasattr(self.main_window, 'ai_engine'):
                return []

            ai = self.main_window.ai_engine
            prov = (provider or "").strip().lower()
            method_map = {
                "ollama": "get_models",
                "openai": "list_openai_models",
                "anthropic": "list_anthropic_models",
                "google": "list_google_models",
                "deepseek": "list_deepseek_models",
                "xai": "list_xai_models",
                "kimi": "list_kimi_models",
                "openrouter": "list_openrouter_models",
                "azure": "list_azure_deployments",
            }
            method_name = method_map.get(prov)
            if method_name and hasattr(ai, method_name):
                return getattr(ai, method_name)()

            return []
        except Exception as e:
            self.show_message(f"Discovery error for {provider}: {e}", "error")
            return []

    def _check_api_key_and_discover(self, provider: str):
        """Check if provider has API key configured, if not show API key dialog, then discover models"""
        try:
            prov_lower = provider.strip().lower()
            
            # Ollama doesn't need API key
            if prov_lower == "ollama":
                self._discover_and_add_provider(provider)
                return
            
            # Check if API key exists in settings
            api_key = self.get_setting(f"{provider}_api_key", "")
            
            # Also check provider_api_key from ProviderController
            if not api_key and hasattr(self.main_window, 'provider_controller'):
                try:
                    api_key = self.main_window.provider_controller.get_provider_api_key(provider)
                except Exception:
                    pass
            
            # Also check environment variable style keys
            if not api_key:
                env_map = {
                    "openai": "OPENAI_API_KEY",
                    "anthropic": "ANTHROPIC_API_KEY",
                    "google": "GOOGLE_API_KEY",
                    "deepseek": "DEEPSEEK_API_KEY",
                    "xai": "XAI_API_KEY",
                    "kimi": "MOONSHOT_API_KEY",
                    "openrouter": "OPENROUTER_API_KEY",
                    "azure": "AZURE_API_KEY",
                }
                env_var = env_map.get(prov_lower)
                if env_var and env_var in os.environ:
                    api_key = os.environ[env_var]
            
            if not api_key:
                # Show API key dialog first, then discover
                self._show_api_key_dialog_then_discover(provider)
            else:
                # API key exists, proceed with discovery
                self._discover_and_add_provider(provider)
        except Exception as e:
            self.show_message(f"API key check error: {e}", "error")
    
    def _show_api_key_dialog_then_discover(self, provider: str):
        """Show API key dialog and then discover models after key is saved"""
        try:
            import customtkinter as ctk

            prov = provider.strip()

            top = ThemedToplevel(self.main_window, title=f"{prov}: API Key Required", width=480, height=260, accent_color="#8b5cf6", resizable=(False, False))
            top.bind("<Escape>", lambda e: top.destroy())

            frame = ctk.CTkFrame(top.content_frame)
            frame.pack(fill="both", expand=True, padx=12, pady=12)
            
            # Title
            lbl = ctk.CTkLabel(frame, text=f"🔑 API Key Required for {prov}", font=("Arial", 14, "bold"))
            lbl.pack(fill="x", pady=(0, 10))
            
            # Description
            desc = ctk.CTkLabel(frame, text=f"Please enter your API key to discover {prov} models.", text_color="gray")
            desc.pack(fill="x", pady=(0, 6))
            
            # Entry
            entry = ctk.CTkEntry(frame, show="*", width=400)
            entry.pack(fill="x", pady=(0, 6))
            entry.focus_set()
            
            # Hint
            hint_map = {
                "openai": "Get key from platform.openai.com/api-keys",
                "anthropic": "Get key from console.anthropic.com",
                "google": "Get key from makersuite.google.com/app/apikey",
                "deepseek": "Get key from platform.deepseek.com",
                "xai": "Get key from console.x.ai",
                "kimi": "Get key from platform.moonshot.cn",
                "openrouter": "Get key from openrouter.ai/keys",
                "azure": "Get key from Azure Portal",
            }
            hint_text = hint_map.get(provider.lower(), f"API key for {provider}")
            hint = ctk.CTkLabel(frame, text=hint_text, text_color="#666666", font=("Arial", 10))
            hint.pack(fill="x", pady=(0, 10))
            
            def confirm(event=None):
                key = entry.get().strip()
                if key:
                    self.set_setting(f"{provider}_api_key", key)
                    self.show_message(f"✅ Saved {provider} API key")
                    top.destroy()
                    # Now discover models
                    self._discover_and_add_provider(provider)
                else:
                    self.show_message(f"⚠️ No API key provided for {provider}", "warning")
                    top.destroy()
            
            def skip():
                top.destroy()
                # Try discovery anyway (might have env var)
                self._discover_and_add_provider(provider)
            
            # Buttons frame
            btn_frame = ctk.CTkFrame(frame, fg_color="transparent")
            btn_frame.pack(fill="x", pady=(10, 0))
            
            skip_btn = ctk.CTkButton(btn_frame, text="Skip", width=100, fg_color="transparent", command=skip)
            skip_btn.pack(side="left", padx=(0, 10))
            
            save_btn = ctk.CTkButton(btn_frame, text="Save & Discover", width=140, command=confirm)
            save_btn.pack(side="left")
            
            entry.bind("<Return>", confirm)

            # Show modal dialog
            top.show_modal(self.main_window)

        except Exception as e:
            self.show_message(f"API key dialog error: {e}", "error")
            # Try discovery anyway
            self._discover_and_add_provider(provider)
    
    def _discover_and_add_provider(self, provider: str):
        """Discover models for provider and add them to model menu"""
        import threading

        def _worker():
            try:
                models = self.discover_models_for_provider(provider)
                if not models:
                    self._run_on_ui_thread(self.show_message, f"No models found for {provider}. Check API key.", "warning")
                    return

                # Store discovered models
                from core.settings_manager import set_provider_models
                set_provider_models(provider, models)

                # Refresh model menu on UI thread
                self._run_on_ui_thread(self._refresh_model_menu_after_discovery, provider, models)
            except Exception as e:
                self._run_on_ui_thread(self.show_message, f"{provider} discovery error: {e}", "error")

        self.show_message(f"Discovering {provider} models...")
        threading.Thread(target=_worker, daemon=True).start()

    def _refresh_model_menu_after_discovery(self, provider: str, new_models: list):
        """Refresh model menu after discovering new provider models"""
        try:
            current = getattr(self.main_window, 'available_models', [])
            if current == ["No Models Found"]:
                current = []
            added = 0
            for m in new_models:
                if m and m not in current:
                    current.append(m)
                    added += 1
            self.main_window.available_models = current
            if hasattr(self.main_window, 'model_menu'):
                self.main_window.model_menu.configure(values=current)
            self.show_message(f"Added {added} models from {provider}")
        except Exception as e:
            self.show_message(f"Menu refresh error: {e}", "error")
    
    # ============================================================================
    # PHASE 7 Extended: Dialog & Discovery Methods
    # ============================================================================
    
    def open_ollama_pull_dialog(self):
        """Open Ollama pull model dialog"""
        try:
            import customtkinter as ctk
            top = ThemedToplevel(self.main_window, title="Ollama: Pull Model", width=360, height=150, accent_color="#10a37f", resizable=(False, False))
            top.bind("<Escape>", lambda e: top.destroy())
            try:
                top.grab_set()
            except Exception:
                pass
            try:
                top.focus_force()
            except Exception:
                pass
            frame = ctk.CTkFrame(top.content_frame)
            frame.pack(fill="both", expand=True, padx=12, pady=12)
            lbl = ctk.CTkLabel(frame, text="Model name (e.g. qwen2.5:latest)")
            lbl.pack(fill="x", pady=(0, 6))
            entry = ctk.CTkEntry(frame)
            entry.pack(fill="x", pady=(0, 10))
            def do_pull():
                name = entry.get().strip()
                if not name:
                    top.destroy()
                    return
                try:
                    if hasattr(self.main_window, 'ai_engine'):
                        self.main_window.ai_engine.execute_terminal_command(f'ollama pull "{name}"')
                finally:
                    top.destroy()
            btn = ctk.CTkButton(frame, text="Pull", command=do_pull)
            btn.pack()
            entry.focus_set()
            try:
                top.focus_force()
            except Exception:
                pass

            # Show modal dialog
            top.show_modal(self.main_window)

        except Exception as e:
            self.show_message(f"Ollama dialog error: {e}", "error")
    
    def open_provider_api_dialog(self, provider: str):
        """Open provider API key dialog"""
        try:
            import customtkinter as ctk
            
            top = ThemedToplevel(self.main_window, title=f"{provider}: API Key", width=520, height=240, accent_color="#8b5cf6", resizable=(False, False))
            top.bind("<Escape>", lambda e: top.destroy())
            
            frame = ctk.CTkFrame(top.content_frame)
            frame.pack(fill="both", expand=True, padx=12, pady=12)
            lbl = ctk.CTkLabel(frame, text="Enter value for apiKey")
            lbl.pack(fill="x", pady=(0, 6))
            entry = ctk.CTkEntry(frame)
            entry.pack(fill="x", pady=(0, 6))
            hint = ctk.CTkLabel(frame, text=f"API key for {provider}", text_color="gray")
            hint.pack(fill="x")
            
            def confirm(event=None):
                key = entry.get().strip()
                if key:
                    self.set_setting(f"{provider}_api_key", key)
                    self.show_message(f"Saved {provider} API key")
                top.destroy()
            
            entry.bind("<Return>", confirm)
            btn = ctk.CTkButton(frame, text="Save", command=confirm)
            btn.pack(pady=(8, 0))
            entry.focus_set()
            top.show_modal(self.main_window)
        except Exception as e:
            self.show_message(f"Provider dialog error: {e}", "error")
    
    def test_provider_key(self, provider: str):
        """Test provider API key"""
        try:
            prov = (provider or "").strip().lower()
            if hasattr(self.main_window, 'ai_engine'):
                ai = self.main_window.ai_engine
                try:
                    if prov == "anthropic":
                        ids = ai.list_anthropic_models()
                        self.show_message(f"✅ Anthropic: {len(ids)} models")
                    elif prov == "openai":
                        ids = ai.list_openai_models()
                        self.show_message(f"✅ OpenAI: {len(ids)} models")
                    elif prov == "deepseek":
                        ids = ai.list_deepseek_models()
                        self.show_message(f"✅ DeepSeek: {len(ids)} models")
                    elif prov == "kimi":
                        ids = ai.list_kimi_models()
                        self.show_message(f"✅ Kimi: {len(ids)} models")
                    elif prov == "google":
                        ids = ai.list_google_models()
                        self.show_message(f"✅ Google: {len(ids)} models")
                    elif prov == "xai":
                        ids = ai.list_xai_models()
                        self.show_message(f"✅ xAI: {len(ids)} models")
                    elif prov == "openrouter":
                        ids = ai.list_openrouter_models()
                        self.show_message(f"✅ OpenRouter: {len(ids)} models")
                    elif prov == "ollama":
                        ids = ai.get_models()
                        self.show_message(f"✅ Ollama: {len(ids)} models")
                    elif prov == "azure":
                        ids = ai.list_azure_deployments()
                        self.show_message(f"✅ Azure: {len(ids)} deployments")
                    else:
                        self.show_message(f"Test not implemented for {provider}", "info")
                except Exception as e:
                    self.show_message(f"❌ {provider} test failed: {e}", "error")
        except Exception as e:
            self.show_message(f"Test error: {e}", "error")
    
    def discover_anthropic_models(self):
        """Discover Anthropic models"""
        try:
            if hasattr(self.main_window, 'ai_engine'):
                ids = self.main_window.ai_engine.list_anthropic_models()
                self.show_message(f"Anthropic: {len(ids)} models discovered")
                return ids
            return []
        except Exception as e:
            self.show_message(f"Anthropic discovery failed: {e}", "error")
            return []
    
    def discover_deepseek_models(self):
        """Discover DeepSeek models"""
        try:
            if hasattr(self.main_window, 'ai_engine'):
                ids = self.main_window.ai_engine.list_deepseek_models()
                self.show_message(f"DeepSeek: {len(ids)} models discovered")
                return ids
            return []
        except Exception as e:
            self.show_message(f"DeepSeek discovery failed: {e}", "error")
            return []
    
    def discover_openai_models(self):
        """Discover OpenAI models"""
        try:
            if hasattr(self.main_window, 'ai_engine'):
                ids = self.main_window.ai_engine.list_openai_models()
                self.show_message(f"OpenAI: {len(ids)} models discovered")
                return ids
            return []
        except Exception as e:
            self.show_message(f"OpenAI discovery failed: {e}", "error")
            return []
    
    def discover_kimi_models(self):
        """Discover Kimi models"""
        try:
            if hasattr(self.main_window, 'ai_engine'):
                ids = self.main_window.ai_engine.list_kimi_models()
                self.show_message(f"Kimi: {len(ids)} models discovered")
                return ids
            return []
        except Exception as e:
            self.show_message(f"Kimi discovery failed: {e}", "error")
            return []
    
    def discover_xai_models(self):
        """Discover xAI models"""
        try:
            if hasattr(self.main_window, 'ai_engine'):
                ids = self.main_window.ai_engine.list_xai_models()
                self.show_message(f"xAI: {len(ids)} models discovered")
                return ids
            return []
        except Exception as e:
            self.show_message(f"xAI discovery failed: {e}", "error")
            return []
    
    def discover_google_models(self):
        """Discover Google models"""
        try:
            if hasattr(self.main_window, 'ai_engine'):
                ids = self.main_window.ai_engine.list_google_models()
                self.show_message(f"Google: {len(ids)} models discovered")
                return ids
            return []
        except Exception as e:
            self.show_message(f"Google discovery failed: {e}", "error")
            return []
    
    def discover_openrouter_models(self):
        """Discover OpenRouter models"""
        try:
            if hasattr(self.main_window, 'ai_engine'):
                ids = self.main_window.ai_engine.list_openrouter_models()
                self.show_message(f"OpenRouter: {len(ids)} models discovered")
                return ids
            return []
        except Exception as e:
            self.show_message(f"OpenRouter discovery failed: {e}", "error")
            return []
    
    def discover_ollama_models(self):
        """Discover Ollama models"""
        try:
            if hasattr(self.main_window, 'ai_engine'):
                ids = self.main_window.ai_engine.get_models()
                self.show_message(f"Ollama: {len(ids)} models discovered")
                return ids
            return []
        except Exception as e:
            self.show_message(f"Ollama discovery failed: {e}", "error")
            return []
    
    def discover_azure_deployments(self):
        """Discover Azure deployments"""
        try:
            if hasattr(self.main_window, 'ai_engine'):
                ids = self.main_window.ai_engine.list_azure_deployments()
                self.show_message(f"Azure: {len(ids)} deployments discovered")
                return ids
            return []
        except Exception as e:
            self.show_message(f"Azure discovery failed: {e}", "error")
            return []
    
    # Underscore-prefixed wrappers for classic menu compatibility
    
    def _open_ollama_pull_dialog(self):
        """Open Ollama pull dialog (exact old implementation)"""
        import customtkinter as ctk
        top = ThemedToplevel(self.main_window, title="Ollama: Pull Model", width=360, height=150, accent_color="#10a37f", resizable=(False, False))
        top.bind("<Escape>", lambda e: top.destroy())
        try:
            top.grab_set()
        except Exception:
            pass
        try:
            top.focus_force()
        except Exception:
            pass
        frame = ctk.CTkFrame(top.content_frame)
        frame.pack(fill="both", expand=True, padx=12, pady=12)
        lbl = ctk.CTkLabel(frame, text="Model name (e.g. qwen2.5:latest)")
        lbl.pack(fill="x", pady=(0, 6))
        entry = ctk.CTkEntry(frame)
        entry.pack(fill="x", pady=(0, 10))
        def do_pull():
            name = entry.get().strip()
            if not name:
                top.destroy()
                return
            try:
                self.main_window._update_chat(f"System: ollama pull {name}\n", "system")
                if hasattr(self.main_window.ai_engine, "execute_terminal_command"):
                    self.main_window.ai_engine.execute_terminal_command(f'ollama pull "{name}"')
                    if hasattr(self.main_window, '_schedule_sidebar_refresh_burst'):
                        self.main_window._schedule_sidebar_refresh_burst()
            finally:
                top.destroy()
        btn = ctk.CTkButton(frame, text="Pull", command=do_pull)
        btn.pack()
        entry.focus_set()
        try:
            top.focus_force()
        except Exception:
            pass

        # Show modal dialog
        top.show_modal(self.main_window)

    def _open_provider_api_dialog(self, provider: str):
        """Open provider API dialog (exact old implementation)"""
        import customtkinter as ctk
        import tkinter as tk
        from core.settings_manager import get_provider_api_key, set_provider_api_key, get_provider_config, set_provider_config
        
        prov = (provider or "").strip()
        if prov.lower() == "azure":
            top = ThemedToplevel(self.main_window, title="Azure: API Settings", width=620, height=340, accent_color="#8b5cf6", resizable=(False, False))
            top.bind("<Escape>", lambda e: top.destroy())
            frame = ctk.CTkFrame(top.content_frame)
            frame.pack(fill="both", expand=True, padx=12, pady=12)

            def sanitize(value: str) -> str:
                v = (value or "").strip()
                if (v.startswith('"') and v.endswith('"')) or (v.startswith("'") and v.endswith("'")):
                    v = v[1:-1].strip()
                if v.lower().startswith("bearer "):
                    v = v[7:].strip()
                return v

            cfg = get_provider_config("azure")
            current_key = get_provider_api_key("azure") or ""
            current_endpoint = str(cfg.get("endpoint") or "")
            current_api_version = str(cfg.get("api_version") or "2024-02-15-preview")

            endpoint_lbl = ctk.CTkLabel(frame, text="Endpoint (e.g. https://YOUR-RESOURCE.openai.azure.com)")
            endpoint_lbl.pack(fill="x", pady=(0, 6))
            endpoint_entry = ctk.CTkEntry(frame)
            endpoint_entry.pack(fill="x", pady=(0, 10))
            if current_endpoint:
                try:
                    endpoint_entry.insert(0, current_endpoint)
                except Exception:
                    pass

            ver_lbl = ctk.CTkLabel(frame, text="API Version (e.g. 2024-02-15-preview)")
            ver_lbl.pack(fill="x", pady=(0, 6))
            ver_entry = ctk.CTkEntry(frame)
            ver_entry.pack(fill="x", pady=(0, 10))
            if current_api_version:
                try:
                    ver_entry.insert(0, current_api_version)
                except Exception:
                    pass

            key_lbl = ctk.CTkLabel(frame, text="API Key")
            key_lbl.pack(fill="x", pady=(0, 6))
            key_entry = ctk.CTkEntry(frame)
            key_entry.pack(fill="x", pady=(0, 6))
            hint = ctk.CTkLabel(frame, text="Azure OpenAI uses deployments. Select models as: azure:<deployment>", text_color="gray")
            hint.pack(fill="x")
            if current_key:
                try:
                    key_entry.insert(0, current_key)
                except Exception:
                    pass

            def confirm(event=None):
                endpoint = sanitize(endpoint_entry.get()).rstrip("/")
                api_version = sanitize(ver_entry.get())
                key = sanitize(key_entry.get())
                if endpoint or api_version:
                    try:
                        set_provider_config("azure", {"endpoint": endpoint, "api_version": api_version})
                        self.main_window._update_chat("System: Azure settings saved.\n", "system")
                    except Exception as e:
                        self.main_window._update_chat(f"System: Failed to save Azure settings: {e}\n", "error")
                if key:
                    try:
                        set_provider_api_key("azure", key)
                        self.main_window._update_chat("System: Azure API key saved.\n", "system")
                        try:
                            self._append_provider_models("azure")
                        except Exception:
                            pass
                    except Exception as e:
                        self.main_window._update_chat(f"System: Failed to save Azure API key: {e}\n", "error")
                top.destroy()

            def cancel(event=None):
                top.destroy()

            endpoint_entry.bind("<Return>", confirm)
            endpoint_entry.bind("<Escape>", cancel)
            ver_entry.bind("<Return>", confirm)
            ver_entry.bind("<Escape>", cancel)
            key_entry.bind("<Return>", confirm)
            key_entry.bind("<Escape>", cancel)

            btn_row = ctk.CTkFrame(frame, fg_color="transparent")
            btn_row.pack(pady=(10, 0))
            test_btn = ctk.CTkButton(btn_row, text="Test", command=lambda: self._test_provider_key("Azure"), width=90)
            test_btn.pack(side="left", padx=(0, 10))
            save_btn = ctk.CTkButton(btn_row, text="Save", command=confirm, width=90)
            save_btn.pack(side="left")

            endpoint_entry.focus_set()

            # Show modal dialog for Azure
            top.show_modal(self.main_window)
            return

        if prov.lower() == "anthropic":
            top = ThemedToplevel(self.main_window, title="Anthropic: API + Advanced", width=680, height=460, accent_color="#8b5cf6", resizable=(False, False))
            top.bind("<Escape>", lambda e: top.destroy())
            frame = ctk.CTkScrollableFrame(top.content_frame)
            frame.pack(fill="both", expand=True, padx=12, pady=12)

            def sanitize(value: str) -> str:
                v = (value or "").strip()
                if (v.startswith('"') and v.endswith('"')) or (v.startswith("'") and v.endswith("'")):
                    v = v[1:-1].strip()
                if v.lower().startswith("bearer "):
                    v = v[7:].strip()
                return v

            cfg = get_provider_config("anthropic")
            current_key = get_provider_api_key("anthropic") or ""

            key_lbl = ctk.CTkLabel(frame, text="API Key")
            key_lbl.pack(fill="x", pady=(0, 6))
            key_entry = ctk.CTkEntry(frame)
            key_entry.pack(fill="x", pady=(0, 8))
            if current_key:
                try:
                    key_entry.insert(0, current_key)
                except Exception:
                    pass

            mode_lbl = ctk.CTkLabel(frame, text="Cache Mode (off | system | auto | aggressive)")
            mode_lbl.pack(fill="x", pady=(0, 6))
            mode_entry = ctk.CTkEntry(frame)
            mode_entry.pack(fill="x", pady=(0, 8))
            try:
                mode_entry.insert(0, str(cfg.get("cache_mode") or "auto"))
            except Exception:
                pass

            ttl_lbl = ctk.CTkLabel(frame, text="Cache TTL (optional, examples: 5m, 1h)")
            ttl_lbl.pack(fill="x", pady=(0, 6))
            ttl_entry = ctk.CTkEntry(frame)
            ttl_entry.pack(fill="x", pady=(0, 8))
            try:
                ttl_entry.insert(0, str(cfg.get("cache_ttl") or ""))
            except Exception:
                pass

            min_chars_lbl = ctk.CTkLabel(frame, text="Cache Min Chars")
            min_chars_lbl.pack(fill="x", pady=(0, 6))
            min_chars_entry = ctk.CTkEntry(frame)
            min_chars_entry.pack(fill="x", pady=(0, 8))
            try:
                min_chars_entry.insert(0, str(cfg.get("cache_min_chars") or 256))
            except Exception:
                pass

            max_user_lbl = ctk.CTkLabel(frame, text="Cached User Blocks")
            max_user_lbl.pack(fill="x", pady=(0, 6))
            max_user_entry = ctk.CTkEntry(frame)
            max_user_entry.pack(fill="x", pady=(0, 8))
            try:
                max_user_entry.insert(0, str(cfg.get("cache_max_user_messages") or 2))
            except Exception:
                pass

            beta_lbl = ctk.CTkLabel(frame, text="Prompt Caching Beta Header")
            beta_lbl.pack(fill="x", pady=(0, 6))
            beta_entry = ctk.CTkEntry(frame)
            beta_entry.pack(fill="x", pady=(0, 8))
            try:
                beta_entry.insert(0, str(cfg.get("beta_header") or "prompt-caching-2024-07-31"))
            except Exception:
                pass

            beta_enabled_var = tk.BooleanVar(value=bool(cfg.get("enable_prompt_caching_beta_header", True)))
            beta_enabled_cb = ctk.CTkCheckBox(frame, text="Enable prompt-caching beta header", variable=beta_enabled_var)
            beta_enabled_cb.pack(anchor="w", pady=(0, 8))

            cache_system_var = tk.BooleanVar(value=bool(cfg.get("cache_system", True)))
            cache_system_cb = ctk.CTkCheckBox(frame, text="Cache system prompt", variable=cache_system_var)
            cache_system_cb.pack(anchor="w", pady=(0, 8))

            hint = ctk.CTkLabel(frame, text="Tip: API-level provider config is stored under provider_configs.anthropic", text_color="gray")
            hint.pack(fill="x")

            def confirm(event=None):
                key = sanitize(key_entry.get())
                if key:
                    try:
                        set_provider_api_key("anthropic", key)
                        self.main_window._update_chat("System: Anthropic API key saved.\n", "system")
                    except Exception as e:
                        self.main_window._update_chat(f"System: Failed to save Anthropic API key: {e}\n", "error")

                mode = sanitize(mode_entry.get()).lower() or "auto"
                if mode not in ("off", "system", "auto", "aggressive"):
                    mode = "auto"
                ttl = sanitize(ttl_entry.get()).lower()
                min_chars_text = sanitize(min_chars_entry.get())
                max_user_text = sanitize(max_user_entry.get())
                beta_header = sanitize(beta_entry.get()) or "prompt-caching-2024-07-31"

                try:
                    min_chars = int(min_chars_text) if min_chars_text else 256
                except Exception:
                    min_chars = 256
                try:
                    max_user_messages = int(max_user_text) if max_user_text else 2
                except Exception:
                    max_user_messages = 2

                cfg_out = {
                    "cache_mode": mode,
                    "cache_system": bool(cache_system_var.get()),
                    "cache_ttl": ttl,
                    "cache_min_chars": max(32, int(min_chars)),
                    "cache_max_user_messages": max(0, int(max_user_messages)),
                    "enable_prompt_caching_beta_header": bool(beta_enabled_var.get()),
                    "beta_header": beta_header,
                }
                try:
                    set_provider_config("anthropic", cfg_out)
                    self.main_window._update_chat("System: Anthropic advanced settings saved.\n", "system")
                except Exception as e:
                    self.main_window._update_chat(f"System: Failed to save Anthropic settings: {e}\n", "error")
                top.destroy()

            btn_row = ctk.CTkFrame(frame, fg_color="transparent")
            btn_row.pack(pady=(10, 0))
            test_btn = ctk.CTkButton(btn_row, text="Test", command=lambda: self._test_provider_key("Anthropic"), width=90)
            test_btn.pack(side="left", padx=(0, 10))
            save_btn = ctk.CTkButton(btn_row, text="Save", command=confirm, width=90)
            save_btn.pack(side="left")

            key_entry.bind("<Return>", confirm)
            key_entry.focus_set()

            top.show_modal(self.main_window)
            return

        if prov.lower() == "kimi":
            top = ThemedToplevel(self.main_window, title="Kimi: API + Advanced", width=680, height=420, accent_color="#8b5cf6", resizable=(False, False))
            top.bind("<Escape>", lambda e: top.destroy())
            frame = ctk.CTkScrollableFrame(top.content_frame)
            frame.pack(fill="both", expand=True, padx=12, pady=12)

            def sanitize(value: str) -> str:
                v = (value or "").strip()
                if (v.startswith('"') and v.endswith('"')) or (v.startswith("'") and v.endswith("'")):
                    v = v[1:-1].strip()
                if v.lower().startswith("bearer "):
                    v = v[7:].strip()
                return v

            cfg = get_provider_config("kimi")
            current_key = get_provider_api_key("kimi") or ""

            key_lbl = ctk.CTkLabel(frame, text="API Key")
            key_lbl.pack(fill="x", pady=(0, 6))
            key_entry = ctk.CTkEntry(frame)
            key_entry.pack(fill="x", pady=(0, 8))
            if current_key:
                try:
                    key_entry.insert(0, current_key)
                except Exception:
                    pass

            base_url_lbl = ctk.CTkLabel(frame, text="Base URL")
            base_url_lbl.pack(fill="x", pady=(0, 6))
            base_url_entry = ctk.CTkEntry(frame)
            base_url_entry.pack(fill="x", pady=(0, 8))
            try:
                base_url_entry.insert(0, str(cfg.get("base_url") or "https://api.moonshot.ai"))
            except Exception:
                pass

            default_model_lbl = ctk.CTkLabel(frame, text="Default Model")
            default_model_lbl.pack(fill="x", pady=(0, 6))
            default_model_entry = ctk.CTkEntry(frame)
            default_model_entry.pack(fill="x", pady=(0, 8))
            try:
                default_model_entry.insert(0, str(cfg.get("default_model") or "kimi-k2.5"))
            except Exception:
                pass

            flavor_lbl = ctk.CTkLabel(frame, text="API Flavor (openai_chat | openai_responses | compat_responses)")
            flavor_lbl.pack(fill="x", pady=(0, 6))
            flavor_entry = ctk.CTkEntry(frame)
            flavor_entry.pack(fill="x", pady=(0, 8))
            try:
                flavor_entry.insert(0, str(cfg.get("api_flavor") or "openai_chat"))
            except Exception:
                pass

            temp_lbl = ctk.CTkLabel(frame, text="Default Temperature")
            temp_lbl.pack(fill="x", pady=(0, 6))
            temp_entry = ctk.CTkEntry(frame)
            temp_entry.pack(fill="x", pady=(0, 8))
            try:
                temp_entry.insert(0, str(cfg.get("default_temperature") or "1.0"))
            except Exception:
                pass

            normalize_var = tk.BooleanVar(value=bool(cfg.get("normalize_model_aliases", False)))
            normalize_cb = ctk.CTkCheckBox(frame, text="Normalize model aliases", variable=normalize_var)
            normalize_cb.pack(anchor="w", pady=(0, 8))

            hint = ctk.CTkLabel(frame, text="Tip: Keep Base URL as https://api.moonshot.ai unless you have a proxy endpoint.", text_color="gray")
            hint.pack(fill="x")

            def confirm(event=None):
                key = sanitize(key_entry.get())
                if key:
                    try:
                        set_provider_api_key("kimi", key)
                        self.main_window._update_chat("System: Kimi API key saved.\n", "system")
                    except Exception as e:
                        self.main_window._update_chat(f"System: Failed to save Kimi API key: {e}\n", "error")

                base_url = sanitize(base_url_entry.get()).rstrip("/") or "https://api.moonshot.ai"
                default_model = sanitize(default_model_entry.get()) or "kimi-k2.5"
                api_flavor = sanitize(flavor_entry.get()).lower() or "openai_chat"
                if api_flavor not in ("openai_chat", "openai_responses", "compat_responses"):
                    api_flavor = "openai_chat"

                temp_text = sanitize(temp_entry.get())
                try:
                    default_temperature = float(temp_text) if temp_text else 1.0
                except Exception:
                    default_temperature = 1.0

                cfg_out = {
                    "base_url": base_url,
                    "default_model": default_model,
                    "api_flavor": api_flavor,
                    "default_temperature": default_temperature,
                    "normalize_model_aliases": bool(normalize_var.get()),
                }
                try:
                    set_provider_config("kimi", cfg_out)
                    self.main_window._update_chat("System: Kimi advanced settings saved.\n", "system")
                except Exception as e:
                    self.main_window._update_chat(f"System: Failed to save Kimi settings: {e}\n", "error")
                top.destroy()

            btn_row = ctk.CTkFrame(frame, fg_color="transparent")
            btn_row.pack(pady=(10, 0))
            test_btn = ctk.CTkButton(btn_row, text="Test", command=lambda: self._test_provider_key("Kimi"), width=90)
            test_btn.pack(side="left", padx=(0, 10))
            save_btn = ctk.CTkButton(btn_row, text="Save", command=confirm, width=90)
            save_btn.pack(side="left")

            key_entry.bind("<Return>", confirm)
            key_entry.focus_set()

            top.show_modal(self.main_window)
            return

        top = ThemedToplevel(self.main_window, title=f"{provider}: API Key", width=520, height=220, accent_color="#8b5cf6", resizable=(False, False))
        top.bind("<Escape>", lambda e: top.destroy())
        frame = ctk.CTkFrame(top.content_frame)
        frame.pack(fill="both", expand=True, padx=12, pady=12)
        lbl = ctk.CTkLabel(frame, text="Enter value for apiKey")
        lbl.pack(fill="x", pady=(0, 6))
        entry = ctk.CTkEntry(frame)
        entry.pack(fill="x", pady=(0, 6))
        hint = ctk.CTkLabel(frame, text=f"API key for {provider} (Press 'Enter' to confirm or 'Escape' to cancel)", text_color="gray")
        hint.pack(fill="x")

        current = get_provider_api_key(provider)
        if current:
            try:
                entry.insert(0, current)
            except Exception:
                pass

        def sanitize(value: str) -> str:
            v = (value or "").strip()
            if (v.startswith('"') and v.endswith('"')) or (v.startswith("'") and v.endswith("'")):
                v = v[1:-1].strip()
            if v.lower().startswith("bearer "):
                v = v[7:].strip()
            return v

        def confirm(event=None):
            key = sanitize(entry.get())
            if key:
                try:
                    set_provider_api_key(provider, key)
                    self.main_window._update_chat(f"System: {provider} API key saved.\n", "system")
                    try:
                        self._append_provider_models(provider)
                    except Exception:
                        pass
                except Exception as e:
                    self.main_window._update_chat(f"System: Failed to save {provider} API key: {e}\n", "error")
            top.destroy()

        def cancel(event=None):
            top.destroy()

        entry.bind("<Return>", confirm)
        entry.bind("<Escape>", cancel)
        btn_row = ctk.CTkFrame(frame, fg_color="transparent")
        btn_row.pack(pady=(8, 0))
        test_btn = ctk.CTkButton(btn_row, text="Test", command=lambda: self._test_provider_key(provider), width=80)
        test_btn.pack(side="left", padx=(0, 8))
        btn = ctk.CTkButton(btn_row, text="Save", command=confirm, width=80)
        btn.pack(side="left")
        entry.focus_set()
        try:
            top.focus_force()
        except Exception:
            pass

        # Show modal dialog
        top.show_modal(self.main_window)

    def _discover_anthropic_models(self):
        """Discover Anthropic models (exact old implementation)"""
        try:
            from core.settings_manager import set_provider_models
            ids = self.main_window.ai_engine.list_anthropic_models()
            if not ids:
                self.main_window._update_chat("System: Anthropic models list is empty.\n", "error")
                return
            set_provider_models("anthropic", ids)
            self._append_provider_models("anthropic")
            self.main_window._update_chat(f"System: Anthropic models discovered: {len(ids)}\n", "system")
        except Exception as e:
            self.main_window._update_chat(f"System: Anthropic discover failed: {e}\n", "error")
    
    def _discover_deepseek_models(self):
        """Discover DeepSeek models (exact old implementation)"""
        try:
            from core.settings_manager import set_provider_models
            ids = self.main_window.ai_engine.list_deepseek_models()
            if not ids:
                self.main_window._update_chat("System: DeepSeek models list is empty.\n", "error")
                return
            set_provider_models("deepseek", ids)
            self._append_provider_models("deepseek")
            self.main_window._update_chat(f"System: DeepSeek models discovered: {len(ids)}\n", "system")
        except Exception as e:
            self.main_window._update_chat(f"System: DeepSeek discover failed: {e}\n", "error")
    
    def _discover_openai_models(self):
        """Discover OpenAI models (exact old implementation)"""
        try:
            from core.settings_manager import set_provider_models
            ids = self.main_window.ai_engine.list_openai_models()
            if not ids:
                self.main_window._update_chat("System: OpenAI models list is empty.\n", "error")
                return
            set_provider_models("openai", ids)
            self._append_provider_models("openai")
            self.main_window._update_chat(f"System: OpenAI models discovered: {len(ids)}\n", "system")
        except Exception as e:
            self.main_window._update_chat(f"System: OpenAI discover failed: {e}\n", "error")
    
    def _discover_kimi_models(self):
        """Discover Kimi models (exact old implementation)"""
        try:
            from core.settings_manager import set_provider_models
            ids = self.main_window.ai_engine.list_kimi_models()
            if not ids:
                self.main_window._update_chat("System: Kimi models list is empty.\n", "error")
                return
            set_provider_models("kimi", ids)
            self._append_provider_models("kimi")
            self.main_window._update_chat(f"System: Kimi models discovered: {len(ids)}\n", "system")
        except Exception as e:
            self.main_window._update_chat(f"System: Kimi discover failed: {e}\n", "error")
    
    def _discover_xai_models(self):
        """Discover xAI models (exact old implementation)"""
        try:
            from core.settings_manager import set_provider_models
            ids = self.main_window.ai_engine.list_xai_models()
            if not ids:
                self.main_window._update_chat("System: xAI models list is empty.\n", "error")
                return
            set_provider_models("xai", ids)
            self._append_provider_models("xai")
            self.main_window._update_chat(f"System: xAI models discovered: {len(ids)}\n", "system")
        except Exception as e:
            self.main_window._update_chat(f"System: xAI discover failed: {e}\n", "error")
    
    def _discover_google_models(self):
        """Discover Google models (exact old implementation)"""
        try:
            from core.settings_manager import set_provider_models
            ids = self.main_window.ai_engine.list_google_models()
            if not ids:
                self.main_window._update_chat("System: Google models list is empty.\n", "error")
                return
            set_provider_models("google", ids)
            self._append_provider_models("google")
            self.main_window._update_chat(f"System: Google models discovered: {len(ids)}\n", "system")
        except Exception as e:
            self.main_window._update_chat(f"System: Google discover failed: {e}\n", "error")
    
    def _discover_openrouter_models(self):
        """Discover OpenRouter models (exact old implementation)"""
        try:
            from core.settings_manager import set_provider_models
            ids = self.main_window.ai_engine.list_openrouter_models()
            if not ids:
                self.main_window._update_chat("System: OpenRouter models list is empty.\n", "error")
                return
            set_provider_models("openrouter", ids)
            self._append_provider_models("openrouter")
            self.main_window._update_chat(f"System: OpenRouter models discovered: {len(ids)}\n", "system")
        except Exception as e:
            self.main_window._update_chat(f"System: OpenRouter discover failed: {e}\n", "error")
    
    def _discover_ollama_models(self):
        """Discover Ollama models (exact old implementation)"""
        try:
            from core.settings_manager import set_provider_models
            ids = self.main_window.ai_engine.get_models()
            if not ids:
                self.main_window._update_chat("System: Ollama models list is empty.\n", "error")
                return
            set_provider_models("ollama", ids)
            current = getattr(self.main_window, "available_models", [])
            merged = list(current)
            for mid in ids:
                if mid not in merged:
                    merged.append(mid)
            self.main_window.available_models = merged
            try:
                self.main_window.model_menu.configure(values=self.main_window.available_models)
            except Exception:
                pass
            self.main_window._update_chat(f"System: Ollama models discovered: {len(ids)}\n", "system")
        except Exception as e:
            self.main_window._update_chat(f"System: Ollama discover failed: {e}\n", "error")
    
    def _discover_azure_deployments(self):
        """Discover Azure deployments (exact old implementation)"""
        try:
            from core.settings_manager import set_provider_models
            ids = self.main_window.ai_engine.list_azure_deployments()
            if not ids:
                self.main_window._update_chat("System: Azure deployments list is empty.\n", "error")
                return
            set_provider_models("azure", ids)
            self._append_provider_models("azure")
            self.main_window._update_chat(f"System: Azure deployments discovered: {len(ids)}\n", "system")
        except Exception as e:
            self.main_window._update_chat(f"System: Azure discover failed: {e}\n", "error")
