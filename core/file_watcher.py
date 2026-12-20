"""
Real-time File System Watcher for Vato AI Agent
Dosya değişikliklerini gerçek zamanlı olarak izler
"""
import os
import time
from typing import Dict, Optional, Any, cast
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

# Watchdog kontrolü
try:
    from watchdog.observers import Observer as _WatchdogObserver
    from watchdog.events import FileSystemEventHandler as _WatchdogFileSystemEventHandler
    WATCHDOG_AVAILABLE = True
except ImportError:
    WATCHDOG_AVAILABLE = False
    _WatchdogObserver = None
    _WatchdogFileSystemEventHandler = None
    # Watchdog opsiyonel - sessizce devam et

WatchdogObserver = cast(Any, _WatchdogObserver)
WatchdogFileSystemEventHandler = cast(Any, _WatchdogFileSystemEventHandler or object)


def _normalize_watch_path(file_path: str | bytes | None) -> str:
    if isinstance(file_path, bytes):
        return os.fsdecode(file_path)
    if isinstance(file_path, str):
        return file_path
    return ""


def _basename_or_empty(file_path: Optional[str]) -> str:
    return os.path.basename(file_path) if isinstance(file_path, str) and file_path else ""

@dataclass
class FileChangeEvent:
    event_type: str  # "created", "modified", "deleted", "moved"
    file_path: str
    is_directory: bool
    timestamp: datetime
    old_path: Optional[str] = None  # Moved events için

if WATCHDOG_AVAILABLE:
    class RealTimeFileWatcher(WatchdogFileSystemEventHandler):
        def __init__(self, root_path: str, callback: Callable[[FileChangeEvent], None]):
            self.root_path = os.path.abspath(root_path)
            self.callback = callback
            if WatchdogObserver is None:
                raise RuntimeError("watchdog observer unavailable")
            self.observer = WatchdogObserver()
            self.is_watching = False
            
            # Debounce için — adaptive delay
            self.recent_events: Dict[str, float] = {}
            try:
                from core.adaptive_config import adaptive_get
                delay = adaptive_get('debounce_delay')
                self.debounce_delay = float(delay) if isinstance(delay, (int, float)) else 0.5
            except Exception:
                self.debounce_delay = 0.5  # 500ms fallback
            
        def start_watching(self):
            """İzlemeyi başlatır"""
            if not self.is_watching:
                self.observer.schedule(self, self.root_path, recursive=True)
                self.observer.start()
                self.is_watching = True
                print(f"📁 Real-time file watching started for: {self.root_path}")
        
        def stop_watching(self):
            """İzlemeyi durdurur"""
            if self.is_watching:
                self.observer.stop()
                self.observer.join()
                self.is_watching = False
                print("📁 Real-time file watching stopped")
        
        def _should_ignore_event(self, file_path: str) -> bool:
            """Göz ardı edilecek dosyalar"""
            ignore_patterns = [
                '__pycache__',
                '.git',
                '.vscode',
                'node_modules',
                '.venv',
                '*.pyc',
                '*.tmp',
                '.DS_Store',
                'Thumbs.db'
            ]
            
            file_path = os.path.abspath(file_path)
            
            for pattern in ignore_patterns:
                if pattern in file_path:
                    return True
            
            # Hidden dosyaları göz ardı et
            if os.path.basename(file_path).startswith('.'):
                return True
            
            return False
        
        def _debounce_event(self, file_path: str) -> bool:
            """Event'leri debounce eder"""
            now = time.time()
            
            if file_path in self.recent_events:
                if now - self.recent_events[file_path] < self.debounce_delay:
                    return False
            
            self.recent_events[file_path] = now
            
            # Eski kayıtları temizle
            old_events = [path for path, timestamp in self.recent_events.items() 
                         if now - timestamp > 5.0]
            for old_path in old_events:
                del self.recent_events[old_path]
            
            return True
        
        def on_created(self, event):
            """Dosya/klasör oluşturulduğunda"""
            src_path = _normalize_watch_path(getattr(event, 'src_path', None))
            if not src_path or self._should_ignore_event(src_path):
                return
            
            if not self._debounce_event(src_path):
                return
            
            change_event = FileChangeEvent(
                event_type="created",
                file_path=src_path,
                is_directory=event.is_directory,
                timestamp=datetime.now()
            )
            
            self.callback(change_event)
        
        def on_modified(self, event):
            """Dosya/klasör değiştirildiğinde"""
            src_path = _normalize_watch_path(getattr(event, 'src_path', None))
            if not src_path or self._should_ignore_event(src_path):
                return
            
            # Sadece dosyaları izle, klasör değişikliklerini değil
            if event.is_directory:
                return
            
            if not self._debounce_event(src_path):
                return
            
            change_event = FileChangeEvent(
                event_type="modified",
                file_path=src_path,
                is_directory=event.is_directory,
                timestamp=datetime.now()
            )
            
            self.callback(change_event)
        
        def on_deleted(self, event):
            """Dosya/klasör silindiğinde"""
            src_path = _normalize_watch_path(getattr(event, 'src_path', None))
            if not src_path or self._should_ignore_event(src_path):
                return
            
            if not self._debounce_event(src_path):
                return
            
            change_event = FileChangeEvent(
                event_type="deleted",
                file_path=src_path,
                is_directory=event.is_directory,
                timestamp=datetime.now()
            )
            
            self.callback(change_event)
        
        def on_moved(self, event):
            """Dosya/klasör taşındığında"""
            src_path = _normalize_watch_path(getattr(event, 'src_path', None))
            dest_path = _normalize_watch_path(getattr(event, 'dest_path', None))
            if not src_path or not dest_path or self._should_ignore_event(src_path) or self._should_ignore_event(dest_path):
                return
            
            if not self._debounce_event(dest_path):
                return
            
            change_event = FileChangeEvent(
                event_type="moved",
                file_path=dest_path,
                is_directory=event.is_directory,
                timestamp=datetime.now(),
                old_path=src_path
            )
            
            self.callback(change_event)

class _WatchdogFileChangeManager:
    def __init__(self, root_path: str, sidebar_callback: Optional[Callable[..., Any]] = None, editor_callback: Optional[Callable[..., Any]] = None):
        self.root_path = root_path
        self.sidebar_callback = sidebar_callback
        self.editor_callback = editor_callback
        self.watcher = None
        
        if WATCHDOG_AVAILABLE:
            self.watcher = RealTimeFileWatcher(root_path, self.handle_file_change)
        
        # Open dosyaları takip et
        self.open_files: Dict[str, str] = {}  # file_path -> content
        
        # Auto-reload ayarları
        self.auto_reload = True
        self.show_notifications = True
        
    def start(self):
        """İzlemeyi başlatır"""
        if self.watcher:
            self.watcher.start_watching()
        else:
            pass  # Watchdog yoksa sessizce devam et
    
    def stop(self):
        """İzlemeyi durdurur"""
        if self.watcher:
            self.watcher.stop_watching()
    
    def handle_file_change(self, event: FileChangeEvent):
        """Dosya değişikliğini işler"""
        try:
            if event.event_type == "created":
                self._handle_created(event)
            elif event.event_type == "modified":
                self._handle_modified(event)
            elif event.event_type == "deleted":
                self._handle_deleted(event)
            elif event.event_type == "moved":
                self._handle_moved(event)
        
        except Exception as e:
            print(f"File change handling error: {e}")
    
    def _handle_created(self, event: FileChangeEvent):
        """Yeni dosya/klasör oluşturulduğunda"""
        if event.is_directory:
            print(f"📁 New folder: {_basename_or_empty(event.file_path)}")
        else:
            print(f"📄 New file: {_basename_or_empty(event.file_path)}")
        
        # Sidebar'ı güncelle
        if self.sidebar_callback:
            self.sidebar_callback("refresh")
        
        # Bildirim göster
        if self.show_notifications:
            self._show_notification(f"Created: {_basename_or_empty(event.file_path)}")
    
    def _handle_modified(self, event: FileChangeEvent):
        """Dosya değiştirildiğinde"""
        if event.file_path in self.open_files:
            # Açık olan dosya değişti
            old_content = self.open_files[event.file_path]
            
            try:
                with open(event.file_path, encoding='utf-8') as f:
                    new_content = f.read()
                
                if old_content != new_content:
                    self.open_files[event.file_path] = new_content
                    
                    if self.auto_reload and self.editor_callback:
                        # Editörü güncelle
                        self.editor_callback("reload_file", event.file_path, new_content)
                        print(f"🔄 Auto-reloaded: {_basename_or_empty(event.file_path)}")
                    
                    if self.show_notifications:
                        self._show_notification(f"Modified: {_basename_or_empty(event.file_path)}")
            
            except Exception as e:
                print(f"Error reading modified file: {e}")
    
    def _handle_deleted(self, event: FileChangeEvent):
        """Dosya/klasör silindiğinde"""
        if event.is_directory:
            print(f"🗑️ Folder deleted: {_basename_or_empty(event.file_path)}")
        else:
            print(f"🗑️ File deleted: {_basename_or_empty(event.file_path)}")
        
        # Open dosyalarından kaldır
        if event.is_directory:
            deleted_prefix = event.file_path.rstrip(os.sep) + os.sep
            deleted_open_files = [
                tracked_path
                for tracked_path in list(self.open_files)
                if tracked_path == event.file_path or tracked_path.startswith(deleted_prefix)
            ]
            for tracked_path in deleted_open_files:
                del self.open_files[tracked_path]
        elif event.file_path in self.open_files:
            del self.open_files[event.file_path]
        
        # Sidebar'ı güncelle
        if self.sidebar_callback:
            self.sidebar_callback("refresh")

        if self.editor_callback:
            if event.is_directory:
                self.editor_callback("deleted_directory", event.file_path, None)
            else:
                self.editor_callback("deleted", event.file_path, None)
        
        # Bildirim göster
        if self.show_notifications:
            self._show_notification(f"Deleted: {_basename_or_empty(event.file_path)}")
    
    def _handle_moved(self, event: FileChangeEvent):
        """Dosya/klasör taşındığında"""
        if event.is_directory:
            print(f"➡️ Folder moved: {_basename_or_empty(event.old_path)} → {_basename_or_empty(event.file_path)}")
        else:
            print(f"➡️ File moved: {_basename_or_empty(event.old_path)} → {_basename_or_empty(event.file_path)}")
        
        # Open dosyaları güncelle
        if event.is_directory and event.old_path:
            old_prefix = event.old_path.rstrip(os.sep) + os.sep
            new_prefix = event.file_path.rstrip(os.sep) + os.sep
            moved_open_files = []
            for tracked_path, content in list(self.open_files.items()):
                if tracked_path == event.old_path:
                    moved_open_files.append((tracked_path, event.file_path, content))
                elif tracked_path.startswith(old_prefix):
                    moved_open_files.append((tracked_path, new_prefix + tracked_path[len(old_prefix):], content))
            for old_tracked_path, new_tracked_path, content in moved_open_files:
                del self.open_files[old_tracked_path]
                self.open_files[new_tracked_path] = content
        elif event.old_path in self.open_files:
            content = self.open_files[event.old_path]
            del self.open_files[event.old_path]
            self.open_files[event.file_path] = content
        
        # Sidebar'ı güncelle
        if self.sidebar_callback:
            self.sidebar_callback("refresh")

        if self.editor_callback and event.old_path:
            self.editor_callback("moved", event.file_path, event.old_path)
        
        # Bildirim göster
        if self.show_notifications:
            self._show_notification(f"Moved: {_basename_or_empty(event.old_path)} → {_basename_or_empty(event.file_path)}")
    
    def register_open_file(self, file_path: str, content: str):
        """Açık dosyayı kaydeder"""
        self.open_files[file_path] = content
    
    def unregister_open_file(self, file_path: str):
        """Açık dosyayı kaldırır"""
        if file_path in self.open_files:
            del self.open_files[file_path]
    
    def _show_notification(self, message: str):
        """Bildirim gösterir"""
        timestamp = datetime.now().strftime("%H:%M:%S")
        print(f"[{timestamp}] FILE: {message}")
    
    def set_auto_reload(self, enabled: bool):
        """Auto-reload ayarını değiştirir"""
        self.auto_reload = enabled
        status = "enabled" if enabled else "disabled"
        print(f"Auto-reload {status}")
    
    def set_show_notifications(self, enabled: bool):
        """Bildirim ayarını değiştirir"""
        self.show_notifications = enabled
        status = "enabled" if enabled else "disabled"
        print(f"Notifications {status}")

class _NoopFileChangeManager:
    def __init__(self, *args, **kwargs):
        pass  # Watchdog opsiyonel - sessizce devam et

    def start(self):
        pass

    def stop(self):
        pass

    def register_open_file(self, *args):
        pass

    def unregister_open_file(self, *args):
        pass

    def set_auto_reload(self, *args):
        pass

    def set_show_notifications(self, *args):
        pass


# Watchdog yoksa dummy sınıfı export et, varsa gerçek implementasyonu export et
FileChangeManager = _WatchdogFileChangeManager if WATCHDOG_AVAILABLE else _NoopFileChangeManager
