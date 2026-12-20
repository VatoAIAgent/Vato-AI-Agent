"""
Session Controller - Chat session ve history yönetimi
Session oluştur, kaydet, yükle, geçmiş yönet
"""

import json
import os
from datetime import datetime
from typing import Any, Optional
from .base_controller import BaseController
from core.settings_manager import get_app_dir


class SessionController(BaseController):
    """
    Chat Session yönetimi
    - Session creation & management
    - Chat history saving/loading
    - Session persistence
    - Multi-session support
    """
    
    SESSION_DIR = os.path.join(get_app_dir(), "sessions")
    
    def __init__(self, main_window):
        """Initialize session controller"""
        super().__init__(main_window)
        self._ensure_session_dir()
        self.current_session_id: Optional[str] = None
        self.current_session_data: dict[str, Any] = {}
    
    # ============================================================================
    # SESSION DIRECTORY MANAGEMENT
    # ============================================================================
    
    def _ensure_session_dir(self):
        """Session directory'sini oluştur (yoksa)"""
        try:
            os.makedirs(self.SESSION_DIR, exist_ok=True)
        except Exception as e:
            self.show_message(f"Session dir error: {e}", "error")
    
    def get_session_file_path(self, session_id: str) -> str:
        """Session dosyasının tam path'ini getir"""
        return os.path.join(self.SESSION_DIR, f"{session_id}.json")
    
    # ============================================================================
    # SESSION LIFECYCLE
    # ============================================================================
    
    def create_new_session(self, title: Optional[str] = None) -> Optional[str]:
        """Yeni session oluştur"""
        try:
            session_id = datetime.now().strftime("%Y%m%d_%H%M%S")
            
            session_data = {
                "id": session_id,
                "title": title or f"Chat {session_id}",
                "created_at": datetime.now().isoformat(),
                "updated_at": datetime.now().isoformat(),
                "provider": self.get_setting("active_provider", "openai"),
                "model": self.get_setting("current_model", ""),
                "messages": [],
                "metadata": {
                    "message_count": 0,
                    "token_count": 0,
                    "tags": []
                }
            }
            
            self.current_session_id = session_id
            self.current_session_data = session_data
            
            # Save immediately
            self.save_session(session_id, session_data)
            self.show_message(f"New session created: {title or session_id}")
            
            return session_id
        except Exception as e:
            self.show_message(f"Create session error: {e}", "error")
            return None
    
    def load_session(self, session_id: str) -> Optional[dict[str, Any]]:
        """Var olan session'ı yükle"""
        try:
            file_path = self.get_session_file_path(session_id)
            
            if not os.path.exists(file_path):
                self.show_message(f"Session not found: {session_id}", "error")
                return None
            
            with open(file_path, encoding='utf-8') as f:
                session_data = json.load(f)
            
            self.current_session_id = session_id
            self.current_session_data = session_data
            
            self.show_message(f"Session loaded: {session_data.get('title', session_id)}")
            return session_data
        except Exception as e:
            self.show_message(f"Load session error: {e}", "error")
            return None

    def save_session(self, session_id: str, session_data: dict[str, Any]) -> bool:
        """Session'ı kaydet"""
        try:
            file_path = self.get_session_file_path(session_id)
            
            session_data["updated_at"] = datetime.now().isoformat()
            
            with open(file_path, 'w', encoding='utf-8') as f:
                json.dump(session_data, f, indent=2, ensure_ascii=False)
            
            self.show_message(f"Session saved: {session_data.get('title', session_id)}")
            return True
        except Exception as e:
            self.show_message(f"Save session error: {e}", "error")
            return False
    
    def delete_session(self, session_id: str) -> bool:
        """Session'ı sil"""
        try:
            file_path = self.get_session_file_path(session_id)
            
            if os.path.exists(file_path):
                os.remove(file_path)
                
                if self.current_session_id == session_id:
                    self.current_session_id = None
                    self.current_session_data = {}
                
                self.show_message(f"Session deleted: {session_id}")
                return True
            
            return False
        except Exception as e:
            self.show_message(f"Delete session error: {e}", "error")
            return False
    
    # ============================================================================
    # MESSAGE MANAGEMENT
    # ============================================================================
    
    def add_message_to_session(self, role: str, content: str, tokens: int = 0) -> bool:
        """Session'a yeni mesaj ekle"""
        try:
            if not self.current_session_id:
                created_session_id = self.create_new_session()
                if created_session_id is None:
                    return False
            
            message = {
                "role": role,  # "user" or "assistant"
                "content": content,
                "timestamp": datetime.now().isoformat(),
                "tokens": tokens
            }
            
            self.current_session_data["messages"].append(message)
            
            # Update metadata
            self.current_session_data["metadata"]["message_count"] = len(self.current_session_data["messages"])
            self.current_session_data["metadata"]["token_count"] += tokens
            
            # Auto-save
            session_id = self.current_session_id
            if session_id is None:
                return False
            self.save_session(session_id, self.current_session_data)
            
            return True
        except Exception as e:
            self.show_message(f"Add message error: {e}", "error")
            return False
    
    def get_session_messages(self, session_id: Optional[str] = None) -> list:
        """Session'ın mesajlarını getir"""
        try:
            if session_id is None:
                session_id = self.current_session_id
            
            if not session_id:
                return []
            
            session = self.load_session(session_id)
            return session.get("messages", []) if session else []
        except Exception as e:
            self.show_message(f"Get messages error: {e}", "error")
            return []
    
    def clear_session_messages(self, session_id: Optional[str] = None) -> bool:
        """Session'ın tüm mesajlarını sil"""
        try:
            if session_id is None:
                session_id = self.current_session_id
            
            if not session_id:
                return False
            
            session = self.load_session(session_id)
            if session:
                session["messages"] = []
                session["metadata"]["message_count"] = 0
                session["metadata"]["token_count"] = 0
                self.save_session(session_id, session)
                self.show_message(f"Cleared messages in session: {session_id}")
                return True
            
            return False
        except Exception as e:
            self.show_message(f"Clear messages error: {e}", "error")
            return False
    
    # ============================================================================
    # SESSION LISTING & SEARCH
    # ============================================================================
    
    def list_all_sessions(self) -> list:
        """Tüm sessions'ları listele"""
        try:
            sessions = []
            
            if not os.path.exists(self.SESSION_DIR):
                return sessions
            
            for filename in os.listdir(self.SESSION_DIR):
                if filename.endswith(".json"):
                    file_path = os.path.join(self.SESSION_DIR, filename)
                    try:
                        with open(file_path, encoding='utf-8') as f:
                            session_data = json.load(f)
                        metadata = session_data.get("metadata", {})
                        tags = metadata.get("tags", []) if isinstance(metadata, dict) else []
                        if not isinstance(tags, list):
                            tags = []
                        sessions.append({
                            "id": session_data.get("id"),
                            "title": session_data.get("title"),
                            "created_at": session_data.get("created_at"),
                            "updated_at": session_data.get("updated_at"),
                            "message_count": metadata.get("message_count", 0) if isinstance(metadata, dict) else 0,
                            "tags": list(tags),
                        })
                    except Exception:
                        pass
            
            # Sort by updated_at (newest first)
            sessions.sort(key=lambda x: x.get("updated_at", ""), reverse=True)
            return sessions
        except Exception as e:
            self.show_message(f"List sessions error: {e}", "error")
            return []
    
    def search_sessions(self, query: str) -> list:
        """Sessions'ları başlığa göre ara"""
        try:
            all_sessions = self.list_all_sessions()
            query_lower = query.lower()
            
            return [s for s in all_sessions if query_lower in s.get("title", "").lower()]
        except Exception as e:
            self.show_message(f"Search error: {e}", "error")
            return []
    
    def get_recent_sessions(self, limit: int = 10) -> list:
        """Son kullanılan sessions'ları getir"""
        try:
            all_sessions = self.list_all_sessions()
            return all_sessions[:limit]
        except Exception as e:
            self.show_message(f"Recent sessions error: {e}", "error")
            return []
    
    # ============================================================================
    # SESSION METADATA
    # ============================================================================
    
    def add_session_tag(self, tag: str, session_id: Optional[str] = None) -> bool:
        """Session'a tag ekle"""
        try:
            if session_id is None:
                session_id = self.current_session_id
            
            if not session_id:
                return False
            
            session = self.load_session(session_id)
            if session:
                tags = session.get("metadata", {}).get("tags", [])
                if tag not in tags:
                    tags.append(tag)
                    session["metadata"]["tags"] = tags
                    self.save_session(session_id, session)
                return True
            
            return False
        except Exception as e:
            self.show_message(f"Add tag error: {e}", "error")
            return False
    
    def remove_session_tag(self, tag: str, session_id: Optional[str] = None) -> bool:
        """Session'dan tag sil"""
        try:
            if session_id is None:
                session_id = self.current_session_id
            
            if not session_id:
                return False
            
            session = self.load_session(session_id)
            if session:
                tags = session.get("metadata", {}).get("tags", [])
                if tag in tags:
                    tags.remove(tag)
                    session["metadata"]["tags"] = tags
                    self.save_session(session_id, session)
                return True
            
            return False
        except Exception as e:
            self.show_message(f"Remove tag error: {e}", "error")
            return False
    
    def get_sessions_by_tag(self, tag: str) -> list:
        """Belirtilen tag'e sahip sessions'ları getir"""
        try:
            all_sessions = self.list_all_sessions()
            return [s for s in all_sessions if tag in s.get("tags", [])]
        except Exception as e:
            self.show_message(f"Tag search error: {e}", "error")
            return []
    
    # ============================================================================
    # EXPORT & IMPORT
    # ============================================================================
    
    def export_session(self, session_id: str, export_path: str) -> bool:
        """Session'ı dış dosyaya export et"""
        try:
            session = self.load_session(session_id)
            if not session:
                return False
            
            with open(export_path, 'w', encoding='utf-8') as f:
                json.dump(session, f, indent=2, ensure_ascii=False)
            
            self.show_message(f"Session exported: {export_path}")
            return True
        except Exception as e:
            self.show_message(f"Export error: {e}", "error")
            return False
    
    def import_session(self, import_path: str) -> Optional[str]:
        """Dış dosyadan session'ı import et"""
        try:
            with open(import_path, encoding='utf-8') as f:
                session_data = json.load(f)
            
            # Create new session with imported data
            session_id = datetime.now().strftime("%Y%m%d_%H%M%S")
            session_data["id"] = session_id
            session_data["created_at"] = datetime.now().isoformat()
            
            self.save_session(session_id, session_data)
            self.show_message(f"Session imported: {session_id}")
            return session_id
        except Exception as e:
            self.show_message(f"Import error: {e}", "error")
            return None
    
    # ============================================================================
    # CLEANUP & MANAGEMENT
    # ============================================================================
    
    def cleanup_old_sessions(self, days: int = 30) -> int:
        """30+ günlük sessions'ları sil"""
        try:
            from datetime import timedelta
            
            cutoff_date = (datetime.now() - timedelta(days=days)).isoformat()
            deleted_count = 0
            
            sessions = self.list_all_sessions()
            for session in sessions:
                session_id = session.get("id")
                if session.get("updated_at", "") < cutoff_date and isinstance(session_id, str):
                    if self.delete_session(session_id):
                        deleted_count += 1
            
            self.show_message(f"Cleaned up {deleted_count} old sessions")
            return deleted_count
        except Exception as e:
            self.show_message(f"Cleanup error: {e}", "error")
            return 0
    
    def get_session_stats(self) -> dict:
        """Session istatistiklerini getir"""
        try:
            sessions = self.list_all_sessions()
            
            total_messages = sum(s.get("message_count", 0) for s in sessions)
            total_tokens = sum(s.get("metadata", {}).get("token_count", 0) for s in sessions)
            
            return {
                "total_sessions": len(sessions),
                "total_messages": total_messages,
                "total_tokens": total_tokens,
                "current_session": self.current_session_id,
                "oldest_session": sessions[-1].get("created_at") if sessions else None,
                "newest_session": sessions[0].get("created_at") if sessions else None
            }
        except Exception as e:
            self.show_message(f"Stats error: {e}", "error")
            return {}
    
    # ============================================================================
    # CURRENT SESSION HELPERS
    # ============================================================================
    
    def get_current_session_data(self) -> dict[str, Any]:
        """Şu anki session'ın verisini getir"""
        return self.current_session_data.copy() if self.current_session_data else {}
    
    def get_current_session_id(self) -> Optional[str]:
        """Şu anki session ID'sini getir"""
        return self.current_session_id
    
    def rename_session(self, new_title: str, session_id: Optional[str] = None) -> bool:
        """Session'ı yeniden adlandır"""
        try:
            if session_id is None:
                session_id = self.current_session_id
            
            if not session_id:
                return False
            
            session = self.load_session(session_id)
            if session:
                session["title"] = new_title
                self.save_session(session_id, session)
                self.show_message(f"Session renamed to: {new_title}")
                return True
            
            return False
        except Exception as e:
            self.show_message(f"Rename error: {e}", "error")
            return False
