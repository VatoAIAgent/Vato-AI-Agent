"""
MainWindow Controller Integration Mixin
MainWindow'a kontroller enjeksiyonunu sağla
"""

from typing import Any, Optional
from collections.abc import Callable

from ui.controllers import (
    UIController,
    ChatController,
    FileController,
    TerminalController,
    SettingsController,
    ProviderController,
    SessionController,
)


class ControllerMixin:
    """
    MainWindow'a kontroller enjeksiyonu ekle
    Lazy-load pattern ile
    """
    ai_engine: Any
    file_manager: Any
    _update_chat: Callable[..., Any]
    
    def __init__(self):
        """Initialize controller cache"""
        self._ui_controller: Optional[UIController] = None
        self._chat_controller: Optional[ChatController] = None
        self._file_controller: Optional[FileController] = None
        self._terminal_controller: Optional[TerminalController] = None
        self._settings_controller: Optional[SettingsController] = None
        self._provider_controller: Optional[ProviderController] = None
        self._session_controller: Optional[SessionController] = None
    
    # ============================================================================
    # CONTROLLER PROPERTIES - Lazy Load
    # ============================================================================
    
    @property
    def ui_controller(self):
        """Get or create UI controller"""
        if self._ui_controller is None:
            self._ui_controller = UIController(self)
        return self._ui_controller
    
    @property
    def chat_controller(self):
        """Get or create Chat controller"""
        if self._chat_controller is None:
            # ChatController expects: (ai_engine, file_manager, update_callback, main_window)
            if hasattr(self, 'ai_engine') and hasattr(self, 'file_manager'):
                self._chat_controller = ChatController(
                    self.ai_engine,
                    self.file_manager,
                    self._update_chat,
                    self  # Pass MainWindow instance for UI operations
                )
        return self._chat_controller
    
    @property
    def file_controller(self):
        """Get or create File controller"""
        if self._file_controller is None:
            # FileController expects: (file_manager, update_callback)
            if hasattr(self, 'file_manager'):
                self._file_controller = FileController(
                    self.file_manager,
                    self._update_chat
                )
        return self._file_controller
    
    @property
    def terminal_controller(self):
        """Get or create Terminal controller"""
        if self._terminal_controller is None:
            self._terminal_controller = TerminalController(self)
        return self._terminal_controller
    
    @property
    def settings_controller(self):
        """Get or create Settings controller"""
        if self._settings_controller is None:
            self._settings_controller = SettingsController(self)
        return self._settings_controller
    
    @property
    def provider_controller(self):
        """Get or create Provider controller"""
        if self._provider_controller is None:
            self._provider_controller = ProviderController(self)
        return self._provider_controller
    
    @property
    def session_controller(self):
        """Get or create Session controller"""
        if self._session_controller is None:
            self._session_controller = SessionController(self)
        return self._session_controller
    
    # ============================================================================
    # DELEGATED METHODS - UI Controller
    # ============================================================================
    
    def ui_toggle_word_wrap(self):
        """Delegate to UI controller"""
        return self.ui_controller.toggle_word_wrap()
    
    def ui_toggle_dark_theme(self):
        """Delegate to UI controller"""
        return self.ui_controller.toggle_dark_theme()
    
    def ui_toggle_light_theme(self):
        """Delegate to UI controller"""
        return self.ui_controller.toggle_light_theme()
    
    def ui_toggle_line_numbers(self):
        """Delegate to UI controller"""
        return self.ui_controller.toggle_line_numbers()
    
    def ui_show_command_palette(self):
        """Delegate to UI controller"""
        return self.ui_controller.show_command_palette()
    
    def ui_show_open_view(self):
        """Delegate to UI controller"""
        return self.ui_controller.show_open_view()
    
    def ui_refresh(self):
        """Delegate to UI controller"""
        return self.ui_controller.refresh_ui()
    
    def ui_toggle_explorer(self):
        """Delegate to UI controller"""
        return self.ui_controller.toggle_explorer()
    
    def ui_toggle_search(self):
        """Delegate to UI controller"""
        return self.ui_controller.toggle_search()
    
    def ui_toggle_source_control(self):
        """Delegate to UI controller"""
        return self.ui_controller.toggle_source_control()
    
    def ui_toggle_run(self):
        """Delegate to UI controller"""
        return self.ui_controller.toggle_run()
    
    def ui_toggle_extensions(self):
        """Delegate to UI controller"""
        return self.ui_controller.toggle_extensions()
    
    def ui_toggle_chat(self):
        """Delegate to UI controller"""
        return self.ui_controller.toggle_chat()
    
    def ui_toggle_terminal(self):
        """Delegate to UI controller"""
        return self.ui_controller.toggle_terminal()
    
    def ui_toggle_problems(self):
        """Delegate to UI controller"""
        return self.ui_controller.toggle_problems()
    
    def ui_toggle_output(self):
        """Delegate to UI controller"""
        return self.ui_controller.toggle_output()
    
    def ui_toggle_debug_console(self):
        """Delegate to UI controller"""
        return self.ui_controller.toggle_debug_console()
    
    def ui_show_active_terminal(self):
        """Delegate to UI controller"""
        return self.ui_controller.show_active_terminal()
    
    def ui_show_welcome(self):
        """Delegate to UI controller"""
        return self.ui_controller.show_welcome()
    
    def ui_show_documentation(self):
        """Delegate to UI controller"""
        return self.ui_controller.show_documentation()
    
    def ui_show_shortcuts(self):
        """Delegate to UI controller"""
        return self.ui_controller.show_shortcuts()
    
    def ui_show_about(self):
        """Delegate to UI controller"""
        return self.ui_controller.show_about()
    
    def ui_show_more_recent(self):
        """Delegate to UI controller"""
        return self.ui_controller.show_more_recent()
    
    # ============================================================================
    # DELEGATED METHODS - Terminal Controller (Additional)
    # ============================================================================
    
    def terminal_clear(self):
        """Delegate to Terminal controller"""
        return self.terminal_controller.clear_terminal()
    
    def terminal_execute(self, command):
        """Delegate to Terminal controller"""
        return self.terminal_controller.execute_terminal_command(command)
    
    # ============================================================================
    # DELEGATED METHODS - Terminal Controller
    # ============================================================================
    
    def terminal_run_file(self):
        """Delegate to Terminal controller"""
        return self.terminal_controller.run_file_with_selected_interpreter()
    
    # Phase 6 Terminal Operations Delegatory Methods
    
    def terminal_toggle(self):
        """Delegate to Terminal controller - toggle terminal"""
        return self.terminal_controller.toggle_terminal()
    
    def terminal_new(self):
        """Delegate to Terminal controller - new terminal"""
        return self.terminal_controller.new_terminal()
    
    def terminal_split(self):
        """Delegate to Terminal controller - split terminal"""
        return self.terminal_controller.split_terminal()
    
    def terminal_show_active(self):
        """Delegate to Terminal controller - show active terminal"""
        return self.terminal_controller.show_active_terminal()
    
    def terminal_on_command_executed(self, command: str):
        """Delegate to Terminal controller - command executed"""
        return self.terminal_controller.on_terminal_command_executed(command)
    
    def terminal_on_command_approved(self, command: str):
        """Delegate to Terminal controller - command approved"""
        return self.terminal_controller.on_terminal_command_approved(command)
    
    def terminal_start_on_init(self):
        """Delegate to Terminal controller - start on init"""
        return self.terminal_controller.start_terminal_on_init()
    
    # ============================================================================
    # DELEGATED METHODS - Settings Controller
    # ============================================================================
    
    def settings_save(self):
        """Delegate to Settings controller"""
        return self.settings_controller.save_preferences()
    
    def settings_load(self):
        """Delegate to Settings controller"""
        return self.settings_controller.load_preferences()
    
    def settings_get(self, key, default=None):
        """Delegate to Settings controller"""
        return self.settings_controller.get_setting(key, default)
    
    def settings_set(self, key, value):
        """Delegate to Settings controller"""
        return self.settings_controller.set_setting(key, value)
    
    # ============================================================================
    # DELEGATED METHODS - File Controller
    # ============================================================================
    
    def file_create(self, filename, content):
        """Delegate to File controller"""
        controller = self.file_controller
        if controller is None:
            return False
        return controller.create_file(filename, content)
    
    def file_read(self, filename):
        """Delegate to File controller"""
        controller = self.file_controller
        if controller is None:
            return None
        return controller.read_file(filename)
    
    def file_delete(self, filename):
        """Delegate to File controller"""
        controller = self.file_controller
        if controller is None:
            return False
        return controller.delete_file(filename)
    
    # ============================================================================
    # DELEGATED METHODS - Chat Controller
    # ============================================================================
    
    def chat_send_message(self, prompt, context):
        """Delegate to Chat controller"""
        if self.chat_controller:
            return self.chat_controller.send_message(prompt, context)
    
    def chat_stop(self):
        """Delegate to Chat controller"""
        if self.chat_controller:
            return self.chat_controller.stop_generation()
    
    def chat_clear(self):
        """Delegate to Chat controller - clear chat"""
        if self.chat_controller:
            return self.chat_controller.clear_chat()
    
    def chat_stop_generation(self):
        """Delegate to Chat controller - stop generation"""
        if self.chat_controller:
            return self.chat_controller.stop_chat()
    
    def chat_start_new(self):
        """Delegate to Chat controller - start new chat"""
        if self.chat_controller:
            return self.chat_controller.start_new_chat()
    
    def chat_add_output(self, text, tag="output"):
        """Delegate to Chat controller - add output message"""
        if self.chat_controller:
            return self.chat_controller.add_output_message(text, tag)
    
    def chat_add_problem(self, text, severity="ERROR"):
        """Delegate to Chat controller - add problem message"""
        if self.chat_controller:
            return self.chat_controller.add_problem_message(text, severity)
    
    # ============================================================================
    # DELEGATED METHODS - File UI Operations (via UI Controller)
    # ============================================================================
    
    def ui_new_file(self):
        """Delegate to UI controller"""
        return self.ui_controller.new_file()
    
    def ui_open_file(self):
        """Delegate to UI controller"""
        return self.ui_controller.open_file()
    
    def ui_save_file(self):
        """Delegate to UI controller"""
        return self.ui_controller.save_file()
    
    def ui_save_file_as(self):
        """Delegate to UI controller"""
        return self.ui_controller.save_file_as()
    
    def ui_clear_editor(self):
        """Delegate to UI controller"""
        return self.ui_controller.clear_editor()
    
    def ui_open_folder(self):
        """Delegate to UI controller"""
        return self.ui_controller.open_folder()
    
    # ============================================================================
    # DELEGATED METHODS - Settings UI Operations (via UI Controller)
    # ============================================================================
    
    def ui_open_settings_dialog(self):
        """Delegate to UI controller"""
        return self.ui_controller.open_settings_dialog()
    
    def ui_open_prompt_dialog(self):
        """Delegate to UI controller"""
        return self.ui_controller.open_prompt_dialog()
    
    # ============================================================================
    # DELEGATED METHODS - Edit Operations (via UI Controller) 
    # ============================================================================
    
    def ui_undo(self):
        """Delegate to UI controller - undo"""
        return self.ui_controller.undo()
    
    def ui_redo(self):
        """Delegate to UI controller - redo"""
        return self.ui_controller.redo()
    
    def ui_cut(self):
        """Delegate to UI controller - cut"""
        return self.ui_controller.cut()
    
    def ui_copy(self):
        """Delegate to UI controller - copy"""
        return self.ui_controller.copy()
    
    def ui_paste(self):
        """Delegate to UI controller - paste"""
        return self.ui_controller.paste()
    
    # ============================================================================
    # DELEGATED METHODS - Phase 7: Settings & Model Management (via Settings Controller)
    # ============================================================================
    
    # Sub-area A: Settings/Theme Methods (7 methods)
    
    def settings_open_dialog(self):
        """Delegate to Settings controller - open settings dialog"""
        return self.settings_controller.open_settings_dialog_full()
    
    def settings_on_prompt_config_changed(self):
        """Delegate to Settings controller - prompt config changed"""
        return self.settings_controller.on_prompt_config_changed_full()
    
    def settings_on_settings_changed(self, updates: dict):
        """Delegate to Settings controller - settings changed"""
        return self.settings_controller.on_settings_changed_full(updates)
    
    def settings_toggle_dark_theme(self):
        """Delegate to Settings controller - toggle dark theme"""
        return self.settings_controller.toggle_dark_theme()
    
    def settings_toggle_light_theme(self):
        """Delegate to Settings controller - toggle light theme"""
        return self.settings_controller.toggle_light_theme()
    
    def settings_set_dark_theme_only(self):
        """Delegate to Settings controller - set dark theme only"""
        return self.settings_controller.set_dark_theme_only()
    
    def settings_update_tools_status(self, tool_names: list, enabled: bool):
        """Delegate to Settings controller - update tools status"""
        return self.settings_controller.update_tools_status(tool_names, enabled)
    
    # Sub-area B: Model Management Methods (16 methods)
    
    def settings_load_models(self):
        """Delegate to Settings controller - load models"""
        return self.settings_controller.load_models()
    
    def settings_on_model_change(self, model_name: str):
        """Delegate to Settings controller - model changed"""
        return self.settings_controller.on_model_change(model_name)

    def settings_refresh_auto_model_runtime(self, slot: int = 1, announce: bool = False, apply_ui: bool = False, clear_runtime_keys: bool = True):
        """Delegate to Settings controller - refresh Auto Model runtime config"""
        return self.settings_controller.refresh_auto_model_runtime(slot=slot, announce=announce, apply_ui=apply_ui, clear_runtime_keys=clear_runtime_keys)
    
    def settings_show_add_models_menu(self):
        """Delegate to Settings controller - show add models menu"""
        return self.settings_controller.show_add_models_menu()
    
    def settings_add_models_provider(self, provider: str):
        """Delegate to Settings controller - add provider models"""
        return self.settings_controller.add_models_provider(provider)
    
    def settings_append_provider_models(self, provider: str, silent: bool = False):
        """Delegate to Settings controller - append provider models"""
        return self.settings_controller.append_provider_models(provider, silent)
    
    def settings_get_context_length_labels(self) -> list:
        """Delegate to Settings controller - get context length labels"""
        return self.settings_controller.get_context_length_labels()
    
    def settings_get_max_tokens_labels(self) -> list:
        """Delegate to Settings controller - get max tokens labels"""
        return self.settings_controller.get_max_tokens_labels()
    
    def settings_context_label_to_tokens(self, label: str) -> int:
        """Delegate to Settings controller - context label to tokens"""
        return self.settings_controller.context_label_to_tokens(label)
    
    def settings_context_tokens_to_label(self, tokens: int) -> str:
        """Delegate to Settings controller - context tokens to label"""
        return self.settings_controller.context_tokens_to_label(tokens)
    
    def settings_max_tokens_label_to_tokens(self, label: str) -> int:
        """Delegate to Settings controller - max tokens label to tokens"""
        return self.settings_controller.max_tokens_label_to_tokens(label)
    
    def settings_max_tokens_tokens_to_label(self, tokens: int) -> str:
        """Delegate to Settings controller - max tokens tokens to label"""
        return self.settings_controller.max_tokens_tokens_to_label(tokens)
    
    def settings_apply_context_selector_for_model(self, model_name: str):
        """Delegate to Settings controller - apply context selector"""
        return self.settings_controller.apply_context_selector_for_model(model_name)
    
    def settings_apply_max_tokens_selector_for_model(self, model_name: str):
        """Delegate to Settings controller - apply max tokens selector"""
        return self.settings_controller.apply_max_tokens_selector_for_model(model_name)
    
    def settings_on_context_length_change_combined(self, selected_value: str):
        """Delegate to Settings controller - context length changed"""
        return self.settings_controller.on_context_length_change_combined(selected_value)
    
    def settings_on_max_tokens_change_combined(self, selected_value: str):
        """Delegate to Settings controller - max tokens changed"""
        return self.settings_controller.on_max_tokens_change_combined(selected_value)
    
    def settings_update_context_length_display(self):
        """Delegate to Settings controller - update context length display"""
        return self.settings_controller.update_context_length_display()
    
    def settings_update_max_tokens_display(self):
        """Delegate to Settings controller - update max tokens display"""
        return self.settings_controller.update_max_tokens_display()
    
    # ============================================================================
    # DELEGATED METHODS - Phase 7 Extended: Additional Provider & Discovery Methods
    # ============================================================================
    
    def settings_get_ctx_len_labels(self):
        """Delegate to Settings controller - get context length labels"""
        return self.settings_controller.get_context_length_labels()
    
    def settings_ctx_label_to_tokens(self, label: str) -> int:
        """Delegate to Settings controller - context label to tokens"""
        return self.settings_controller.context_label_to_tokens(label)
    
    def settings_ctx_tokens_to_label(self, tokens: int) -> str:
        """Delegate to Settings controller - context tokens to label"""
        return self.settings_controller.context_tokens_to_label(tokens)
    
    def settings_open_ollama_pull_dialog(self):
        """Delegate to Settings controller - open Ollama pull dialog"""
        try:
            return self.settings_controller.open_ollama_pull_dialog()
        except AttributeError:
            # Fallback: not implemented in controller yet
            return None
    
    def settings_open_provider_api_dialog(self, provider: str):
        """Delegate to Settings controller - open provider API dialog"""
        try:
            return self.settings_controller.open_provider_api_dialog(provider)
        except AttributeError:
            # Fallback: not implemented in controller yet
            return None
    
    def settings_test_provider_key(self, provider: str):
        """Delegate to Settings controller - test provider API key"""
        try:
            return self.settings_controller.test_provider_key(provider)
        except AttributeError:
            # Fallback: not implemented in controller yet
            return None
    
    def settings_discover_anthropic_models(self):
        """Delegate to Settings controller - discover Anthropic models"""
        try:
            return self.settings_controller.discover_anthropic_models()
        except AttributeError:
            return self.settings_controller.discover_models_for_provider("anthropic")
    
    def settings_discover_deepseek_models(self):
        """Delegate to Settings controller - discover DeepSeek models"""
        try:
            return self.settings_controller.discover_deepseek_models()
        except AttributeError:
            return self.settings_controller.discover_models_for_provider("deepseek")
    
    def settings_discover_openai_models(self):
        """Delegate to Settings controller - discover OpenAI models"""
        try:
            return self.settings_controller.discover_openai_models()
        except AttributeError:
            return self.settings_controller.discover_models_for_provider("openai")
    
    def settings_discover_kimi_models(self):
        """Delegate to Settings controller - discover Kimi models"""
        try:
            return self.settings_controller.discover_kimi_models()
        except AttributeError:
            return self.settings_controller.discover_models_for_provider("kimi")
    
    def settings_discover_xai_models(self):
        """Delegate to Settings controller - discover xAI models"""
        try:
            return self.settings_controller.discover_xai_models()
        except AttributeError:
            return self.settings_controller.discover_models_for_provider("xai")
    
    def settings_discover_google_models(self):
        """Delegate to Settings controller - discover Google models"""
        try:
            return self.settings_controller.discover_google_models()
        except AttributeError:
            return self.settings_controller.discover_models_for_provider("google")
    
    def settings_discover_openrouter_models(self):
        """Delegate to Settings controller - discover OpenRouter models"""
        try:
            return self.settings_controller.discover_openrouter_models()
        except AttributeError:
            return self.settings_controller.discover_models_for_provider("openrouter")
    
    def settings_discover_ollama_models(self):
        """Delegate to Settings controller - discover Ollama models"""
        try:
            return self.settings_controller.discover_ollama_models()
        except AttributeError:
            return self.settings_controller.discover_models_for_provider("ollama")
    
    def settings_discover_azure_deployments(self):
        """Delegate to Settings controller - discover Azure deployments"""
        try:
            return self.settings_controller.discover_azure_deployments()
        except AttributeError:
            return self.settings_controller.discover_models_for_provider("azure")
    
    # ============================================================================
    # DELEGATED METHODS - Phase 8: Provider Management (via Provider Controller)
    # ============================================================================
    
    def provider_discover_all(self) -> dict:
        """Delegate to Provider controller - discover all providers"""
        return self.provider_controller.discover_all_providers()
    
    def provider_check_available(self, provider: str) -> bool:
        """Delegate to Provider controller - check provider availability"""
        return self.provider_controller.check_provider_available(provider)
    
    def provider_list_models(self, provider: str) -> list:
        """Delegate to Provider controller - list provider models"""
        return self.provider_controller.list_provider_models(provider)
    
    def provider_set_api_key(self, provider: str, api_key: str) -> bool:
        """Delegate to Provider controller - set API key"""
        return self.provider_controller.set_provider_api_key(provider, api_key)
    
    def provider_get_api_key(self, provider: str) -> str:
        """Delegate to Provider controller - get API key"""
        return self.provider_controller.get_provider_api_key(provider)
    
    def provider_clear_api_key(self, provider: str) -> bool:
        """Delegate to Provider controller - clear API key"""
        return self.provider_controller.clear_provider_api_key(provider)
    
    def provider_get_config(self, provider: str) -> dict:
        """Delegate to Provider controller - get configuration"""
        return self.provider_controller.get_provider_config(provider)
    
    def provider_set_config(self, provider: str, config: dict) -> bool:
        """Delegate to Provider controller - set configuration"""
        return self.provider_controller.set_provider_config(provider, config)
    
    def provider_update_config(self, provider: str, updates: dict) -> bool:
        """Delegate to Provider controller - update configuration"""
        return self.provider_controller.update_provider_config(provider, updates)
    
    def provider_get_status(self, provider: str) -> dict:
        """Delegate to Provider controller - get provider status"""
        return self.provider_controller.get_provider_status(provider)
    
    def provider_get_all_status(self) -> dict:
        """Delegate to Provider controller - get all providers status"""
        return self.provider_controller.get_all_provider_status()
    
    def provider_set_active(self, provider: str) -> bool:
        """Delegate to Provider controller - set active provider"""
        return self.provider_controller.set_active_provider(provider)
    
    def provider_get_active(self) -> str:
        """Delegate to Provider controller - get active provider"""
        return self.provider_controller.get_active_provider()
    
    def provider_get_fallback(self, provider: str) -> list:
        """Delegate to Provider controller - get fallback providers"""
        return self.provider_controller.get_fallback_providers(provider)
    
    def provider_try_with_fallback(self, provider: str, model: str) -> bool:
        """Delegate to Provider controller - try with fallback"""
        return self.provider_controller.try_provider_with_fallback(provider, model)
    
    # ============================================================================
    # DELEGATED METHODS - Phase 8: Session Management (via Session Controller)
    # ============================================================================
    
    def session_create_new(self, title: Optional[str] = None) -> Optional[str]:
        """Delegate to Session controller - create new session"""
        return self.session_controller.create_new_session(title)
    
    def session_load(self, session_id: str) -> Optional[dict]:
        """Delegate to Session controller - load session"""
        return self.session_controller.load_session(session_id)
    
    def session_save(self, session_id: str, session_data: dict) -> bool:
        """Delegate to Session controller - save session"""
        return self.session_controller.save_session(session_id, session_data)
    
    def session_delete(self, session_id: str) -> bool:
        """Delegate to Session controller - delete session"""
        return self.session_controller.delete_session(session_id)
    
    def session_add_message(self, role: str, content: str, tokens: int = 0) -> bool:
        """Delegate to Session controller - add message"""
        return self.session_controller.add_message_to_session(role, content, tokens)
    
    def session_get_messages(self, session_id: Optional[str] = None) -> list:
        """Delegate to Session controller - get messages"""
        return self.session_controller.get_session_messages(session_id)
    
    def session_clear_messages(self, session_id: Optional[str] = None) -> bool:
        """Delegate to Session controller - clear messages"""
        return self.session_controller.clear_session_messages(session_id)
    
    def session_list_all(self) -> list:
        """Delegate to Session controller - list all sessions"""
        return self.session_controller.list_all_sessions()
    
    def session_search(self, query: str) -> list:
        """Delegate to Session controller - search sessions"""
        return self.session_controller.search_sessions(query)
    
    def session_get_recent(self, limit: int = 10) -> list:
        """Delegate to Session controller - get recent sessions"""
        return self.session_controller.get_recent_sessions(limit)
    
    def session_add_tag(self, tag: str, session_id: Optional[str] = None) -> bool:
        """Delegate to Session controller - add tag"""
        return self.session_controller.add_session_tag(tag, session_id)
    
    def session_remove_tag(self, tag: str, session_id: Optional[str] = None) -> bool:
        """Delegate to Session controller - remove tag"""
        return self.session_controller.remove_session_tag(tag, session_id)
    
    def session_get_by_tag(self, tag: str) -> list:
        """Delegate to Session controller - get sessions by tag"""
        return self.session_controller.get_sessions_by_tag(tag)
    
    def session_export(self, session_id: str, export_path: str) -> bool:
        """Delegate to Session controller - export session"""
        return self.session_controller.export_session(session_id, export_path)
    
    def session_import(self, import_path: str) -> Optional[str]:
        """Delegate to Session controller - import session"""
        return self.session_controller.import_session(import_path)
    
    def session_cleanup_old(self, days: int = 30) -> int:
        """Delegate to Session controller - cleanup old sessions"""
        return self.session_controller.cleanup_old_sessions(days)
    
    def session_get_stats(self) -> dict:
        """Delegate to Session controller - get statistics"""
        return self.session_controller.get_session_stats()
    
    def session_get_current_data(self) -> dict:
        """Delegate to Session controller - get current session data"""
        return self.session_controller.get_current_session_data()
    
    def session_get_current_id(self) -> Optional[str]:
        """Delegate to Session controller - get current session ID"""
        return self.session_controller.get_current_session_id()
    
    def session_rename(self, new_title: str, session_id: Optional[str] = None) -> bool:
        """Delegate to Session controller - rename session"""
        return self.session_controller.rename_session(new_title, session_id)
