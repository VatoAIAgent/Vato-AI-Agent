"""
Remote Model Client - vato.tr API endpoint'i ile iletişim
Auto Model seçildiğinde uzaktan model ve API key çeker
"""

import json
import os
import time
import urllib.request
import urllib.error
import logging
from typing import Dict, Any, Optional
from core.settings_manager import get_settings, get_app_dir, set_setting


class RemoteModelClient:
    """vato.tr API endpoint'i ile iletişim kuran client"""
    
    _CONFIG_CACHE_TTL_SECONDS = 300

    def __init__(self, api_url: Optional[str] = None):
        """
        Initialize remote model client
        
        Args:
            api_url: vato.tr API URL (optional, defaults to settings)
        """
        self.api_url = api_url or self._get_api_url()
        self.app_id = self._get_app_id()
        self.token = self._get_token()
        self.guest_mode_enabled = self._get_guest_mode_enabled()
        self.guest_token = self._get_guest_token()
        self.timeout = 10
        self.proxy_timeout = self._get_proxy_timeout()
        self.auth_api_url: str = "https://vato.tr/api/auth.php"
        self.update_api_url: str = "https://vato.tr/api/update.php"
        self._config_cache: Optional[Dict[str, Any]] = None
        self._config_cache_time: float = 0.0
        self._config_cache_key: str = ""

    def _refresh_runtime_settings(self) -> None:
        """Refresh mutable remote settings so singleton clients do not hold stale auth state."""
        self.api_url = self._get_api_url()
        self.app_id = self._get_app_id()
        self.token = self._get_token()
        self.guest_mode_enabled = self._get_guest_mode_enabled()
        self.guest_token = self._get_guest_token()
        self.proxy_timeout = self._get_proxy_timeout()
    
    def _get_api_url(self) -> str:
        """API URL'yi settings'ten al"""
        try:
            settings = get_settings()
            # Önce remote_api_url kontrol et, yoksa default kullan
            url = getattr(settings, 'remote_api_url', None)
            if not url:
                url = "https://vato.tr/api/model_config.php"
            return url.rstrip('/')
        except Exception as e:
            logging.warning(f"Failed to get API URL from settings: {e}, using default")
            return "https://vato.tr/api/model_config.php"
    
    def _get_app_id(self) -> str:
        """App ID'yi settings'ten al"""
        try:
            settings = get_settings()
            app_id = getattr(settings, 'remote_app_id', 'vato_ai_editor')
            return app_id
        except Exception as e:
            logging.warning(f"Failed to get app ID from settings: {e}, using default")
            return "vato_ai_editor"
    
    def _get_token(self) -> str:
        """Token'ı settings'ten al"""
        try:
            settings = get_settings()
            token = getattr(settings, 'remote_api_token', '')
            if token:
                return token

            # Fallback: if user is logged in, read token from persisted user session.
            session_path = os.path.join(get_app_dir(), "user_session.json")
            if os.path.exists(session_path):
                try:
                    with open(session_path, encoding='utf-8') as f:
                        data = json.load(f)
                    session_token = (data or {}).get('token', '')
                    if session_token:
                        # Persist to settings so future loads don't depend on fallback.
                        set_setting('remote_api_token', session_token)
                        return session_token
                except Exception as e:
                    logging.debug(f"Failed to read token from user session: {e}")

            return token
        except Exception as e:
            logging.warning(f"Failed to get token from settings: {e}")
            return ""

    def _get_guest_mode_enabled(self) -> bool:
        """Guest read-only mode setting"""
        try:
            settings = get_settings()
            return bool(getattr(settings, 'remote_guest_mode_enabled', True))
        except Exception:
            return True

    def _get_guest_token(self) -> str:
        """Guest token from settings"""
        try:
            settings = get_settings()
            token = getattr(settings, 'remote_guest_token', 'guest_readonly_v1')
            return (token or '').strip()
        except Exception:
            return 'guest_readonly_v1'

    def _get_proxy_timeout(self) -> float:
        try:
            settings = get_settings()
            value = getattr(settings, 'remote_proxy_timeout_seconds', 900)
            timeout = float(value)
            if timeout <= 0:
                return 900.0
            return timeout
        except Exception:
            return 900.0
    
    def get_config(self, config_slot: int = 1) -> Optional[Dict[str, Any]]:
        """
        Model configuration'ı uzaktan al

        Returns:
            Dict with default_model, default_context_length, default_max_tokens, and api_keys, or None on failure
        """
        self._refresh_runtime_settings()
        settings = get_settings()
        slot = int(config_slot or 1)
        enabled_field = 'remote_auto_model2_enabled' if slot == 2 else 'remote_auto_model_enabled'
        if not bool(getattr(settings, enabled_field, True)):
            logging.info("Remote Auto Model slot %s disabled in settings; skipping vato.tr config fetch", slot)
            return None

        cache_key = f"{self.api_url}|{self.app_id}|{self.token}|{slot}"
        now = time.time()
        if (
            self._config_cache
            and self._config_cache_key == cache_key
            and (now - self._config_cache_time) < self._CONFIG_CACHE_TTL_SECONDS
        ):
            logging.debug("Remote config cache hit (age=%.0fs)", now - self._config_cache_time)
            return self._config_cache

        try:
            action = "get_config2" if slot == 2 else "get_config"
            url = f"{self.api_url}?action={action}"

            token_for_request = self.token
            if not token_for_request and self.guest_mode_enabled and self.guest_token:
                token_for_request = self.guest_token

            data = {
                'app_id': self.app_id,
                'token': token_for_request
            }
            
            logging.info(f"Fetching remote config from: {url}")
            token_log_value = '*' * len(token_for_request) if token_for_request else 'empty'
            guest_flag = (not self.token and token_for_request == self.guest_token and self.guest_mode_enabled)
            logging.info(f"Request data: app_id={self.app_id}, token={token_log_value}, guest_mode={guest_flag}")
            
            json_data = json.dumps(data).encode('utf-8')
            req = urllib.request.Request(url, data=json_data, method='POST')
            req.add_header('Content-Type', 'application/json')
            
            with urllib.request.urlopen(req, timeout=self.timeout) as response:
                result = json.loads(response.read().decode('utf-8'))
                config = result.get('config', {}) if isinstance(result, dict) else {}
                api_keys = config.get('api_keys', []) if isinstance(config, dict) else []
                logging.info(
                    "Remote API response summary: success=%s, has_config=%s, default_model=%s, api_key_count=%s, guest_mode=%s",
                    bool(result.get('success')) if isinstance(result, dict) else False,
                    bool(config),
                    config.get('default_model') if isinstance(config, dict) else None,
                    len(api_keys) if isinstance(api_keys, list) else 0,
                    guest_flag,
                )
                
                if result.get('success'):
                    default_model = config.get('default_model')
                    default_context_length = config.get('default_context_length', 16000)
                    default_max_tokens = config.get('default_max_tokens', 4096)
                    logging.info(f"Remote config received: default_model={default_model}, context_length={default_context_length}, max_tokens={default_max_tokens}")
                    # Cache dynamic URLs from server response
                    if isinstance(config, dict):
                        self.auth_api_url = config.get('auth_api_url') or self.auth_api_url
                        self.update_api_url = config.get('update_api_url') or self.update_api_url
                    self._config_cache = config
                    self._config_cache_time = time.time()
                    self._config_cache_key = cache_key
                    return config
                else:
                    logging.error(f"Remote config failed: {result.get('error')}")
                    return None
                    
        except urllib.error.HTTPError as e:
            logging.error(f"HTTP error getting remote config: {e.code} - {e.reason}")
            return None
        except urllib.error.URLError as e:
            logging.error(f"URL error getting remote config: {e.reason}")
            return None
        except Exception as e:
            logging.error(f"Error getting remote config: {e}")
            return None
    
    def get_api_key_info(self, provider: str) -> Optional[Dict[str, Any]]:
        """
        Belirli bir provider için API key ve havuz kimliği al (load balancing ile)
        
        Args:
            provider: Provider name (e.g., 'deepseek', 'openai')
            
        Returns:
            Dict with api_key and api_key_id, or None on failure
        """
        try:
            self._refresh_runtime_settings()
            url = f"{self.api_url}?action=get_api_key"
            token_for_request = self.token
            if not token_for_request and self.guest_mode_enabled and self.guest_token:
                token_for_request = self.guest_token
            data = {
                'app_id': self.app_id,
                'token': token_for_request,
                'provider': provider
            }

            guest_flag = (not self.token and token_for_request == self.guest_token and self.guest_mode_enabled)
            logging.info(f"Fetching remote provider key: provider={provider}, guest_mode={guest_flag}")
            
            json_data = json.dumps(data).encode('utf-8')
            req = urllib.request.Request(url, data=json_data, method='POST')
            req.add_header('Content-Type', 'application/json')
            
            with urllib.request.urlopen(req, timeout=self.timeout) as response:
                result = json.loads(response.read().decode('utf-8'))
                
                if result.get('success'):
                    api_key = result.get('api_key')
                    api_key_id = result.get('api_key_id')
                    logging.info(f"API key received for provider {provider}")
                    return {
                        'api_key': api_key,
                        'api_key_id': api_key_id,
                        'provider': result.get('provider') or provider,
                    }
                else:
                    logging.error(f"API key request failed: {result.get('error')}")
                    return None
                    
        except urllib.error.HTTPError as e:
            logging.error(f"HTTP error getting API key: {e.code} - {e.reason}")
            return None
        except urllib.error.URLError as e:
            logging.error(f"URL error getting API key: {e.reason}")
            return None
        except Exception as e:
            logging.error(f"Error getting API key: {e}")
            return None

    def get_api_key(self, provider: str) -> Optional[str]:
        """Backward-compatible helper returning only the provider API key string."""
        info = self.get_api_key_info(provider)
        if not info:
            return None
        return info.get('api_key')

    def proxy_chat(self, provider: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        self._refresh_runtime_settings()
        provider_name = (provider or "").strip().lower()
        if not provider_name:
            return {"success": False, "error": "provider is required"}

        token_for_request = self.token
        if not token_for_request and self.guest_mode_enabled and self.guest_token:
            token_for_request = self.guest_token
        if not token_for_request:
            return {"success": False, "error": "token is required"}

        try:
            url = f"{self.api_url}?action=proxy_chat"
            data = {
                "app_id": self.app_id,
                "token": token_for_request,
                "provider": provider_name,
                "payload": payload,
            }
            json_data = json.dumps(data).encode("utf-8")
            req = urllib.request.Request(url, data=json_data, method="POST")
            req.add_header("Content-Type", "application/json")

            with urllib.request.urlopen(req, timeout=self.proxy_timeout) as response:
                raw = response.read().decode("utf-8", errors="replace")
            parsed = json.loads(raw)
            if isinstance(parsed, dict):
                return parsed
            return {"success": False, "error": "invalid proxy response"}
        except urllib.error.HTTPError as e:
            raw_err = e.read().decode("utf-8", errors="replace") if hasattr(e, "read") else str(e)
            code = getattr(e, "code", None)
            return {"success": False, "error": f"HTTP {code}: {raw_err}"}
        except Exception as e:
            return {"success": False, "error": str(e)}

    def open_proxy_stream(self, provider: str, payload: Dict[str, Any]):
        self._refresh_runtime_settings()
        provider_name = (provider or "").strip().lower()
        if not provider_name:
            raise ValueError("provider is required")

        token_for_request = self.token
        if not token_for_request and self.guest_mode_enabled and self.guest_token:
            token_for_request = self.guest_token
        if not token_for_request:
            raise ValueError("token is required")

        url = f"{self.api_url}?action=proxy_chat"
        data = {
            "app_id": self.app_id,
            "token": token_for_request,
            "provider": provider_name,
            "payload": payload,
        }
        json_data = json.dumps(data).encode("utf-8")
        req = urllib.request.Request(url, data=json_data, method="POST")
        req.add_header("Content-Type", "application/json")
        req.add_header("Accept", "text/event-stream")
        req.add_header("Connection", "keep-alive")
        return urllib.request.urlopen(req, timeout=self.proxy_timeout)
    
    def report_usage(self, model: str, api_key_id: int, success: bool = True) -> bool:
        """
        API key kullanımını raporla (load balancing istatistikleri için)
        
        Args:
            model: Kullanılan model adı
            api_key_id: API key ID'si
            success: İstek başarılı mı oldu
            
        Returns:
            True on success, False on failure
        """
        try:
            self._refresh_runtime_settings()
            url = f"{self.api_url}?action=report_usage"
            token_for_request = self.token
            if not token_for_request and self.guest_mode_enabled and self.guest_token:
                token_for_request = self.guest_token
            data = {
                'app_id': self.app_id,
                'token': token_for_request,
                'model': model,
                'api_key_id': api_key_id,
                'success': success
            }
            
            json_data = json.dumps(data).encode('utf-8')
            req = urllib.request.Request(url, data=json_data, method='POST')
            req.add_header('Content-Type', 'application/json')
            
            with urllib.request.urlopen(req, timeout=self.timeout) as response:
                result = json.loads(response.read().decode('utf-8'))
                return result.get('success', False)
                
        except Exception as e:
            logging.error(f"Error reporting usage: {e}")
            return False
    
    def get_default_model(self, config_slot: int = 1) -> Optional[str]:
        """
        Default model'i uzaktan al
        
        Returns:
            Default model string or None on failure
        """
        settings = get_settings()
        if not bool(getattr(settings, 'remote_auto_model_enabled', True)):
            local_model = str(getattr(settings, 'ai_model', '') or '').strip()
            if local_model:
                return local_model

        config = self.get_config(config_slot=config_slot)
        if config:
            return config.get('default_model')
        return None


# Singleton instance
_remote_client = None
_client_lock = None

def get_remote_client(api_url: Optional[str] = None) -> RemoteModelClient:
    """
    Remote model client singleton'ını al
    
    Args:
        api_url: Optional API URL override
        
    Returns:
        RemoteModelClient instance
    """
    global _remote_client, _client_lock
    
    if _client_lock is None:
        import threading
        _client_lock = threading.Lock()
    
    with _client_lock:
        if _remote_client is None:
            _remote_client = RemoteModelClient(api_url)
        return _remote_client


def refresh_remote_client():
    """Remote client'ı yenile (settings değiştiğinde çağır)"""
    global _remote_client
    _remote_client = None
