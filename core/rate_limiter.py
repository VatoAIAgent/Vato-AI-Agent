"""
Rate Limiting ve Güvenlik Decorator'ları
AI'in aşırı kaynak kullanımını önlemek için
"""

import time
import logging
import functools
from typing import Optional, Dict, Any
from collections.abc import Callable
from dataclasses import dataclass
from collections import defaultdict
import threading


@dataclass
class RateLimitConfig:
    """Rate limiting yapılandırması"""
    max_calls: int = 50  # Maksimum çağrı sayısı
    window_seconds: int = 120  # Zaman penceresi (saniye)
    block_duration: int = 180  # Blok süresi (saniye) - aşılırsa
    

class RateLimiter:
    """Thread-safe rate limiter"""
    
    def __init__(self):
        self._lock = threading.Lock()
        self._calls: Dict[str, list] = defaultdict(list)  # key -> [timestamps]
        self._blocked: Dict[str, float] = {}  # key -> unblock_time
    
    def is_allowed(self, key: str, config: RateLimitConfig) -> tuple[bool, Optional[str]]:
        """
        Çağrıya izin verilir mi kontrol et
        Returns: (is_allowed, reason_if_blocked)
        """
        with self._lock:
            now = time.time()
            
            # Blok kontrolü
            if key in self._blocked:
                if now < self._blocked[key]:
                    remaining = int(self._blocked[key] - now)
                    return False, f"Rate limit exceeded. Blocked for {remaining}s"
                else:
                    # Blok süresi doldu
                    del self._blocked[key]
                    self._calls[key] = []
            
            # Eski çağrıları temizle
            cutoff = now - config.window_seconds
            self._calls[key] = [t for t in self._calls[key] if t > cutoff]
            
            # Limit kontrolü
            if len(self._calls[key]) >= config.max_calls:
                # Blokla
                self._blocked[key] = now + config.block_duration
                return False, f"Rate limit exceeded ({config.max_calls} calls in {config.window_seconds}s). Blocked for {config.block_duration}s"
            
            # Çağrıyı kaydet
            self._calls[key].append(now)
            return True, None
    
    def get_status(self, key: str, config: RateLimitConfig) -> Dict[str, Any]:
        """Rate limit durumunu al"""
        with self._lock:
            now = time.time()
            
            # Blok kontrolü
            if key in self._blocked:
                if now < self._blocked[key]:
                    return {
                        'blocked': True,
                        'remaining_block': int(self._blocked[key] - now),
                        'calls_in_window': len(self._calls[key])
                    }
            
            # Eski çağrıları temizle
            cutoff = now - config.window_seconds
            valid_calls = [t for t in self._calls[key] if t > cutoff]
            
            return {
                'blocked': False,
                'remaining_block': 0,
                'calls_in_window': len(valid_calls),
                'max_calls': config.max_calls,
                'remaining_calls': config.max_calls - len(valid_calls)
            }
    
    def allow(self, key: str, config: Optional[RateLimitConfig] = None) -> bool:
        """Kısa kullanım için: çağrıya izin verilir mi?"""
        if config is None:
            config = RateLimitConfig()
        is_allowed, _ = self.is_allowed(key, config)
        return is_allowed


# Global rate limiter instance
_rate_limiter = RateLimiter()


def rate_limit(
    max_calls: int = 10,
    window_seconds: int = 60,
    block_duration: int = 300,
    key_func: Optional[Callable[..., str]] = None
):
    """
    Rate limiting decorator
    
    Usage:
        @rate_limit(max_calls=5, window_seconds=60)
        def read_file(path):
            pass
            
        @rate_limit(key_func=lambda self: f"user_{self.user_id}")
        def process_data(self):
            pass
    """
    config = RateLimitConfig(
        max_calls=max_calls,
        window_seconds=window_seconds,
        block_duration=block_duration
    )
    
    def decorator(func: Callable) -> Callable:
        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            # Key oluştur
            if key_func:
                key = key_func(*args, **kwargs)
            else:
                key = f"{func.__module__}.{func.__name__}"
            
            # Rate limit kontrolü
            is_allowed, reason = _rate_limiter.is_allowed(key, config)
            
            if not is_allowed:
                logging.warning(f"[SECURITY] Rate limit blocked: {key} - {reason}")
                raise RateLimitExceeded(reason)
            
            # Fonksiyonu çalıştır
            return func(*args, **kwargs)
        
        # Status metodu ekle
        setattr(
            wrapper,
            "get_rate_limit_status",
            lambda *a, **kw: _rate_limiter.get_status(
                key_func(*a, **kw) if key_func else f"{func.__module__}.{func.__name__}",
                config
            ),
        )
        
        return wrapper
    return decorator


class RateLimitExceeded(Exception):
    """Rate limit aşıldığında fırlatılır"""
    pass


# Özel decorator'lar

def _adaptive_rate(param: str, fallback: int) -> int:
    try:
        from core.adaptive_config import adaptive_get_int
        return adaptive_get_int(param)
    except Exception:
        return fallback


def rate_limit_file_operations(max_calls: Optional[int] = None, window_seconds: Optional[int] = None):
    """Dosya operasyonları için rate limiting"""
    return rate_limit(
        max_calls=max_calls or _adaptive_rate('ai_rate_limit_calls', 20),
        window_seconds=window_seconds or _adaptive_rate('ai_rate_limit_window', 60),
        key_func=lambda *args, **kwargs: "file_operations"
    )


def rate_limit_terminal_commands(max_calls: Optional[int] = None, window_seconds: Optional[int] = None):
    """Terminal komutları için rate limiting"""
    return rate_limit(
        max_calls=max_calls or max(5, _adaptive_rate('ai_rate_limit_calls', 10) // 10),
        window_seconds=window_seconds or _adaptive_rate('ai_rate_limit_window', 60),
        key_func=lambda *args, **kwargs: "terminal_commands"
    )


def rate_limit_network_requests(max_calls: Optional[int] = None, window_seconds: Optional[int] = None):
    """Network istekleri için rate limiting"""
    return rate_limit(
        max_calls=max_calls or max(10, _adaptive_rate('ai_rate_limit_calls', 30) // 3),
        window_seconds=window_seconds or _adaptive_rate('ai_rate_limit_window', 60),
        key_func=lambda *args, **kwargs: "network_requests"
    )


def rate_limit_ai_calls(max_calls: Optional[int] = None, window_seconds: Optional[int] = None):
    """AI çağrıları için rate limiting"""
    return rate_limit(
        max_calls=max_calls or _adaptive_rate('ai_rate_limit_calls', 300),
        window_seconds=window_seconds or _adaptive_rate('ai_rate_limit_window', 120),
        key_func=lambda *args, **kwargs: "ai_calls"
    )


# Resource Quota Yönetimi

@dataclass
class ResourceQuota:
    """Kaynak kotaları"""
    max_memory_mb: int = 1024  # Maksimum bellek kullanımı (MB)
    max_cpu_percent: int = 50  # Maksimum CPU kullanımı (%)
    max_file_descriptors: int = 100  # Maksimum açık dosya sayısı
    max_network_connections: int = 10  # Maksimum network bağlantısı


class ResourceMonitor:
    """Kaynak kullanımını izle ve kotaları uygula"""
    
    def __init__(self, quota: Optional[ResourceQuota] = None):
        self.quota = quota or ResourceQuota()
        self._lock = threading.Lock()
        self._active_connections = 0
        self._open_files = 0
    
    def check_memory(self) -> tuple[bool, str]:
        """Bellek kullanımını kontrol et"""
        try:
            import psutil
            process = psutil.Process()
            memory_mb = process.memory_info().rss / (1024 * 1024)
            
            if memory_mb > self.quota.max_memory_mb:
                return False, f"Memory quota exceeded: {memory_mb:.1f}MB / {self.quota.max_memory_mb}MB"
            
            return True, f"Memory OK: {memory_mb:.1f}MB / {self.quota.max_memory_mb}MB"
        except Exception as e:
            logging.error(f"[SECURITY] Memory check failed: {e}")
            return True, "Memory check skipped"
    
    def check_cpu(self) -> tuple[bool, str]:
        """CPU kullanımını kontrol et"""
        try:
            import psutil
            process = psutil.Process()
            cpu_percent = process.cpu_percent(interval=0)
            
            if cpu_percent > self.quota.max_cpu_percent:
                return False, f"CPU quota exceeded: {cpu_percent:.1f}% / {self.quota.max_cpu_percent}%"
            
            return True, f"CPU OK: {cpu_percent:.1f}% / {self.quota.max_cpu_percent}%"
        except Exception as e:
            logging.error(f"[SECURITY] CPU check failed: {e}")
            return True, "CPU check skipped"
    
    def acquire_network_connection(self) -> tuple[bool, str]:
        """Network bağlantısı kotası al"""
        with self._lock:
            if self._active_connections >= self.quota.max_network_connections:
                return False, f"Network connection quota exceeded: {self._active_connections} / {self.quota.max_network_connections}"
            
            self._active_connections += 1
            return True, f"Network connection acquired: {self._active_connections} / {self.quota.max_network_connections}"
    
    def release_network_connection(self):
        """Network bağlantısı kotası serbest bırak"""
        with self._lock:
            self._active_connections = max(0, self._active_connections - 1)
    
    def acquire_file_descriptor(self) -> tuple[bool, str]:
        """Dosya tanımlayıcı kotası al"""
        with self._lock:
            if self._open_files >= self.quota.max_file_descriptors:
                return False, f"File descriptor quota exceeded: {self._open_files} / {self.quota.max_file_descriptors}"
            
            self._open_files += 1
            return True, f"File descriptor acquired: {self._open_files} / {self.quota.max_file_descriptors}"
    
    def release_file_descriptor(self):
        """Dosya tanımlayıcı kotası serbest bırak"""
        with self._lock:
            self._open_files = max(0, self._open_files - 1)
    
    def get_status(self) -> Dict[str, Any]:
        """Kaynak kullanım durumunu al"""
        return {
            'network_connections': {
                'active': self._active_connections,
                'max': self.quota.max_network_connections,
                'available': self.quota.max_network_connections - self._active_connections
            },
            'file_descriptors': {
                'open': self._open_files,
                'max': self.quota.max_file_descriptors,
                'available': self.quota.max_file_descriptors - self._open_files
            }
        }


# Global resource monitor
_resource_monitor = ResourceMonitor()


def get_rate_limiter(max_calls: Optional[int] = None, window_seconds: Optional[int] = None) -> RateLimiter:
    """Global rate limiter instance'ı al veya yeni oluştur"""
    global _rate_limiter
    if _rate_limiter is None:
        _rate_limiter = RateLimiter()
    return _rate_limiter


def get_resource_monitor() -> ResourceMonitor:
    """Global resource monitor instance'ı al"""
    return _resource_monitor


def check_resources() -> tuple[bool, list]:
    """
    Tüm kaynakları kontrol et
    Returns: (all_ok, error_messages)
    """
    monitor = get_resource_monitor()
    errors = []
    
    # Memory check
    ok, msg = monitor.check_memory()
    if not ok:
        errors.append(msg)
    
    # CPU check
    ok, msg = monitor.check_cpu()
    if not ok:
        errors.append(msg)
    
    return len(errors) == 0, errors
