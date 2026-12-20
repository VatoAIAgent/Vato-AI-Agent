"""
Settings Manager - Çoklu bilgisayar ayarları
VSCode/Cursor benzeri settings sistemi
"""

import json
import logging
import os
import shutil
import sys
import time
from typing import Dict, Any, Optional
from dataclasses import dataclass, asdict, field


MODERN_GLOBAL_CONTEXT_LENGTH = 1000000
MODERN_GLOBAL_MAX_TOKENS = 128000
MODERN_CONTEXT_WINDOW_MAX = 1000000
MODERN_CONTEXT_WINDOW_RESERVE = 64000


def _as_positive_int(value: Any, fallback: int = 0) -> int:
    try:
        parsed = int(value)
        return parsed if parsed > 0 else fallback
    except Exception:
        return fallback


def _emit_console_notice(message: str) -> None:
    try:
        print(message)
    except UnicodeEncodeError:
        print(message.encode("ascii", "replace").decode("ascii"))
    except Exception:
        pass


def _spellcheck_dependency_available() -> bool:
    try:
        from core.spellcheck import is_spellcheck_available

        return bool(is_spellcheck_available())
    except Exception:
        return False


def get_app_dir() -> str:
    """
    Uygulamanın yazılabilir çalışma dizinini döndürür.
    PyInstaller'da EXE'nin bulunduğu klasöre, normal çalışmada proje köküne işaret eder.
    """
    if bool(getattr(sys, "frozen", False)):
        executable_path = getattr(sys, "executable", None)
        if isinstance(executable_path, str) and executable_path:
            return os.path.dirname(os.path.abspath(executable_path))
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def get_resource_path(relative_path: str) -> str:
    """Get absolute path to resource, works for dev and for PyInstaller."""
    base_path = getattr(sys, "_MEIPASS", None)
    if isinstance(base_path, str) and base_path:
        return os.path.join(base_path, relative_path)
    return os.path.join(get_app_dir(), relative_path)


@dataclass
class EditorSettings:
    """Editor ayarları"""
    # 🎨 UI Ayarları
    theme: str = "dark"  # dark
    font_size: int = 12
    font_family: str = "Consolas"
    word_wrap: bool = False
    line_numbers: bool = True
    
    # 🧠 AI Ayarları
    ai_model: str = "qwen3.5:2b"
    current_model: str = ""  # Son seçili model (UI state)
    ai_temperature: float = 0.1
    ai_max_tokens: int = 128000
    ai_context_length: int = 1000000  # Default context length
    ai_prompt_fidelity_mode: str = "balanced"  # balanced, high_fidelity
    prompt_depth: str = "deep"  # compact (small fast prompts) or deep (full expanded prompts)
    auto_apply: bool = True
    realtime_updates: int = 5  # chunk frekansı
    include_problems_in_ai_context: bool = False  # Kullanıcı isterse seçer
    interactive_options_enabled: bool = True  # DeepSeek tarzı interaktif sorular

    # Internationalization
    ui_language: str = "auto"  # "auto" | "en" | "tr" | "de" | "fr"

    anthropic_speed: str = "standard"
    anthropic_cache_system: bool = True
    anthropic_cache_mode: str = "auto"
    anthropic_cache_ttl: str = ""
    anthropic_cache_min_chars: int = 256
    anthropic_cache_max_user_messages: int = 2
    kimi_api_flavor: str = "openai_chat"
    
    # 🚀 Run Ayarları
    python_command: str = "python"
    node_command: str = "node"
    auto_run_on_save: bool = False
    
    # 📁 File Ayarları
    auto_save: bool = True
    auto_save_interval: int = 60  # saniye
    default_encoding: str = "utf-8"
    tab_size: int = 4
    insert_spaces: bool = True
    
    # Güvenlik Ayarları (Yeni)
    # Dosya Güvenliği
    max_file_size_mb: int = 100  # Maksimum dosya okuma boyutu (MB)
    project_context_analyze_large_files: bool = False  # Buyuk dosyalarda kismi icerik analizi yap
    project_context_max_content_analysis_mb: int = 5  # Proje baglaminda okunacak maksimum icerik (MB)
    max_memory_usage_percent: int = 80  # Maksimum bellek kullanımı (%)
    enable_atomic_write: bool = True  # Atomic file yazma aktif
    enable_backup: bool = True  # Otomatik yedekleme aktif
    
    # Network Güvenliği
    max_response_size_mb: int = 50  # Maksimum HTTP yanıt boyutu (MB)
    network_timeout: int = 120  # Network istek timeout (saniye)
    enable_url_validation: bool = True  # URL validasyonu aktif
    
    # Terminal Güvenliği
    enable_path_escape_protection: bool = True  # Path traversal koruması aktif
    enable_dangerous_command_check: bool = True  # Tehlikeli komut kontrolü aktif
    
    # 🤖 AI Autonomy Ayarları (Yeni - 10 İnsiyatif)
    # 1. Auto-Fix
    ai_autonomy_auto_fix: bool = True  # AI kendi kendine düzeltme yapabilir
    ai_autonomy_auto_fix_threshold: float = 0.75  # Düzeltme için minimum güven skoru
    
    # 2. Test Stratejisi
    ai_autonomy_test_strategy: bool = True  # AI test stratejisini seçebilir
    
    # 3. Kod İnceleme Derinliği
    ai_autonomy_review_depth: bool = True  # AI review derinliğine karar verebilir
    
    # 4. Refactoring Zamanlaması
    ai_autonomy_refactor_timing: bool = True  # AI refactor zamanlamasına karar verebilir
    
    # 5. Dokümantasyon Üretimi
    ai_autonomy_doc_generation: bool = True  # AI dokümantasyon seviyesine karar verebilir
    
    # 6. Bağımlılık Yönetimi
    ai_autonomy_import_management: bool = True  # AI importları yönetebilir
    
    # 7. Performans Optimizasyonu
    ai_autonomy_optimization: bool = True  # AI optimizasyon seviyesini seçebilir
    
    # 8. Güvenlik Kontrolü
    ai_autonomy_security_level: bool = True  # AI güvenlik audit seviyesini seçebilir
    
    # 9. Bağlam Yönetimi
    ai_autonomy_context_selection: bool = True  # AI hangi dosyaları okuyacağına karar verebilir
    
    # 10. Güven Eşiği
    ai_autonomy_confidence_threshold: float = 0.70  # AI auto-execute için minimum güven
    ai_autonomy_full_control: bool = True  # AI tam otonomi (kullanıcı sormadan çalış)
    disable_orchestration_blocks: bool = False  # Deneysel: orchestration guard/guidance katmanını sadeleştir ve blokları baypas et
    disable_response_limit_checks: bool = False  # Response limit uyarı/kısıt kontrollerini tamamen kapat
    warn_long_responses: bool = True  # Uzun response uyarısı gösterilsin mi
    # Terminal çıktısı AI'ya geçiştirilmeden önce maksimum karakter (head+tail preservation).
    # 0 = kısıtlama yok (tamamı gönderilir; context manager trim eder).
    ai_terminal_result_max_chars: int = 120000
    
    def __post_init__(self):
        """Validasyon - güvenlik sınırları"""
        # Dosya boyutu sınırı (1-500 MB)
        if not 1 <= self.max_file_size_mb <= 500:
            raise ValueError(f"[SECURITY] max_file_size_mb must be 1-500, got {self.max_file_size_mb}")

        if not 1 <= self.project_context_max_content_analysis_mb <= 100:
            raise ValueError(
                "[SECURITY] project_context_max_content_analysis_mb must be 1-100, "
                f"got {self.project_context_max_content_analysis_mb}"
            )
        
        # Bellek kullanımı sınırı (50-99%)
        if not 50 <= self.max_memory_usage_percent <= 99:
            raise ValueError(f"[SECURITY] max_memory_usage_percent must be 50-99, got {self.max_memory_usage_percent}")
        
        # Network yanıt boyutu (1-100 MB)
        if not 1 <= self.max_response_size_mb <= 100:
            raise ValueError(f"[SECURITY] max_response_size_mb must be 1-100, got {self.max_response_size_mb}")
        
        # Network timeout (1-300 saniye)
        if not 1 <= self.network_timeout <= 300:
            raise ValueError(f"[SECURITY] network_timeout must be 1-300, got {self.network_timeout}")

        # Prompt fidelity mode validation
        if self.ai_prompt_fidelity_mode not in ("balanced", "high_fidelity"):
            raise ValueError(
                f"[SECURITY] ai_prompt_fidelity_mode must be balanced|high_fidelity, got {self.ai_prompt_fidelity_mode}"
            )

        if self.anthropic_cache_mode not in ("off", "system", "auto", "aggressive"):
            raise ValueError(
                f"[SECURITY] anthropic_cache_mode must be off|system|auto|aggressive, got {self.anthropic_cache_mode}"
            )

        if not 32 <= self.anthropic_cache_min_chars <= 50000:
            raise ValueError(
                f"[SECURITY] anthropic_cache_min_chars must be 32-50000, got {self.anthropic_cache_min_chars}"
            )

        if not 0 <= self.anthropic_cache_max_user_messages <= 20:
            raise ValueError(
                "[SECURITY] anthropic_cache_max_user_messages must be 0-20, "
                f"got {self.anthropic_cache_max_user_messages}"
            )

        if self.kimi_api_flavor not in ("openai_chat", "openai_responses", "compat_responses"):
            raise ValueError(
                f"[SECURITY] kimi_api_flavor must be openai_chat|openai_responses|compat_responses, got {self.kimi_api_flavor}"
            )

        if self.ui_language not in ("auto", "en", "tr", "de", "fr"):
            raise ValueError(
                f"[SETTINGS] ui_language must be auto|en|tr|de|fr, got {self.ui_language}"
            )
    
    # 🤖 AI Engine Optimizasyon Ayarları (Yeni)
    # Context Window Manager. 0 = modelin native limitini kullan (auto).
    ai_context_max_tokens: int = 0  # AI context pencere boyutu (0 = auto)
    ai_context_reserve_tokens: int = 0  # Yanıt için ayrılan token (0 = auto)
    
    # Rate Limiting
    ai_rate_limit_calls: int = 100  # Dakikada maksimum AI çağrısı
    ai_rate_limit_window: int = 60  # Rate limit pencere boyutu (saniye)
    ai_max_retries: int = 5  # Maksimum retry denemesi
    ai_retry_backoff_factor: float = 1.5  # Exponential backoff çarpanı
    
    # 📊 Performance Monitor Ayarları (Yeni)
    performance_check_interval: int = 5  # Kontrol aralığı (saniye)
    cpu_threshold: int = 90  # CPU uyarı eşiği (%)
    memory_threshold: int = 90  # Bellek uyarı eşiği (%)
    response_time_threshold: int = 15000  # Yanıt süresi eşiği (ms)
    error_rate_threshold: int = 5  # Hata oranı eşiği (%)
    max_performance_history: int = 5000  # Maksimum kayıt sayısı
    
    # LSP Ayarları
    lsp_enabled: bool = True
    python_lsp: str = "pylsp"
    javascript_lsp: str = "typescript-language-server"
    spellcheck_enabled: bool = False
    spellcheck_mode: str = "comments_strings"  # comments_strings, all_text
    spellcheck_threshold: float = 3.0
    ruff_enabled: bool = True
    pyright_enabled: bool = True
    python_analysis_on_type: bool = False
    python_analysis_on_save: bool = True
    
    # ⚡ Performance Ayarları
    enable_terminal_commands: bool = True
    terminal_command_approval_required: bool = False
    performance_mode: str = "balanced"  # Fast, Balanced, Full-Featured
    
    # 🌐 Network Ayarları
    ollama_host: str = "localhost"
    ollama_port: int = 11434
    
    # 🔔 Notification Ayarları
    show_notifications: bool = True
    sound_enabled: bool = True
    notification_level: str = "info"  # error, warning, info, debug
    
    # 🔑 Provider API Keys (dynamic map)
    provider_api_keys: dict = field(default_factory=dict)
    provider_models: dict = field(default_factory=dict)
    provider_configs: dict = field(default_factory=dict)
    model_context_lengths: dict = field(default_factory=dict)
    model_max_tokens: dict = field(default_factory=dict)
    
    # 🌐 Remote Model Configuration (vato.tr API)
    remote_api_url: str = "https://vato.tr/api/model_config.php"
    remote_app_id: str = "vato_ai_editor"
    remote_api_token: str = ""  # API token for authentication
    remote_auto_model_enabled: bool = True  # Enable/disable remote auto model
    remote_auto_model_temperature: float = 0.1  # Website-managed Auto Model temperature
    remote_auto_model2_enabled: bool = True  # Enable/disable second remote auto model profile
    remote_auto_model2_temperature: float = 0.1  # Website-managed Auto Model 2 temperature
    remote_guest_mode_enabled: bool = True  # Allow guest read-only config fetch
    remote_guest_token: str = "guest_readonly_v1"  # Shared read-only guest token
    remote_proxy_enabled: bool = True  # Proxy provider calls via vato.tr (prevents exposing provider keys to the client)
    remote_proxy_timeout_seconds: int = 900  # Socket timeout for proxy chat/SSE reads (seconds)
    
    # 📐 UI Divider Positions (kalıcı olarak saklanır)
    # {'left_panel': [x, y], 'main_paned': [x, y], 'center_panel': [x, y]}
    divider_positions: dict = field(default_factory=dict)

class SettingsManager:
    """Ayarları yönetir"""
    
    def __init__(self):
        self.settings_file = os.path.join(get_app_dir(), "editor_settings.json")
        self.settings = EditorSettings()
        self._adaptive_last_applied_mode: Optional[str] = None
        self._adaptive_last_telemetry_signature: Optional[tuple] = None
        self._adaptive_last_telemetry_ts: float = 0.0
        self.load_settings()
        self._sync_adaptive_mode()

    def _sync_adaptive_mode(self):
        """Sync persisted performance_mode to adaptive runtime engine."""
        try:
            from core.adaptive_config import get_adaptive_config, PerformanceMode

            cfg = get_adaptive_config()
            mode_map = {
                "fast": PerformanceMode.AGGRESSIVE,
                "aggressive": PerformanceMode.AGGRESSIVE,
                "balanced": PerformanceMode.BALANCED,
                "full-featured": PerformanceMode.SAFE,
                "safe": PerformanceMode.SAFE,
            }
            current_mode = str(getattr(self.settings, "performance_mode", "balanced") or "balanced").strip().lower()
            resolved_mode = mode_map.get(current_mode, PerformanceMode.BALANCED)
            resolved_mode_name = resolved_mode.value

            if self._adaptive_last_applied_mode != resolved_mode_name:
                cfg.set_mode(resolved_mode)
                self._adaptive_last_applied_mode = resolved_mode_name

            try:
                workers = cfg.get_int("batch_max_workers")
                tool_concurrent = cfg.get_int("tool_max_concurrent")
                ctx_max = cfg.get_int("ai_context_max_tokens")
                reserve = cfg.get_int("ai_context_reserve_tokens")
                net_timeout = round(cfg.get("network_timeout"), 2)
                signature = (
                    current_mode,
                    resolved_mode_name,
                    workers,
                    tool_concurrent,
                    ctx_max,
                    reserve,
                    net_timeout,
                )
                now = time.monotonic()
                should_log = (
                    signature != self._adaptive_last_telemetry_signature
                    or (now - self._adaptive_last_telemetry_ts) >= 30.0
                )
                if not should_log:
                    return
                self._adaptive_last_telemetry_signature = signature
                self._adaptive_last_telemetry_ts = now

                logging.info(
                    "[AdaptiveConfig] Mode sync: settings=%s -> runtime=%s | workers=%s tool_concurrent=%s ctx_max=%s reserve=%s net_timeout=%s",
                    current_mode,
                    resolved_mode_name,
                    workers,
                    tool_concurrent,
                    ctx_max,
                    reserve,
                    net_timeout,
                )
            except Exception:
                pass
        except Exception as e:
            logging.debug(f"Adaptive mode sync skipped: {e}")
    
    def _atomic_save_json(self, file_path: str, data: Any) -> bool:
        """Atomik JSON yazma: temp dosyaya yaz, rename et, yedek al."""
        tmp_path = file_path + ".tmp"
        bak_path = file_path + ".bak"
        try:
            with open(tmp_path, 'w', encoding='utf-8') as f:
                json.dump(data, f, indent=4, ensure_ascii=False)
            if os.path.exists(file_path):
                shutil.copy2(file_path, bak_path)
            os.replace(tmp_path, file_path)
            return True
        except Exception as e:
            logging.error(f"[CRITICAL] Atomic save failed for {file_path}: {e}")
            return False

    def _load_json_with_recovery(self, file_path: str) -> Any:
        """JSON yükle; bozuksa .bak'tan recovery dene."""
        try:
            with open(file_path, encoding='utf-8') as f:
                return json.load(f)
        except (json.JSONDecodeError, OSError):
            bak_path = file_path + ".bak"
            if os.path.exists(bak_path):
                try:
                    with open(bak_path, encoding='utf-8') as f:
                        data = json.load(f)
                    logging.info(f"[RECOVERY] Settings restored from backup: {bak_path}")
                    shutil.copy2(bak_path, file_path)
                    return data
                except Exception as e2:
                    logging.error(f"[CRITICAL] Backup restore also failed: {e2}")
            raise

    def load_settings(self) -> EditorSettings:
        """Ayarları dosyadan yükle"""
        try:
            if os.path.exists(self.settings_file):
                data = self._load_json_with_recovery(self.settings_file)
                
                # [SECURITY] Type-validated settings loading
                # Only accept values that match the expected type from defaults
                defaults = EditorSettings()
                for key, value in data.items():
                    if hasattr(defaults, key):
                        expected_type = type(getattr(defaults, key))
                        # Allow int where float expected and vice versa
                        if expected_type in (int, float) and isinstance(value, (int, float)):
                            setattr(self.settings, key, expected_type(value))
                        elif isinstance(value, expected_type):
                            # [SECURITY] Block dangerous boolean overrides from being set to non-bool
                            setattr(self.settings, key, value)
                        else:
                            _emit_console_notice(
                                f"[SECURITY] Type mismatch for '{key}': expected {expected_type.__name__}, got {type(value).__name__}. Skipping."
                            )

                migrated = self._migrate_legacy_capacity_settings()
                feature_guard_changed = self._apply_runtime_feature_guards(self.settings)
                
                # [SECURITY] Force re-validate after loading
                try:
                    self.settings.__post_init__()
                except ValueError as e:
                    _emit_console_notice(f"[SECURITY] Settings validation failed: {e}. Resetting to defaults.")
                    self.settings = EditorSettings()

                if migrated or feature_guard_changed:
                    _emit_console_notice("Capacity settings migrated from legacy low defaults")
                    self.save_settings()

                self._sync_adaptive_mode()
                
                _emit_console_notice(f"Settings loaded from {self.settings_file}")
            else:
                _emit_console_notice("Creating default settings")
                self.save_settings()
                self._sync_adaptive_mode()
                
        except Exception as e:
            _emit_console_notice(f"Error loading settings: {e}")
            _emit_console_notice("Using default settings")
            self.settings = EditorSettings()
        return self.settings

    def _build_validated_settings(self, updates: Dict[str, Any]) -> EditorSettings:
        data = asdict(self.settings)
        data.update(updates)
        validated = EditorSettings(**data)
        self._apply_runtime_feature_guards(validated)
        return validated

    def _apply_runtime_feature_guards(self, settings: EditorSettings) -> bool:
        changed = False

        try:
            if getattr(settings, "spellcheck_enabled", False) and not _spellcheck_dependency_available():
                settings.spellcheck_enabled = False
                changed = True
                _emit_console_notice("Spell check disabled automatically: optional dependency 'wordfreq' is not installed")
        except Exception as guard_error:
            logging.debug(f"Spellcheck availability guard skipped: {guard_error}")

        return changed

    def _migrate_legacy_capacity_settings(self) -> bool:
        """Upgrade legacy low-capacity globals when per-model profiles are clearly higher."""
        try:
            ctx_map = self.settings.model_context_lengths if isinstance(self.settings.model_context_lengths, dict) else {}
            max_map = self.settings.model_max_tokens if isinstance(self.settings.model_max_tokens, dict) else {}

            has_high_profile = (
                any(_as_positive_int(v) >= 32000 for v in ctx_map.values())
                or any(_as_positive_int(v) >= 8000 for v in max_map.values())
            )
            if not has_high_profile:
                return False

            changed = False

            if _as_positive_int(getattr(self.settings, "ai_context_length", 0)) <= 4096:
                self.settings.ai_context_length = MODERN_GLOBAL_CONTEXT_LENGTH
                changed = True

            if _as_positive_int(getattr(self.settings, "ai_max_tokens", 0)) <= 1024:
                self.settings.ai_max_tokens = MODERN_GLOBAL_MAX_TOKENS
                changed = True

            # Legacy profili: yalnızca pozitif ama küçük (≤4000) değerleri
            # yükselt. 0 artık "auto" demek; dokunulmuyor.
            ctx_current = _as_positive_int(getattr(self.settings, "ai_context_max_tokens", 0))
            if 0 < ctx_current <= 4000:
                self.settings.ai_context_max_tokens = MODERN_CONTEXT_WINDOW_MAX
                changed = True

            reserve_tokens = _as_positive_int(getattr(self.settings, "ai_context_reserve_tokens", 0))
            ctx_cap = _as_positive_int(getattr(self.settings, "ai_context_max_tokens", 0))
            if 0 < reserve_tokens <= 500 or (ctx_cap > 0 and reserve_tokens >= ctx_cap):
                self.settings.ai_context_reserve_tokens = MODERN_CONTEXT_WINDOW_RESERVE
                changed = True

            return changed
        except Exception as e:
            logging.debug(f"Legacy capacity migration skipped: {e}")
            return False
    
    def save_settings(self):
        """Ayarları dosyaya kaydet (atomik yazma + yedek)"""
        data = asdict(self.settings)
        if self._atomic_save_json(self.settings_file, data):
            _emit_console_notice(f"Settings saved to {self.settings_file}")
            return True
        _emit_console_notice("Error saving settings (atomic save failed)")
        return False
    
    def get_setting(self, key: str, default: Any = None) -> Any:
        """Tekil ayar al"""
        return getattr(self.settings, key, default)
    
    def set_setting(self, key: str, value: Any):
        """Tekil ayar değiştir"""
        if hasattr(self.settings, key):
            self.settings = self._build_validated_settings({key: value})
            self.save_settings()
            self._sync_adaptive_mode()
        else:
            _emit_console_notice(f"Unknown setting: {key}")
    
    def update_settings(self, updates: Dict[str, Any]):
        """Çoklu ayar güncelle"""
        sanitized_updates = {}
        for key, value in updates.items():
            if hasattr(self.settings, key):
                sanitized_updates[key] = value
            else:
                _emit_console_notice(f"Unknown setting: {key}")

        self.settings = self._build_validated_settings(sanitized_updates)
        
        self.save_settings()
        self._sync_adaptive_mode()
    
    def reset_to_defaults(self):
        """Ayarları sıfırla"""
        self.settings = EditorSettings()
        self.save_settings()
        self._sync_adaptive_mode()
        _emit_console_notice("Settings reset to defaults")
    
    def export_settings(self, file_path: str):
        """Ayarları dışa aktar"""
        try:
            data = asdict(self.settings)
            with open(file_path, 'w', encoding='utf-8') as f:
                json.dump(data, f, indent=4, ensure_ascii=False)
            _emit_console_notice(f"Settings exported to {file_path}")
            return True
        except Exception as e:
            _emit_console_notice(f"Error exporting settings: {e}")
            return False
    
    def import_settings(self, file_path: str):
        """Ayarları içe aktar"""
        try:
            with open(file_path, encoding='utf-8') as f:
                data = json.load(f)
            
            self.update_settings(data)
            _emit_console_notice(f"Settings imported from {file_path}")
            return True
        except Exception as e:
            _emit_console_notice(f"Error importing settings: {e}")
            return False
    
    def get_all_settings(self) -> Dict[str, Any]:
        """Tüm ayarları al"""
        return asdict(self.settings)
    
    def get_settings_summary(self) -> str:
        """Ayar özetini al"""
        summary = f"""
🎨 UI Settings:
  Theme: {self.settings.theme}
  Font: {self.settings.font_family} {self.settings.font_size}px
  Word Wrap: {self.settings.word_wrap}
  Line Numbers: {self.settings.line_numbers}

🧠 AI Settings:
  Model: {self.settings.ai_model}
  Temperature: {self.settings.ai_temperature}
  Max Tokens: {self.settings.ai_max_tokens}
  Auto Apply: {self.settings.auto_apply}
  Real-time Updates: Every {self.settings.realtime_updates} chunks

🚀 Run Settings:
  Python: {self.settings.python_command}
  Node.js: {self.settings.node_command}
  Auto Run on Save: {self.settings.auto_run_on_save}

📁 File Settings:
  Auto Save: {self.settings.auto_save} ({self.settings.auto_save_interval}s)
  Encoding: {self.settings.default_encoding}
  Tab Size: {self.settings.tab_size}

🔍 LSP Settings:
  Enabled: {self.settings.lsp_enabled}
  Python LSP: {self.settings.python_lsp}
  JS LSP: {self.settings.javascript_lsp}

🌐 Network Settings:
  Ollama: {self.settings.ollama_host}:{self.settings.ollama_port}
    Network Timeout: {self.settings.network_timeout}s

🔔 Notifications:
  Enabled: {self.settings.show_notifications}
  Sound: {self.settings.sound_enabled}
  Level: {self.settings.notification_level}
        """
        return summary.strip()

# Global settings instance
settings_manager = SettingsManager()
_runtime_provider_api_keys: Dict[str, str] = {}
_runtime_provider_api_key_ids: Dict[str, int] = {}

# Convenience functions
def get_setting(key: str, default: Any = None) -> Any:
    """Global setting al"""
    return settings_manager.get_setting(key, default)

def set_setting(key: str, value: Any):
    """Global setting değiştir"""
    settings_manager.set_setting(key, value)

def set_provider_api_key(provider: str, api_key: str):
    """Sağlayıcı API anahtarını kaydet"""
    prov = (provider or "").strip().lower()
    if not prov:
        return
    settings_manager.settings.provider_api_keys[prov] = api_key
    settings_manager.save_settings()

def get_provider_api_key(provider: str) -> Optional[str]:
    """Sağlayıcı API anahtarını kalıcı ayarlardan al."""
    prov = (provider or "").strip().lower()
    if not prov:
        return None
    return settings_manager.settings.provider_api_keys.get(prov)

def get_effective_provider_api_key(provider: str) -> Optional[str]:
    """Runtime override varsa onu, yoksa kalıcı sağlayıcı API anahtarını al."""
    prov = (provider or "").strip().lower()
    if not prov:
        return None
    runtime = _runtime_provider_api_keys.get(prov)
    if runtime:
        return runtime
    return settings_manager.settings.provider_api_keys.get(prov)

def set_runtime_provider_api_key(provider: str, api_key: str, api_key_id: Optional[int] = None):
    """Persist etmeden geçici sağlayıcı API anahtarı kaydet."""
    prov = (provider or "").strip().lower()
    key = (api_key or "").strip()
    if not prov or not key:
        return
    _runtime_provider_api_keys[prov] = key
    if api_key_id is None:
        _runtime_provider_api_key_ids.pop(prov, None)
        return
    try:
        _runtime_provider_api_key_ids[prov] = int(api_key_id)
    except Exception:
        _runtime_provider_api_key_ids.pop(prov, None)

def get_runtime_provider_api_key_id(provider: str) -> Optional[int]:
    """Return the remote pool key id for a runtime provider key when available."""
    prov = (provider or "").strip().lower()
    if not prov:
        return None
    try:
        value = _runtime_provider_api_key_ids.get(prov)
        return int(value) if value is not None else None
    except Exception:
        return None

def clear_runtime_provider_api_keys(provider: Optional[str] = None):
    """Geçici sağlayıcı API anahtarlarını temizle."""
    prov = (provider or "").strip().lower()
    if prov:
        _runtime_provider_api_keys.pop(prov, None)
        _runtime_provider_api_key_ids.pop(prov, None)
        return
    _runtime_provider_api_keys.clear()
    _runtime_provider_api_key_ids.clear()

def set_provider_models(provider: str, models: list):
    prov = (provider or "").strip().lower()
    if not prov:
        return
    if not isinstance(models, list):
        return
    settings_manager.settings.provider_models[prov] = models
    settings_manager.save_settings()

def get_provider_models(provider: str) -> list:
    prov = (provider or "").strip().lower()
    try:
        return list(settings_manager.settings.provider_models.get(prov, []))
    except Exception:
        return []


def set_provider_config(provider: str, config: dict):
    prov = (provider or "").strip().lower()
    if not prov:
        return
    if not isinstance(config, dict):
        return
    settings_manager.settings.provider_configs[prov] = config
    settings_manager.save_settings()


def get_provider_config(provider: str) -> dict:
    prov = (provider or "").strip().lower()
    try:
        cfg = settings_manager.settings.provider_configs.get(prov, {})
        return dict(cfg) if isinstance(cfg, dict) else {}
    except Exception:
        return {}


def set_model_context_length(model_name: str, ctx_tokens: int):
    name = (model_name or "").strip()
    if not name:
        return
    try:
        val = int(ctx_tokens)
    except Exception:
        return
    if val <= 0:
        return
    settings_manager.settings.model_context_lengths[name] = val
    settings_manager.save_settings()

def get_model_context_length(model_name: str, default: Optional[int] = None) -> int:
    try:
        resolved_ctx, _resolved_max = get_effective_model_limits(
            model_name,
            default_context=default,
            include_auto_model_fallback=True,
        )
        return int(resolved_ctx)
    except Exception as e:
        logging.debug(f"Settings parse ignored: {e}")
        if default is None:
            default = settings_manager.settings.ai_context_length
        try:
            return int(default)
        except Exception:
            return 16000

def set_model_max_tokens(model_name: str, max_tokens: int):
    name = (model_name or "").strip()
    if not name:
        return
    try:
        val = int(max_tokens)
    except Exception:
        return
    if val <= 0:
        return
    settings_manager.settings.model_max_tokens[name] = val
    settings_manager.save_settings()

def get_model_max_tokens(model_name: str, default: Optional[int] = None) -> int:
    try:
        _resolved_ctx, resolved_max = get_effective_model_limits(
            model_name,
            default_max_tokens=default,
            include_auto_model_fallback=True,
        )
        return int(resolved_max)
    except Exception as e:
        logging.debug(f"Settings parse ignored: {e}")
        if default is None:
            default = settings_manager.settings.ai_max_tokens
        try:
            return int(default)
        except Exception:
            return 4096


def get_recommended_model_limits(model_name: str) -> tuple[int, int]:
    """Return practical defaults for discovered models when presets are missing."""
    name = str(model_name or '').strip().lower()

    if ":" in name:
        provider, raw = name.split(":", 1)
        provider = provider.strip()
        raw = raw.strip()
        if provider in ("openai", "google", "xai", "openrouter", "azure", "anthropic", "deepseek"):
            name = raw
            if provider == "azure" and name.startswith("openai-"):
                name = name[len("openai-"):]

    if 'deepseek' in name:
        if 'v4-pro' in name:
            return 1000000, 16384
        if 'v4-flash' in name:
            return 1000000, 16384
        if 'reasoner' in name:
            return 128000, 64000
        return 128000, 8000

    if name.startswith('gpt-5.5'):
        return 1050000, 128000
    if name.startswith('gpt-5.2'):
        return 200000, 128000
    if name.startswith('gpt-5.1'):
        return 128000, 32768

    if name.startswith('gpt-5.4'):
        if 'mini' in name or 'nano' in name:
            return 400000, 128000
        return 1050000, 128000

    if name.startswith('gpt-4.1'):
        return 1047576, 32768

    if name.startswith('gpt-4o'):
        return 128000, 16384

    if name.startswith('gemini-2.5-pro') or name.startswith('gemini-2.0-pro') or name.startswith('gemini-1.5-pro'):
        return 2000000, 8192

    if name.startswith('gemini-2.5-') or name.startswith('gemini-2.0-') or name.startswith('gemini-1.5-'):
        return 1000000, 8192

    if name.startswith('grok-2-vision'):
        return 32768, 4096

    if name.startswith('grok-2'):
        return 131072, 8192

    if name.startswith('grok-4.3'):
        return 1000000, 32768

    if name.startswith('grok-4.20'):
        return 2000000, 32768

    if name.startswith('grok-4-1-fast'):
        return 2000000, 32768

    if name.startswith('grok-4'):
        return 2000000, 32768

    if 'qwen2.5' in name:
        return 131072, 8192

    if 'llama-3.1' in name:
        return 128000, 4096

    if 'kimi-k2-0711' in name:
        return 131072, 6000
    if 'kimi-k2' in name or 'kimi-k2.5' in name:
        return 262144, 16384

    if 'moonshot-v1-128k' in name:
        return 131072, 8192
    if 'moonshot-v1-32k' in name:
        return 32768, 4096
    if 'moonshot-v1-8k' in name:
        return 8192, 2048

    if 'kimi-k2.6' in name:
        return 262144, 16384

    if 'claude' in name:
        if 'opus-4.8' in name:
            return 1000000, 300000
        if 'opus-4.7' in name:
            return 1000000, 128000
        if 'opus-4' in name:
            return 1000000, 128000
        if 'sonnet-4.6' in name:
            return 1000000, 64000
        if 'sonnet-4' in name:
            return 1000000, 64000
        if 'haiku-4.5' in name:
            return 200000, 64000
        if 'haiku-4' in name:
            return 200000, 64000
        if 'opus' in name:
            return 200000, 24000
        return 200000, 16000

    return MODERN_GLOBAL_CONTEXT_LENGTH, MODERN_GLOBAL_MAX_TOKENS


def get_effective_model_limits(
    model_name: str,
    default_context: Optional[int] = None,
    default_max_tokens: Optional[int] = None,
    include_auto_model_fallback: bool = True,
) -> tuple[int, int]:
    """Resolve model limits with a single precedence chain used across UI/engine paths."""
    name = (model_name or "").strip()
    settings = get_settings()

    if not isinstance(settings.model_context_lengths, dict):
        settings.model_context_lengths = {}
    if not isinstance(settings.model_max_tokens, dict):
        settings.model_max_tokens = {}

    rec_ctx, rec_max = get_recommended_model_limits(name)

    resolved_default_ctx = _as_positive_int(
        default_context,
        _as_positive_int(getattr(settings, "ai_context_length", MODERN_GLOBAL_CONTEXT_LENGTH), MODERN_GLOBAL_CONTEXT_LENGTH),
    )
    resolved_default_max = _as_positive_int(
        default_max_tokens,
        _as_positive_int(getattr(settings, "ai_max_tokens", MODERN_GLOBAL_MAX_TOKENS), MODERN_GLOBAL_MAX_TOKENS),
    )

    auto_ctx = None
    auto_max = None
    auto_labels = ("Auto Model 1", "Auto Model", "Auto Model 2")
    if include_auto_model_fallback and name not in auto_labels:
        for label in auto_labels:
            if auto_ctx is None:
                auto_ctx = _as_positive_int(settings.model_context_lengths.get(label))
            if auto_max is None:
                auto_max = _as_positive_int(settings.model_max_tokens.get(label))
            if auto_ctx is not None and auto_max is not None:
                break

    resolved_ctx = (
        _as_positive_int(settings.model_context_lengths.get(name))
        or _as_positive_int(rec_ctx)
        or auto_ctx
        or resolved_default_ctx
        or MODERN_GLOBAL_CONTEXT_LENGTH
    )
    resolved_max = (
        _as_positive_int(settings.model_max_tokens.get(name))
        or _as_positive_int(rec_max)
        or auto_max
        or resolved_default_max
        or MODERN_GLOBAL_MAX_TOKENS
    )

    return int(resolved_ctx), int(resolved_max)

def get_all_settings() -> Dict[str, Any]:
    """Tüm ayarları al"""
    return settings_manager.get_all_settings()

def get_settings() -> EditorSettings:
    """EditorSettings instance'ını al - yeni ayarlar için"""
    return settings_manager.settings

def save_settings():
    """Ayarları kaydet"""
    settings_manager.save_settings()

def sync_adaptive_config():
    """Performance mode'u adaptive config ile senkronize et."""
    settings_manager._sync_adaptive_mode()
