"""
Context Window Manager
AI context window optimizasyonu ve token yönetimi
"""

import logging
from typing import List, Dict, Tuple, Optional
from dataclasses import dataclass


@dataclass
class ContextChunk:
    """Context parçası"""
    content: str
    tokens: int
    priority: int  # 1-10, düşük = daha önemli
    source: str    # "system", "user", "file", "history"


class ContextWindowManager:
    """
    AI context window yöneticisi
    - Token sayısını hesaplar
    - Smart truncation yapar
    - Önemli kısımları korur
    """
    
    def __init__(self, max_tokens: Optional[int] = None, reserve_tokens: Optional[int] = None):
        # Adaptive defaults — hesaplanmış veya fallback
        try:
            from core.adaptive_config import adaptive_get_int
            _default_max = adaptive_get_int('ai_context_max_tokens')
            _default_reserve = adaptive_get_int('ai_context_reserve_tokens')
        except Exception:
            _default_max, _default_reserve = 25000, 1000

        # 0 / negatif = "auto" anlamına gelir; literal sıfır geçirmek önceden
        # available_tokens'i eksiye çekip tüm context'i düşürüyordu.
        try:
            max_tokens_int = int(max_tokens) if max_tokens is not None else None
        except (TypeError, ValueError):
            max_tokens_int = None
        try:
            reserve_tokens_int = int(reserve_tokens) if reserve_tokens is not None else None
        except (TypeError, ValueError):
            reserve_tokens_int = None

        effective_max = max_tokens_int if (max_tokens_int or 0) > 0 else _default_max
        effective_reserve = reserve_tokens_int if (reserve_tokens_int or 0) > 0 else _default_reserve
        self.max_tokens = int(effective_max or _default_max)
        self.reserve_tokens = int(effective_reserve or _default_reserve)
        # reserve her zaman max'tan küçük olmalı
        if self.reserve_tokens >= self.max_tokens:
            self.reserve_tokens = max(256, self.max_tokens // 4)
        self.available_tokens = self.max_tokens - self.reserve_tokens
        
        # Token hesaplama yaklaşık değerler (tiktoken kullanılmadıysa)
        self.tokens_per_char = 0.25  # Ortalama 4 karakter = 1 token
    
    def estimate_tokens(self, text: str) -> int:
        """
        Metnin yaklaşık token sayısını hesapla.
        Tutarlı formül: max(chars/4, words + chars/10)
        
        Args:
            text: Token sayısı hesaplanacak metin
            
        Returns:
            int: Tahmini token sayısı
        """
        if not text:
            return 0
        
        char_count = len(text)
        word_count = len(text.split())
        
        # Tutarlı ve test edilmiş formül:
        # Ortalama İngilizce metin: ~4 char/token, Türkçe/kod: ~3.5 char/token
        # max() her iki uç durumu da kapsar
        estimated = max(char_count // 4, word_count + char_count // 10)
        
        return max(1, estimated)
    
    def chunk_context(self, 
                      system_prompt: str,
                      user_message: str,
                      file_contents: List[Tuple[str, str]],  # (path, content)
                      conversation_history: Optional[List[Dict]] = None) -> List[ContextChunk]:
        """
        Context'i öncelikli parçalara böl
        
        Args:
            system_prompt: Sistem promptu
            user_message: Kullanıcı mesajı
            file_contents: Dosya içerikleri listesi
            conversation_history: Konuşma geçmişi
            
        Returns:
            List[ContextChunk]: Öncelik sıralı context parçaları
        """
        chunks = []
        
        # 1. Sistem promptu - EN YÜKSEK öncelik (1)
        if system_prompt:
            chunks.append(ContextChunk(
                content=system_prompt,
                tokens=self.estimate_tokens(system_prompt),
                priority=1,
                source="system"
            ))
        
        # 2. Kullanıcı mesajı - YÜKSEK öncelik (2)
        if user_message:
            chunks.append(ContextChunk(
                content=user_message,
                tokens=self.estimate_tokens(user_message),
                priority=2,
                source="user"
            ))
        
        # 3. Dosya içerikleri - ORTA öncelik (3-5)
        # Küçük dosyalar önce, büyük dosyalar sonra
        file_chunks = []
        for path, content in file_contents:
            tokens = self.estimate_tokens(content)
            # Küçük dosyalar = daha yüksek öncelik
            if tokens < 500:
                priority = 3
            elif tokens < 1000:
                priority = 4
            else:
                priority = 5
            
            file_chunks.append(ContextChunk(
                content=f"File: {path}\n```\n{content}\n```",
                tokens=tokens + 10,  # Formatting için ekstra
                priority=priority,
                source="file"
            ))
        
        # Token sayısına göre sırala (küçükten büyüğe)
        file_chunks.sort(key=lambda x: x.tokens)
        chunks.extend(file_chunks)
        
        # 4. Konuşma geçmişi - DÜŞÜK öncelik (6+)
        # Burada sabit kesme yok: tüm geçmiş önceliklendirilmiş chunk olarak eklenir;
        # gerçek token bütçesi optimize_context() tarafında uygulanır.
        if conversation_history:
            for i, msg in enumerate(reversed(conversation_history)):
                content = msg.get('content', '')
                if not content:
                    continue
                # Son mesajlar daha önemli (düşük priority numarası = önce eklenir).
                priority = 6 + i
                chunks.append(ContextChunk(
                    content=content,
                    tokens=self.estimate_tokens(content),
                    priority=priority,
                    source="history"
                ))
        
        # Önceliğe göre sırala
        chunks.sort(key=lambda x: x.priority)
        
        return chunks
    
    def optimize_context(self, chunks: List[ContextChunk]) -> Tuple[str, Dict]:
        """
        Context'i token limitine sığacak şekilde optimize et
        
        Args:
            chunks: Context parçaları
            
        Returns:
            Tuple[str, Dict]: (optimize edilmiş context, metadata)
        """
        total_tokens = 0
        selected_chunks = []
        truncated_files = []
        
        for chunk in chunks:
            # Bu chunk sığar mı?
            if total_tokens + chunk.tokens <= self.available_tokens:
                selected_chunks.append(chunk)
                total_tokens += chunk.tokens
            else:
                # Sığmazsa, özetle veya at
                remaining = self.available_tokens - total_tokens
                
                if remaining > 100 and chunk.source == "file":
                    # Kısaltılmış versiyon ekle
                    truncated = self._truncate_file_content(
                        chunk.content, 
                        target_tokens=remaining - 20
                    )
                    if truncated:
                        selected_chunks.append(ContextChunk(
                            content=truncated,
                            tokens=self.estimate_tokens(truncated),
                            priority=chunk.priority,
                            source=chunk.source
                        ))
                        total_tokens += self.estimate_tokens(truncated)
                        truncated_files.append(chunk.source)
                
                # Düşük öncelikli chunk'ları at
                if chunk.priority >= 6:  # History
                    continue
        
        # Context'i birleştir
        optimized_context = "\n\n".join([
            chunk.content for chunk in selected_chunks
        ])
        
        metadata = {
            "total_tokens": total_tokens,
            "max_tokens": self.max_tokens,
            "available_tokens": self.available_tokens,
            "chunks_included": len(selected_chunks),
            "chunks_total": len(chunks),
            "truncated_files": len(truncated_files)
        }
        
        if truncated_files:
            logging.warning(f"[SECURITY] Context truncated: {len(truncated_files)} files shortened")
        
        return optimized_context, metadata
    
    def _truncate_file_content(self, content: str, target_tokens: int) -> str:
        """
        Dosya içeriğini hedef token sayısına göre kısalt
        
        Args:
            content: Dosya içeriği
            target_tokens: Hedef token sayısı
            
        Returns:
            str: Kısaltılmış içerik
        """
        target_chars = int(target_tokens / self.tokens_per_char)
        
        if len(content) <= target_chars:
            return content
        
        # Smart truncation:
        # 1. Başlangıcı koru (imports, class definition)
        # 2. Sonu koru (önemli fonksiyonlar)
        # 3. Ortayı kısalt
        
        lines = content.split('\n')
        
        # İlk 10 satırı koru (genelde önemli)
        head_lines = min(10, len(lines) // 3)
        head = '\n'.join(lines[:head_lines])
        
        # Son 10 satırı koru
        tail_lines = min(10, len(lines) // 3)
        tail = '\n'.join(lines[-tail_lines:])
        
        # Kalan karakter bütçesi
        used_chars = len(head) + len(tail) + len("\n...\n[truncated]\n...\n")
        remaining_chars = target_chars - used_chars
        
        if remaining_chars > 100:
            # Ortadan biraz daha ekle
            middle_start = head_lines
            middle_end = len(lines) - tail_lines
            middle_lines = lines[middle_start:middle_end]
            
            # Karakter bütçesine sığdır
            middle = ''
            for line in middle_lines:
                if len(middle) + len(line) < remaining_chars:
                    middle += line + '\n'
                else:
                    break
            
            return f"{head}\n...\n{middle}...\n{tail}"
        else:
            return f"{head}\n...\n[content truncated]\n...\n{tail}"
    
    def check_context_size(self, context: str) -> Tuple[bool, int]:
        """
        Context boyutunu kontrol et
        
        Args:
            context: Kontrol edilecek context
            
        Returns:
            Tuple[bool, int]: (sığar mı, token sayısı)
        """
        tokens = self.estimate_tokens(context)
        fits = tokens <= self.available_tokens
        
        if not fits:
            logging.warning(
                f"[SECURITY] Context overflow: {tokens} tokens "
                f"(limit: {self.available_tokens})"
            )
        
        return fits, tokens


# Global instance
_context_manager = None


def get_context_manager(max_tokens: Optional[int] = None) -> ContextWindowManager:
    """Global context manager instance"""
    global _context_manager
    # 0 / None / negatif = "auto": ContextWindowManager kendi adaptive default'unu kullansın.
    resolved_max_tokens: Optional[int] = None
    try:
        if max_tokens is not None:
            candidate = int(max_tokens)
            resolved_max_tokens = candidate if candidate > 0 else None
        else:
            from core.settings_manager import get_settings
            candidate = int(getattr(get_settings(), 'ai_context_max_tokens', 0) or 0)
            resolved_max_tokens = candidate if candidate > 0 else None
    except Exception:
        resolved_max_tokens = None

    current_max = int(getattr(_context_manager, 'max_tokens', 0) or 0) if _context_manager is not None else 0
    desired_max = resolved_max_tokens if resolved_max_tokens is not None else current_max
    if _context_manager is None or (resolved_max_tokens is not None and current_max != resolved_max_tokens):
        _context_manager = ContextWindowManager(resolved_max_tokens)
    _ = desired_max
    return _context_manager
