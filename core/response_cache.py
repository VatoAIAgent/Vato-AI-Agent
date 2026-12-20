"""
Advanced response caching system for better performance.
"""

import hashlib
import time
import json
import logging
from typing import Dict, List, Optional, Any
from dataclasses import dataclass
from datetime import datetime, timedelta

@dataclass
class CacheEntry:
    """Cache entry"""
    content: str
    timestamp: datetime
    hit_count: int = 0
    size: int = 0
    
class ResponseCache:
    """İleri seviye response cache sistemi"""
    
    def __init__(self, max_size: Optional[int] = None, ttl_hours: Optional[int] = None):
        # Adaptive defaults
        try:
            from core.adaptive_config import adaptive_get_int, adaptive_get
            _default_max = adaptive_get_int('response_cache_entries')
            _default_ttl = max(1, int(adaptive_get('cache_ttl_hours')))
        except Exception:
            _default_max, _default_ttl = 50, 2
        
        self.cache: Dict[str, CacheEntry] = {}
        self.max_size = max_size if max_size is not None else _default_max
        self.ttl = timedelta(hours=ttl_hours if ttl_hours is not None else _default_ttl)
        self.stats = {
            "hits": 0,
            "misses": 0,
            "evictions": 0,
            "total_saved_bytes": 0
        }
    
    def _generate_key(self, messages: List[Dict], is_continuation: bool = False) -> str:
        """Cache key oluştur - daha gelişmiş"""
        # Mesajları normalize et. Önemli: user mesajları TAM içerikle hash'lenir;
        # aksi halde sonu benzer ("...bu hatayı düzelt") iki farklı isteğin
        # cache key'i çakışır ve yanlış cevap döner.
        normalized_messages = []
        for msg in messages:
            raw = msg.get("content") or ""
            if msg["role"] == "user":
                content = raw
            else:
                # Assistant/system mesajlarında uzun cevapları özetle; hash zaten yapılıyor.
                content = raw[:200] if len(raw) > 200 else raw
            normalized_messages.append({
                "role": msg["role"],
                "content": content
            })
        
        # Context bilgilerini de ekle
        cache_data = {
            "messages": normalized_messages,
            "continuation": is_continuation,
            "hour": datetime.now().hour  # Saat bazlı grouping
        }
        
        # Hash oluştur
        content_str = json.dumps(cache_data, sort_keys=True)
        return hashlib.sha256(content_str.encode()).hexdigest()[:32]
    
    def get(self, messages: List[Dict], is_continuation: bool = False) -> Optional[str]:
        """Cache'den response al"""
        key = self._generate_key(messages, is_continuation)
        
        # TTL kontrolü
        if key in self.cache:
            entry = self.cache[key]
            if datetime.now() - entry.timestamp < self.ttl:
                entry.hit_count += 1
                self.stats["hits"] += 1
                logging.info(f"Cache HIT: {key[:8]}... (hit #{entry.hit_count})")
                return entry.content
            else:
                # TTL geçti, sil
                del self.cache[key]
                self.stats["evictions"] += 1
                logging.info(f"Cache EVICTED (TTL): {key[:8]}...")
        
        self.stats["misses"] += 1
        logging.info(f"Cache MISS: {key[:8]}...")
        return None
    
    def put(self, messages: List[Dict], response: str, is_continuation: bool = False):
        """Cache'e response kaydet"""
        key = self._generate_key(messages, is_continuation)
        
        # Cache boyut kontrolü
        if len(self.cache) >= self.max_size:
            self._evict_lru()
        
        # Yeni entry ekle
        entry = CacheEntry(
            content=response,
            timestamp=datetime.now(),
            size=len(response.encode('utf-8'))
        )
        
        self.cache[key] = entry
        self.stats["total_saved_bytes"] += entry.size
        logging.info(f"Cache PUT: {key[:8]}... ({entry.size} bytes)")
    
    def _evict_lru(self):
        """En az kullanılan (LRU) entry'yi sil"""
        if not self.cache:
            return
        
        # En eski ve en az hit olanı bul
        lru_key = min(
            self.cache.keys(),
            key=lambda k: (self.cache[k].timestamp, self.cache[k].hit_count)
        )
        
        del self.cache[lru_key]
        self.stats["evictions"] += 1
        logging.info(f"Cache EVICTED (LRU): {lru_key[:8]}...")
    
    def clear(self):
        """Cache'i tamamen temizle"""
        self.cache.clear()
        logging.info("Cache cleared")
    
    def get_stats(self) -> Dict[str, Any]:
        """Cache istatistiklerini döndür"""
        total_requests = self.stats["hits"] + self.stats["misses"]
        hit_rate = (self.stats["hits"] / total_requests * 100) if total_requests > 0 else 0
        
        return {
            **self.stats,
            "cache_size": len(self.cache),
            "hit_rate_percent": round(hit_rate, 2),
            "total_requests": total_requests
        }
    
    def get_hot_keys(self) -> List[str]:
        """En çok kullanılan cache key'leri döndür"""
        return sorted(
            self.cache.keys(),
            key=lambda k: self.cache[k].hit_count,
            reverse=True
        )[:5]

class SmartCache:
    """Akıllı cache - pattern learning"""
    
    def __init__(self):
        self.pattern_cache = {}  # Pattern bazlı cache
        self.user_patterns = {}  # Kullanıcı pattern'leri
        
    def learn_pattern(self, messages: List[Dict], response: str):
        """Kullanıcı pattern'lerini öğren"""
        if len(messages) >= 2 and messages[-1]["role"] == "user":
            user_input = messages[-1]["content"]
            
            # Basit pattern detection
            if len(user_input) < 50:  # Kısa komutlar
                pattern_type = "short_command"
            elif user_input.startswith(("Create", "Write", "Make")):
                pattern_type = "creation_command"
            elif user_input.startswith(("Fix", "Debug", "Help")):
                pattern_type = "fix_command"
            else:
                pattern_type = "general"
            
            if pattern_type not in self.user_patterns:
                self.user_patterns[pattern_type] = []
            
            self.user_patterns[pattern_type].append({
                "input": user_input,
                "response": response[:100],  # İlk 100 karakter
                "timestamp": time.time()
            })
            
            # Pattern cache'i güncelle
            if len(self.user_patterns[pattern_type]) > 3:
                self.pattern_cache[pattern_type] = self.user_patterns[pattern_type][-3:]
    
    def get_pattern_suggestion(self, messages: List[Dict]) -> Optional[str]:
        """Pattern bazlı öneri döndür"""
        if len(messages) >= 2 and messages[-1]["role"] == "user":
            user_input = messages[-1]["content"]
            
            # Pattern detection
            if len(user_input) < 50:
                pattern_type = "short_command"
            elif user_input.startswith(("Create", "Write", "Make")):
                pattern_type = "creation_command"
            elif user_input.startswith(("Fix", "Debug", "Help")):
                pattern_type = "fix_command"
            else:
                return None
            
            # Pattern cache'den öneri al
            if pattern_type in self.pattern_cache:
                recent_patterns = self.pattern_cache[pattern_type]
                if recent_patterns:
                    # En son pattern'i döndür
                    return recent_patterns[-1]["response"]
        
        return None
