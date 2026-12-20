"""
Provider Controller - AI provider ve model yönetimi
Provider discovery, API key management, model listing
"""

from .base_controller import BaseController


class ProviderController(BaseController):
    """
    AI Provider yönetimi
    - Provider discovery
    - API key configuration
    - Model listing & caching
    - Provider health checks
    """
    
    # ============================================================================
    # PROVIDER CONFIGURATION
    # ============================================================================
    
    PROVIDERS = {
        "anthropic": {
            "name": "Anthropic",
            "models_method": "list_anthropic_models",
            "requires_api_key": True,
            "api_key_env": "ANTHROPIC_API_KEY",
            "doc_url": "https://console.anthropic.com"
        },
        "openai": {
            "name": "OpenAI",
            "models_method": "list_openai_models",
            "requires_api_key": True,
            "api_key_env": "OPENAI_API_KEY",
            "doc_url": "https://platform.openai.com/api-keys"
        },
        "deepseek": {
            "name": "DeepSeek",
            "models_method": "list_deepseek_models",
            "requires_api_key": True,
            "api_key_env": "DEEPSEEK_API_KEY",
            "doc_url": "https://platform.deepseek.com"
        },
        "kimi": {
            "name": "Kimi (Moonshot)",
            "models_method": "list_kimi_models",
            "requires_api_key": True,
            "api_key_env": "MOONSHOT_API_KEY",
            "doc_url": "https://platform.moonshot.cn"
        },
        "google": {
            "name": "Google Gemini",
            "models_method": "list_google_models",
            "requires_api_key": True,
            "api_key_env": "GOOGLE_API_KEY",
            "doc_url": "https://makersuite.google.com/app/apikey"
        },
        "xai": {
            "name": "xAI (Grok)",
            "models_method": "list_xai_models",
            "requires_api_key": True,
            "api_key_env": "XAI_API_KEY",
            "doc_url": "https://console.x.ai"
        },
        "openrouter": {
            "name": "OpenRouter",
            "models_method": "list_openrouter_models",
            "requires_api_key": True,
            "api_key_env": "OPENROUTER_API_KEY",
            "doc_url": "https://openrouter.ai/keys"
        },
        "ollama": {
            "name": "Ollama (Local)",
            "models_method": "get_models",
            "requires_api_key": False,
            "local": True,
            "default_url": "http://localhost:11434"
        },
        "azure": {
            "name": "Azure OpenAI",
            "models_method": "list_azure_deployments",
            "requires_api_key": True,
            "requires_endpoint": True,
            "api_key_env": "AZURE_API_KEY",
            "doc_url": "https://portal.azure.com"
        }
    }
    
    # ============================================================================
    # DISCOVERY & LISTING
    # ============================================================================

    def _normalize_provider_key(self, provider: str) -> str:
        return (provider or "").strip().lower()

    def _require_known_provider(self, provider: str) -> str | None:
        prov_lower = self._normalize_provider_key(provider)
        if prov_lower not in self.PROVIDERS:
            self.show_message(f"Unknown provider: {provider}", "error")
            return None
        return prov_lower
    
    def discover_all_providers(self) -> dict:
        """Tüm provider'ları tarayıp hangileri aktif olduğunu kontrol et"""
        results = {}
        try:
            for provider_key, provider_info in self.PROVIDERS.items():
                try:
                    is_available = self.check_provider_available(provider_key)
                    results[provider_key] = {
                        "name": provider_info["name"],
                        "available": is_available,
                        "local": provider_info.get("local", False)
                    }
                except Exception as e:
                    results[provider_key] = {
                        "name": provider_info["name"],
                        "available": False,
                        "error": str(e)
                    }
            return results
        except Exception as e:
            self.show_message(f"Provider discovery error: {e}", "error")
            return {}
    
    def check_provider_available(self, provider: str) -> bool:
        """Belirtilen provider'ın kullanılabilir olup olmadığını kontrol et"""
        try:
            prov_lower = self._normalize_provider_key(provider)
            
            if prov_lower not in self.PROVIDERS:
                return False
            
            prov_info = self.PROVIDERS[prov_lower]
            
            # Local provider kontrolleri
            if prov_info.get("local"):
                if prov_lower == "ollama":
                    try:
                        if hasattr(self.main_window, 'ai_engine'):
                            models = self.main_window.ai_engine.get_models()
                            return len(models) > 0
                    except Exception:
                        return False
            
            # API key requirement check
            if prov_info.get("requires_api_key"):
                api_key = self.get_provider_api_key(prov_lower)
                if not api_key:
                    return False
            
            # Try to list models
            if hasattr(self.main_window, 'ai_engine'):
                ai_engine = self.main_window.ai_engine
                method_name = prov_info.get("models_method")
                
                if method_name and hasattr(ai_engine, method_name):
                    try:
                        method = getattr(ai_engine, method_name)
                        models = method()
                        return len(models) > 0
                    except Exception:
                        return False
            
            return False
        except Exception as e:
            self.show_message(f"Provider check error: {e}", "error")
            return False
    
    def list_provider_models(self, provider: str) -> list:
        """Provider'ın model listesini getir"""
        try:
            prov_lower = self._normalize_provider_key(provider)
            
            if prov_lower not in self.PROVIDERS:
                self.show_message(f"Unknown provider: {provider}", "error")
                return []
            
            prov_info = self.PROVIDERS[prov_lower]
            
            if not hasattr(self.main_window, 'ai_engine'):
                return []
            
            ai_engine = self.main_window.ai_engine
            method_name = prov_info.get("models_method")
            
            if method_name and hasattr(ai_engine, method_name):
                try:
                    method = getattr(ai_engine, method_name)
                    models = method()
                    self.set_setting(f"provider_{prov_lower}_models", models)
                    return models if models else []
                except Exception as e:
                    self.show_message(f"{provider} model list error: {e}", "error")
                    return []
            
            return []
        except Exception as e:
            self.show_message(f"List models error: {e}", "error")
            return []
    
    # ============================================================================
    # API KEY MANAGEMENT
    # ============================================================================
    
    def set_provider_api_key(self, provider: str, api_key: str) -> bool:
        """Provider için API key kaydet"""
        try:
            prov_lower = self._require_known_provider(provider)
            if prov_lower is None:
                return False
            
            if not api_key or not api_key.strip():
                self.show_message(f"Invalid API key for {provider}", "error")
                return False
            
            key = api_key.strip()
            self.set_setting(f"provider_{prov_lower}_api_key", key)
            self.show_message(f"✅ {provider} API key saved")
            return True
        except Exception as e:
            self.show_message(f"Error saving API key: {e}", "error")
            return False
    
    def get_provider_api_key(self, provider: str) -> str:
        """Provider'ın kaydedilmiş API key'ini getir"""
        try:
            prov_lower = self._normalize_provider_key(provider)
            if prov_lower not in self.PROVIDERS:
                return ""
            key = self.get_setting(f"provider_{prov_lower}_api_key", "")
            return key
        except Exception:
            return ""
    
    def clear_provider_api_key(self, provider: str) -> bool:
        """Provider'ın API key'ini sil"""
        try:
            prov_lower = self._require_known_provider(provider)
            if prov_lower is None:
                return False
            self.set_setting(f"provider_{prov_lower}_api_key", "")
            self.show_message(f"Cleared {provider} API key")
            return True
        except Exception as e:
            self.show_message(f"Error clearing API key: {e}", "error")
            return False
    
    # ============================================================================
    # PROVIDER CONFIGURATION
    # ============================================================================
    
    def get_provider_config(self, provider: str) -> dict:
        """Provider'ın SavedConfig'i getir"""
        try:
            prov_lower = self._normalize_provider_key(provider)
            if prov_lower not in self.PROVIDERS:
                return {}
            config = self.get_setting(f"provider_{prov_lower}_config", {})
            return config if isinstance(config, dict) else {}
        except Exception:
            return {}
    
    def set_provider_config(self, provider: str, config: dict) -> bool:
        """Provider configuration kaydet"""
        try:
            prov_lower = self._require_known_provider(provider)
            if prov_lower is None:
                return False
            if not isinstance(config, dict):
                config = {}
            self.set_setting(f"provider_{prov_lower}_config", config)
            self.show_message(f"Provider config saved for {provider}")
            return True
        except Exception as e:
            self.show_message(f"Config error: {e}", "error")
            return False
    
    def update_provider_config(self, provider: str, updates: dict) -> bool:
        """Provider configuration'u güncelle (merge)"""
        try:
            current = self.get_provider_config(provider)
            current.update(updates)
            return self.set_provider_config(provider, current)
        except Exception as e:
            self.show_message(f"Config update error: {e}", "error")
            return False
    
    # ============================================================================
    # HEALTH & STATUS
    # ============================================================================
    
    def get_provider_status(self, provider: str) -> dict:
        """Provider'ın güncel durumunu getir"""
        try:
            prov_lower = self._normalize_provider_key(provider)
            
            if prov_lower not in self.PROVIDERS:
                return {"status": "unknown"}
            
            prov_info = self.PROVIDERS[prov_lower]
            
            return {
                "name": prov_info["name"],
                "available": self.check_provider_available(prov_lower),
                "api_key_set": bool(self.get_provider_api_key(prov_lower)) if prov_info.get("requires_api_key") else True,
                "local": prov_info.get("local", False),
                "model_count": len(self.list_provider_models(prov_lower))
            }
        except Exception as e:
            return {"status": "error", "error": str(e)}
    
    def get_all_provider_status(self) -> dict:
        """Tüm provider'ların durumunu getir"""
        status = {}
        try:
            for provider_key in self.PROVIDERS.keys():
                status[provider_key] = self.get_provider_status(provider_key)
            return status
        except Exception as e:
            self.show_message(f"Status error: {e}", "error")
            return {}
    
    # ============================================================================
    # PROVIDER SWITCHING
    # ============================================================================
    
    def set_active_provider(self, provider: str) -> bool:
        """Aktif AI provider'ını değiştir"""
        try:
            prov_lower = self._normalize_provider_key(provider)
            
            if prov_lower not in self.PROVIDERS:
                self.show_message(f"Unknown provider: {provider}", "error")
                return False
            
            if not self.check_provider_available(prov_lower):
                self.show_message(f"{provider} is not available", "error")
                return False
            
            self.set_setting("active_provider", prov_lower)
            
            # Update AI engine if possible
            if hasattr(self.main_window, 'ai_engine'):
                self.main_window.ai_engine.provider = prov_lower
            
            self.show_message(f"Active provider: {self.PROVIDERS[prov_lower]['name']}")
            return True
        except Exception as e:
            self.show_message(f"Provider switch error: {e}", "error")
            return False
    
    def get_active_provider(self) -> str:
        """Şu anda aktif olan provider'ı getir"""
        return self.get_setting("active_provider", "openai")
    
    # ============================================================================
    # FALLBACK & FAILOVER
    # ============================================================================
    
    def get_fallback_providers(self, provider: str) -> list:
        """Belirtilen provider başarısız olursa fallback provider'ları getir"""
        fallback_map = {
            "anthropic": ["openai", "deepseek"],
            "openai": ["anthropic", "deepseek"],
            "deepseek": ["openai", "anthropic"],
            "kimi": ["openai", "deepseek"],
            "google": ["openai", "anthropic"],
            "xai": ["openai", "deepseek"],
            "openrouter": ["openai"],
            "azure": ["openai"],
            "ollama": ["openai", "deepseek"]
        }
        
        prov_lower = self._normalize_provider_key(provider)
        options = fallback_map.get(prov_lower, ["openai"])
        
        # Filter to only available providers
        available = [p for p in options if self.check_provider_available(p)]
        return available if available else ["openai"]
    
    def try_provider_with_fallback(self, provider: str, model: str) -> bool:
        """Provider'ı deneme, başarısızsa fallback'e geç"""
        try:
            prov_lower = self._normalize_provider_key(provider)
            
            # Try primary provider
            if self.check_provider_available(prov_lower):
                self.set_active_provider(prov_lower)
                return True
            
            # Try fallbacks
            fallbacks = self.get_fallback_providers(prov_lower)
            for fallback in fallbacks:
                if self.check_provider_available(fallback):
                    self.show_message(f"Switched to {fallback} (fallback)")
                    self.set_active_provider(fallback)
                    return True
            
            self.show_message("No available providers", "error")
            return False
        except Exception as e:
            self.show_message(f"Fallback error: {e}", "error")
            return False
