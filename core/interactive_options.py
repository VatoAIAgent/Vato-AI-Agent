"""
Interactive Options System
AI'in kullanıcıya seçenekler sunup yanıt beklemesi için
DeepSeek/Cascade benzeri interaktif sistem
"""

import threading
import time
from typing import List, Dict, Optional, Any
from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum
import logging


class OptionType(Enum):
    """Seçenek tipleri"""
    SINGLE = "single"      # Tek seçim
    MULTIPLE = "multiple"  # Çoklu seçim
    TEXT = "text"          # Metin girişi
    CONFIRM = "confirm"    # Evet/Hayır


@dataclass
class UserOption:
    """Kullanıcı seçeneği"""
    id: str
    label: str
    description: str
    emoji: str = ""


@dataclass
class QuestionRequest:
    """Soru isteği"""
    question_id: str
    question: str
    options: List[UserOption]
    option_type: OptionType
    allow_multiple: bool = False
    timeout_seconds: int = 300  # 5 dakika timeout


class InteractiveOptionsManager:
    """
    Interaktif seçenekler yöneticisi
    - AI'dan gelen soruları UI'ya iletir
    - Kullanıcı yanıtını bekler
    - AI'a sonucu döndürür
    """
    
    def __init__(self):
        self.pending_questions: Dict[str, QuestionRequest] = {}
        self.responses: Dict[str, Any] = {}
        self.callbacks: Dict[str, Callable] = {}
        self._lock = threading.Lock()
        self._event = threading.Event()
        self._ui_callback = None
    
    def ask_user(self, 
                 question: str,
                 options: List[Dict[str, str]],
                 option_type: OptionType = OptionType.SINGLE,
                 timeout: int = 300) -> Optional[Any]:
        """
        Kullanıcıya soru sor ve yanıt bekle (blocking)
        
        Args:
            question: Soru metni
            options: Seçenekler listesi [{'id': '1', 'label': 'Seçenek', 'description': 'Açıklama'}]
            option_type: Seçenek tipi
            timeout: Timeout süresi (saniye)
        
        Returns:
            Kullanıcı yanıtı veya timeout ise None
        """
        question_id = f"q_{int(time.time() * 1000)}"
        
        user_options = [
            UserOption(
                id=opt['id'],
                label=opt['label'],
                description=opt.get('description', ''),
                emoji=opt.get('emoji', '')
            )
            for opt in options
        ]
        
        request = QuestionRequest(
            question_id=question_id,
            question=question,
            options=user_options,
            option_type=option_type,
            allow_multiple=(option_type == OptionType.MULTIPLE),
            timeout_seconds=timeout
        )
        
        with self._lock:
            self.pending_questions[question_id] = request
            self.responses[question_id] = None
        
        # UI'a soruyu gönder (callback ile)
        if self._ui_callback:
            print(f"[DEBUG] Calling UI callback for question: {question}")
            self._ui_callback(request)
        else:
            print("[DEBUG] No UI callback set!")
        
        # Yanıtı bekle
        start_time = time.time()
        while time.time() - start_time < timeout:
            with self._lock:
                if self.responses[question_id] is not None:
                    response = self.responses[question_id]
                    # Temizlik
                    del self.pending_questions[question_id]
                    del self.responses[question_id]
                    return response
            time.sleep(0.1)
        
        # Timeout
        with self._lock:
            if question_id in self.pending_questions:
                del self.pending_questions[question_id]
            if question_id in self.responses:
                del self.responses[question_id]
        
        logging.warning(f"[SECURITY] Question timeout: {question_id}")
        return None
    
    def submit_response(self, question_id: str, response: Any):
        """Kullanıcı yanıtını kaydet (UI'dan çağrılır)"""
        with self._lock:
            if question_id in self.responses:
                self.responses[question_id] = response
                logging.info(f"[SECURITY] User response received: {question_id} = {response}")
    
    def set_ui_callback(self, callback: Callable):
        """UI callback'ini ayarla"""
        self._ui_callback = callback
    
    def get_pending_questions(self) -> List[QuestionRequest]:
        """Bekleyen soruları al"""
        with self._lock:
            return list(self.pending_questions.values())


# Global instance
_interactive_manager = InteractiveOptionsManager()

def get_interactive_manager() -> InteractiveOptionsManager:
    """Global manager instance'ı al"""
    return _interactive_manager


# Convenience functions
def ask_single_choice(question: str, options: List[Dict[str, str]], timeout: int = 300) -> Optional[str]:
    """Tek seçim sorusu"""
    return _interactive_manager.ask_user(question, options, OptionType.SINGLE, timeout)

def ask_multiple_choice(question: str, options: List[Dict[str, str]], timeout: int = 300) -> Optional[List[str]]:
    """Çoklu seçim sorusu"""
    return _interactive_manager.ask_user(question, options, OptionType.MULTIPLE, timeout)

def ask_text_input(question: str, timeout: int = 300) -> Optional[str]:
    """Metin girişi sorusu"""
    return _interactive_manager.ask_user(question, [], OptionType.TEXT, timeout)

def ask_confirm(question: str, timeout: int = 300) -> Optional[bool]:
    """Onay sorusu (Evet/Hayır)"""
    options = [
        {'id': 'yes', 'label': 'Evet', 'description': 'Onayla', 'emoji': '✅'},
        {'id': 'no', 'label': 'Hayır', 'description': 'Reddet', 'emoji': '❌'}
    ]
    result = _interactive_manager.ask_user(question, options, OptionType.CONFIRM, timeout)
    return result == 'yes' if result else None
