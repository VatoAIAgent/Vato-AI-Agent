"""
Advanced Context Manager for Vato AI Agent
AI context'i akıllı yönetir ve token limitlerini optimize eder
"""
import json
import os
import threading
from typing import List, Dict, Optional, Tuple
from dataclasses import dataclass, asdict
from datetime import datetime, timedelta
import hashlib

from core.prompt_manager import PromptManager
from core.settings_manager import get_app_dir


def _safe_parse_datetime(value, default: Optional[datetime] = None) -> datetime:
    fallback = default or datetime.now()
    if isinstance(value, datetime):
        return value
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return fallback
        try:
            return datetime.fromisoformat(text)
        except ValueError:
            return fallback
    return fallback

@dataclass
class CodeContext:
    file_path: str
    content_hash: str
    last_modified: str
    size: int
    language: str
    imports: List[str]
    functions: List[str]
    classes: List[str]
    important_lines: List[int]  # Önemli satırlar (class, function başlangıçları)

@dataclass 
class ChatContext:
    role: str  # "user" or "assistant"
    content: str
    timestamp: str
    file_context: Optional[str] = None
    action_type: Optional[str] = None  # "edit", "create", "analyze"

class ContextManager:
    def __init__(self, max_context_size: int = 100000, max_history: int = 50, prompt_manager: Optional[PromptManager] = None):
        self.max_context_size = max_context_size
        self.max_history = max_history
        self.context_file = os.path.join(get_app_dir(), "ai_context.json")
        self.prompt_manager = prompt_manager or PromptManager()
        
        # Context depoları
        self.code_contexts: Dict[str, CodeContext] = {}
        self.chat_history: List[ChatContext] = []
        self.active_file: Optional[str] = None
        self.session_start = datetime.now()
        self._lock = threading.RLock()
        
        self.load_context()
    
    def update_file_context(self, file_path: str, content: str) -> CodeContext:
        """Dosya context'ini günceller"""
        content_hash = hashlib.md5(content.encode()).hexdigest()
        last_modified = datetime.now().isoformat()
        
        # Dil tespiti
        language = self._detect_language(file_path)
        
        # Parse et
        imports, functions, classes, important_lines = self._parse_code(content, language)
        
        context = CodeContext(
            file_path=file_path,
            content_hash=content_hash,
            last_modified=last_modified,
            size=len(content),
            language=language,
            imports=imports,
            functions=functions,
            classes=classes,
            important_lines=important_lines
        )
        
        with self._lock:
            self.code_contexts[file_path] = context
            self.active_file = file_path
            self.save_context()
        
        return context
    
    def add_chat_message(self, role: str, content: str, action_type: Optional[str] = None):
        """Chat mesajı ekler"""
        with self._lock:
            message = ChatContext(
                role=role,
                content=content,
                timestamp=datetime.now().isoformat(),
                file_context=self.active_file,
                action_type=action_type
            )
            
            self.chat_history.append(message)
            
            # History'i temizle
            if len(self.chat_history) > self.max_history:
                self.chat_history = self.chat_history[-self.max_history:]
            
            self.save_context()
    
    def get_optimized_prompt(self, user_request: str, is_continuation: bool = False) -> str:
        """Optimize edilmiş prompt döndürür - devam durumları için özel optimizasyon"""
        with self._lock:
            prompt_parts = []
            
            # Snapshot mutable state while holding the lock
            _code_contexts = dict(self.code_contexts)
            _active_file = self.active_file
            _chat_history = list(self.chat_history)
        
            # 1. System prompt (prompt_manager'dan al - devam durumunda da)
            if is_continuation:
                # 🆕 prompt_manager'dan continuation promptunu al
                try:
                    continuation_prompt = self.prompt_manager.render_runtime_prompt("continuation_execution", context="")
                    if continuation_prompt:
                        base_prompt = continuation_prompt
                    else:
                        base_prompt = "Continue from where you left off. Review the previous conversation and complete the missing code."
                except Exception:
                    base_prompt = "Continue from where you left off. Review the previous conversation and complete the missing code."
                
                # 🆕 Context bilgilerini ekle (dosyalar ve tools)
                files_summary = []
                if _code_contexts:
                    for fp, ctx in list(_code_contexts.items())[:10]:
                        files_summary.append(f"- {fp} ({ctx.language}, {ctx.size} chars)")
                
                system_prompt = f"""{base_prompt}

CURRENT PROJECT FILES:
{chr(10).join(files_summary) if files_summary else "No files in context"}

ACTIVE FILE: {_active_file or "None"}

IMPORTANT: You can use READ_FILE to check file contents if you don't remember where you left off."""
            else:
                system_prompt = self._get_system_prompt()
            prompt_parts.append(system_prompt)
            
            # 2. Aktif dosya context'i (devam durumunda gönderme)
            if not is_continuation and _active_file and _active_file in _code_contexts:
                file_context = _code_contexts[_active_file]
                context_text = self._format_file_context(file_context)
                prompt_parts.append(context_text)
            
            # 3. Önemli history (devam durumunda son 8 mesaj, normalde son 10)
            history_limit = 8 if is_continuation else 10
            recent_history = _chat_history[-history_limit:]
            if recent_history:
                history_text = self._format_chat_history(recent_history, is_continuation)
                prompt_parts.append(history_text)
        
            # 4. Mevcut request
            prompt_parts.append(f"CURRENT REQUEST: {user_request}")
            
            # 5. Talimatlar (devam durumunda basitleştirilmiş)
            if is_continuation:
                instructions = "Send only what is missing. Watch the token limit. Continue across responses if needed; complete tasks before emitting <ALL_TASKS_COMPLETED>."
            else:
                instructions = self._get_instructions()
            prompt_parts.append(instructions)
            
            # 🚀 Dynamic Token Budgeting - context zaten küçük olduğu için sabit limit kullanma
            # Continuation context'i zaten minimal olduğu için tam limit kullanabiliriz
            if is_continuation:
                # Context zaten küçük, full token limit kullan
                max_size = self.max_context_size
            else:
                # Normal durum için full limit
                max_size = self.max_context_size
                
            full_prompt = "\n\n".join(prompt_parts)
            if len(full_prompt) > max_size:
                full_prompt = self._truncate_prompt(full_prompt, max_size)
            
            return full_prompt
    
    def _detect_language(self, file_path: str) -> str:
        """Dosya dilini tespit eder"""
        ext = os.path.splitext(file_path)[1].lower()
        language_map = {
            '.py': 'python',
            '.js': 'javascript',
            '.ts': 'typescript',
            '.html': 'html',
            '.css': 'css',
            '.java': 'java',
            '.cpp': 'cpp',
            '.c': 'c',
            '.go': 'go',
            '.rs': 'rust'
        }
        return language_map.get(ext, 'text')
    
    def _parse_code(self, content: str, language: str) -> Tuple[List[str], List[str], List[str], List[int]]:
        """Kodu parse eder"""
        imports = []
        functions = []
        classes = []
        important_lines = []
        
        lines = content.split('\n')
        
        if language == 'python':
            for i, line in enumerate(lines, 1):
                line = line.strip()
                
                # Import'lar
                if line.startswith(('import ', 'from ')):
                    imports.append(line)
                
                # Fonksiyonlar
                elif line.startswith('def ') and ':' in line:
                    func_name = line.split('(')[0].replace('def ', '').strip()
                    functions.append(func_name)
                    important_lines.append(i)
                
                # Sınıflar
                elif line.startswith('class ') and ':' in line:
                    class_name = line.split('(')[0].replace('class ', '').strip()
                    classes.append(class_name)
                    important_lines.append(i)
        
        # Diğer diller için benzer parse logic'i eklenebilir
        
        return imports, functions, classes, important_lines
    
    def _format_file_context(self, context: CodeContext) -> str:
        """Dosya context'ini formatlar"""
        return f"""
CURRENT FILE CONTEXT:
- File: {context.file_path}
- Language: {context.language}
- Size: {context.size} characters
- Last modified: {context.last_modified}

IMPORTS:
{chr(10).join(f"  {imp}" for imp in context.imports[:10])}

FUNCTIONS:
{chr(10).join(f"  {func}" for func in context.functions[:15])}

CLASSES:
{chr(10).join(f"  {cls}" for cls in context.classes[:10])}
"""
    
    def _format_chat_history(self, history: List[ChatContext], is_continuation: bool = False) -> str:
        """Chat history'i formatlar - devam durumlarında daha kısa"""
        history_text = "RECENT CHAT HISTORY:\n"
        
        # Devam durumunda daha kısa mesaj limiti
        char_limit = 500 if is_continuation else 1000
        
        for msg in history:
            role = "USER" if msg.role == "user" else "ASSISTANT"
            content = msg.content[:char_limit] + "..." if len(msg.content) > char_limit else msg.content
            history_text += f"{role}: {content}\n"
        
        return history_text
    
    def _get_system_prompt(self) -> str:
        """Sistem promptunu prompt manager'dan alır"""
        try:
            prompt_text = self.prompt_manager.render_runtime_prompt("context_system")
            if prompt_text:
                return prompt_text
        except Exception:
            pass

        return """You are a senior software developer inside Vato AI Agent.

RULES:
- Understand the current context first, then make changes
- Preserve code consistency; avoid conflicting changes
- Consider token limits; keep answers concise
- Make large changes step by step
- Always produce working code"""
    
    def _get_instructions(self) -> str:
        return """WORK INSTRUCTIONS:
- Understand the code based on the context
- Validate changes
- Produce working code
- Stay within token limits"""
    
    def _truncate_prompt(self, prompt: str, max_size: Optional[int] = None) -> str:
        """Prompt'u token limitine göre kısaltır"""
        if max_size is None:
            max_size = self.max_context_size
            
        lines = prompt.split('\n')
        
        # Eğer zaten limitin altındaysa geri döndür
        current_size = len('\n'.join(lines))
        if current_size <= max_size:
            return prompt
            
        # Agresif kırpma - önce satır sayısını 100'e düşür
        while len(lines) > 100:
            lines = lines[5:]  # İlk 5 satırı sil
            current_size = len('\n'.join(lines))
            if current_size <= max_size:
                return '\n'.join(lines)
        
        # Hala büyükse, karakter bazında kırp
        result = '\n'.join(lines)
        while len(result) > max_size and len(result) > 100:
            # Son 100 karakteri sil
            result = result[:-100]
            
        return result
    
    def save_context(self):
        """Context'i kaydeder"""
        try:
            with self._lock:
                data = {
                    'code_contexts': {k: asdict(v) for k, v in self.code_contexts.items()},
                    'chat_history': [asdict(msg) for msg in self.chat_history],
                    'active_file': self.active_file,
                    'session_start': self.session_start.isoformat()
                }
            
            with open(self.context_file, 'w', encoding='utf-8') as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
        except Exception as e:
            print(f"Context kaydetme hatası: {e}")
    
    def load_context(self):
        """Context'i yükler"""
        if not os.path.exists(self.context_file):
            return
        
        try:
            with open(self.context_file, encoding='utf-8') as f:
                data = json.load(f)
            
            with self._lock:
                # Code context'leri yükle
                self.code_contexts = {}
                for file_path, ctx_data in data.get('code_contexts', {}).items():
                    self.code_contexts[file_path] = CodeContext(**ctx_data)
                
                # Chat history'i yükle
                self.chat_history = []
                for msg_data in data.get('chat_history', []):
                    self.chat_history.append(ChatContext(**msg_data))
                
                self.active_file = data.get('active_file')
                self.session_start = _safe_parse_datetime(data.get('session_start'), datetime.now())
            
        except Exception as e:
            print(f"Context yükleme hatası: {e}")
    
    def get_messages_for_api(self, system_prompt: Optional[str] = None, max_messages: Optional[int] = None) -> List[Dict[str, str]]:
        """🆕 Kimi/OpenAI API formatında mesaj listesi döndürür
        
        System prompt her zaman en başta kalır.
        Son max_messages kadar mesaj tutulur (varsayılan: self.max_history).
        """
        with self._lock:
            if max_messages is None:
                max_messages = self.max_history
                
            messages = []
            
            # 1. System prompt her zaman en başta
            if system_prompt:
                messages.append({"role": "system", "content": system_prompt})
            else:
                messages.append({
                    "role": "system", 
                    "content": "You are a senior software developer inside Vato AI Agent. Provide safe, helpful, and accurate answers."
                })
            
            # 2. Son max_messages kadar chat history'sini ekle
            recent_history = self.chat_history[-max_messages:] if len(self.chat_history) > max_messages else self.chat_history
            
            for msg in recent_history:
                messages.append({
                    "role": msg.role,
                    "content": msg.content
                })
            
            return messages
    
    def add_assistant_message(self, content: str):
        """🆕 Assistant yanıtını chat history'e ekler (Kimi API için)"""
        self.add_chat_message("assistant", content)

    def clear_old_context(self, days: int = 7):
        """Eski context'i temizler"""
        with self._lock:
            cutoff_date = datetime.now() - timedelta(days=days)
            
            # Eski dosya context'lerini sil
            old_files = [
                file_path for file_path, ctx in self.code_contexts.items()
                if _safe_parse_datetime(getattr(ctx, 'last_modified', None), datetime.now()) < cutoff_date
            ]
            
            for file_path in old_files:
                del self.code_contexts[file_path]
            
            # Eski chat history'i temizle
            self.chat_history = [
                msg for msg in self.chat_history
                if _safe_parse_datetime(getattr(msg, 'timestamp', None), datetime.now()) >= cutoff_date
            ]
            
            self.save_context()
