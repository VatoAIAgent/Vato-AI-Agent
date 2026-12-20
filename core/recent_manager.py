"""
Recent Files and Folders Management for Vato AI Agent
Son açılan dosya ve klasörleri yönetir
"""
import json
import os
import logging
from typing import List
from dataclasses import dataclass
from datetime import datetime
from core.settings_manager import get_app_dir

@dataclass
class RecentItem:
    path: str
    name: str
    type: str  # "file" or "folder"
    last_opened: str
    size: int = 0

class RecentManager:
    def __init__(self, max_items: int = 20):
        self.max_items = max_items
        self.recent_file = os.path.join(get_app_dir(), "recent_items.json")
        self.recent_items: List[RecentItem] = []
        self.load_recent()
    
    def add_recent(self, path: str, item_type: str = "file"):
        """Son açılan öğeyi ekler"""
        if not path or not os.path.exists(path):
            return
        
        # Öğe zaten varsa güncelle. Windows'ta path karşılaştırması
        # case-insensitive olmalı; aksi halde "C:\..." ve "c:\..."
        # ayrı kayıtlar olarak listeye girer.
        norm_path = os.path.normcase(os.path.normpath(path))
        self.recent_items = [
            item for item in self.recent_items
            if os.path.normcase(os.path.normpath(item.path)) != norm_path
        ]
        
        # Yeni öğeyi ekle
        name = os.path.basename(os.path.normpath(path))
        size = 0
        if item_type == "file" and os.path.isfile(path):
            try:
                size = os.path.getsize(path)
            except Exception as e:
                logging.debug(f"File size check ignored: {e}")
        
        new_item = RecentItem(
            path=path,
            name=name,
            type=item_type,
            last_opened=datetime.now().isoformat(),
            size=size
        )
        
        self.recent_items.insert(0, new_item)
        
        # Maksimum sayıyı koru
        if len(self.recent_items) > self.max_items:
            self.recent_items = self.recent_items[:self.max_items]
        
        self.save_recent()
    
    def get_recent_files(self) -> List[RecentItem]:
        """Son açılan dosyaları döndürür"""
        return [item for item in self.recent_items if item.type == "file"]
    
    def get_recent_folders(self) -> List[RecentItem]:
        """Son açılan klasörleri döndürür"""
        return [item for item in self.recent_items if item.type == "folder"]
    
    def get_all_recent(self) -> List[RecentItem]:
        """Tüm son açılanları döndürür"""
        return self.recent_items.copy()
    
    def remove_recent(self, path: str) -> bool:
        """Son açılanı kaldırır"""
        original_count = len(self.recent_items)
        norm_path = os.path.normcase(os.path.normpath(path))
        self.recent_items = [
            item for item in self.recent_items
            if os.path.normcase(os.path.normpath(item.path)) != norm_path
        ]
        removed = len(self.recent_items) < original_count
        if removed:
            self.save_recent()
        return removed
    
    def clear_all(self):
        """Tüm son açılanları temizler"""
        self.recent_items.clear()
        self.save_recent()
    
    def cleanup_missing(self):
        """Var olmayan dosya/klasörleri temizler"""
        original_count = len(self.recent_items)
        self.recent_items = [item for item in self.recent_items if os.path.exists(item.path)]
        cleaned = len(self.recent_items) < original_count
        if cleaned:
            self.save_recent()
        return cleaned
    
    def save_recent(self):
        """Son açılanları kaydeder"""
        try:
            data = []
            for item in self.recent_items:
                data.append({
                    'path': item.path,
                    'name': item.name,
                    'type': item.type,
                    'last_opened': item.last_opened,
                    'size': item.size
                })
            
            with open(self.recent_file, 'w', encoding='utf-8') as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
        except Exception as e:
            print(f"Recent kaydetme hatası: {e}")
    
    def load_recent(self):
        """Son açılanları yükler"""
        if not os.path.exists(self.recent_file):
            return
        
        try:
            with open(self.recent_file, encoding='utf-8') as f:
                data = json.load(f)
            
            self.recent_items.clear()
            for item_data in data:
                item = RecentItem(
                    path=item_data['path'],
                    name=item_data['name'],
                    type=item_data['type'],
                    last_opened=item_data['last_opened'],
                    size=item_data.get('size', 0)
                )
                self.recent_items.append(item)
            
            # Var olmayanları temizle
            self.cleanup_missing()
            
        except Exception as e:
            print(f"Recent yükleme hatası: {e}")
    
    def format_size(self, size_bytes: int) -> str:
        """Dosya boyutunu formatlar"""
        if size_bytes == 0:
            return ""
        size_value = float(size_bytes)
        
        for unit in ['B', 'KB', 'MB', 'GB']:
            if size_value < 1024:
                return f" ({size_value:.1f} {unit})"
            size_value /= 1024
        return f" ({size_value:.1f} TB)"
    
    def format_last_opened(self, last_opened: str) -> str:
        """Son açılma zamanını formatlar"""
        try:
            dt = datetime.fromisoformat(last_opened)
            now = datetime.now()
            diff = now - dt
            
            if diff.days > 0:
                return f"{diff.days} day{'s' if diff.days > 1 else ''} ago"
            elif diff.seconds > 3600:
                hours = diff.seconds // 3600
                return f"{hours} hour{'s' if hours > 1 else ''} ago"
            elif diff.seconds > 60:
                minutes = diff.seconds // 60
                return f"{minutes} minute{'s' if minutes > 1 else ''} ago"
            else:
                return "Just now"
        except Exception:
            return "Unknown"
