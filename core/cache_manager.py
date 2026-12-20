"""
Cache Manager - File indexes'ini cache'ler, tekrar parse'i önler
Production-level performance için kritik
"""
import json
import os
import hashlib
from typing import Dict, Optional, Any
from pathlib import Path
from datetime import datetime

class CacheManager:
    """
    AST index'lerini dosyaya cache'ler
    Dosya değişmezse, cache'den yükler (tekrar parse yok)
    """
    
    def __init__(self, cache_dir: str = ".cache"):
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(exist_ok=True)
        self.cache_file = self.cache_dir / "ast_indices.json"
        self.index_cache: Dict[str, Dict] = {}
        self.load_cache()
    
    def _get_cache_key(self, file_path: str) -> str:
        """File path'ten cache key oluştur"""
        return hashlib.md5(file_path.encode()).hexdigest()
    
    def save_index(self, file_index: Any) -> None:
        """
        FileIndex nesnesini cache'e kaydet
        
        Args:
            file_index: FileIndex object
        """
        try:
            cache_key = self._get_cache_key(file_index.file_path)
            
            # Index nesnesini dict'e çevir
            index_dict = file_index.to_dict()
            
            # Metadata ekle
            cache_entry = {
                "timestamp": datetime.now().isoformat(),
                "file_path": file_index.file_path,
                "file_hash": file_index.file_hash,
                "index": index_dict
            }
            
            self.index_cache[cache_key] = cache_entry
            self._write_cache()
            
        except Exception:
            # Cache hatasında sessiz fail - işlemler devam etsin
            pass
    
    def get_index(self, file_path: str, current_hash: str) -> Optional[Dict]:
        """
        Cache'den index çek (eğer hash eşleşirse)
        
        Args:
            file_path: Dosya yolu
            current_hash: Dosyanın MD5 hash'i (güncel)
            
        Returns:
            Index dict veya None (cache hit/miss)
        """
        try:
            cache_key = self._get_cache_key(file_path)
            
            if cache_key not in self.index_cache:
                return None
            
            cache_entry = self.index_cache[cache_key]
            cached_hash = cache_entry.get("file_hash")
            
            # Hash eşleşirse cache'den döndür
            if cached_hash == current_hash:
                return cache_entry.get("index")
            
            # Hash eşleşmezse cache'i sil (outdated)
            del self.index_cache[cache_key]
            self._write_cache()
            return None
            
        except Exception:
            return None
    
    def invalidate_key(self, file_path: str) -> None:
        """Belirli bir dosyainın cache'ini sil"""
        try:
            cache_key = self._get_cache_key(file_path)
            self.index_cache.pop(cache_key, None)
            self._write_cache()
        except Exception:
            pass
    
    def clear_all(self) -> None:
        """Tüm cache'i sil"""
        try:
            self.index_cache.clear()
            self._write_cache()
        except Exception:
            pass
    
    def get_stats(self) -> Dict[str, Any]:
        """Cache istatistiklerini döndür"""
        return {
            "total_cached_files": len(self.index_cache),
            "cache_size_bytes": os.path.getsize(self.cache_file) if self.cache_file.exists() else 0,
            "cache_file": str(self.cache_file)
        }
    
    def _write_cache(self) -> None:
        """Cache'i diske yaz"""
        try:
            with open(self.cache_file, "w") as f:
                json.dump(self.index_cache, f, indent=2)
        except Exception:
            pass
    
    def load_cache(self) -> None:
        """Cache'i diskten yükle"""
        try:
            if self.cache_file.exists():
                with open(self.cache_file) as f:
                    self.index_cache = json.load(f)
            else:
                self.index_cache = {}
        except Exception:
            self.index_cache = {}

# Global instance
_cache_manager = None

def get_cache_manager(cache_dir: str = ".cache") -> CacheManager:
    """Get or create global cache manager"""
    global _cache_manager
    if _cache_manager is None:
        _cache_manager = CacheManager(cache_dir)
    return _cache_manager
