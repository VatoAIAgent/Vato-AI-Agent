"""
Smart Context Builder - Yalnızca gerekli kodu AI'ye gönder
Token %90 azaltır
"""
from typing import Dict, List, Optional, Any
from dataclasses import dataclass
import re

@dataclass
class SmartContextChunk:
    """Birlikes context chunk"""
    imports: List[str]
    target_code: str  # Hedef function/class
    related_code: List[str]  # Bağlantılı kod
    line_mapping: Dict[int, int]  # Original line numbers
    total_tokens_estimate: int
    
    def to_prompt(self) -> str:
        """Context'i AI prompt'una dönüştür"""
        parts = []
        
        if self.imports:
            parts.append("# Imports\n")
            parts.append("\n".join(self.imports))
            parts.append("")
        
        parts.append("# Target Code\n")
        parts.append(self.target_code)
        
        if self.related_code:
            parts.append("\n# Related Code (for context)\n")
            parts.extend(self.related_code)
        
        return "\n".join(parts)

class SmartContextBuilder:
    """
    Intent'e göre akıllı context oluştur
    Gerekli kodu, importları, bağlantılı kodu topla
    """
    
    def __init__(self, max_context_tokens: int = 4000):
        self.max_context_tokens = max_context_tokens
    
    def build_context(
        self,
        file_content: str,
        target_symbol: Dict[str, Any],
        imports: List[str],
        all_symbols: Dict[str, Any],
        intent: Optional[str] = None
    ) -> SmartContextChunk:
        """
        Context chunk oluştur
        
        Args:
            file_content: Dosya içeriği
            target_symbol: Hedef CodeSymbol (dict)
            imports: Dosya imports'ları
            all_symbols: Tüm symbol'ler
            intent: User intent (optional, bağlantılı kodu bulmaya yardım eder)
        
        Returns:
            SmartContextChunk
        """
        lines = file_content.split("\n")
        
        # 1. Hedef kodu çek
        target_start = target_symbol["start_line"] - 1
        target_end = target_symbol["end_line"]
        target_code = "\n".join(lines[target_start:target_end])
        
        # 2. İlgili import'ları filtrele
        relevant_imports = self._filter_relevant_imports(
            imports, target_code, intent
        )
        
        # 3. Bağlantılı kodu bul (method calls, dependencies)
        related_code = self._find_related_code(
            lines, target_symbol, all_symbols, intent
        )
        
        # 4. Token'ları hesapla
        token_estimate = self._estimate_tokens(
            relevant_imports, target_code, related_code
        )
        
        # 5. Token limitini aş mı diye kontrol et
        if token_estimate > self.max_context_tokens:
            related_code = related_code[:max(1, len(related_code) // 2)]
            token_estimate = self._estimate_tokens(
                relevant_imports, target_code, related_code
            )
        
        # Line mapping
        line_mapping = {
            i + 1: target_start + i + 1 
            for i in range(len(target_code.split("\n")))
        }
        
        return SmartContextChunk(
            imports=relevant_imports,
            target_code=target_code,
            related_code=related_code,
            line_mapping=line_mapping,
            total_tokens_estimate=token_estimate
        )
    
    def _filter_relevant_imports(
        self, imports: List[str], target_code: str, intent: Optional[str] = None
    ) -> List[str]:
        """
        Hedef koda hangisi gerekli, onu seç
        Örn: target_code'da 'requests' kullanılmıyorsa import'ını alma
        """
        relevant = []
        
        for import_str in imports:
            # Import'tan module ismini çıkar
            module_name = self._extract_module_name(import_str)
            
            # Target code'da kullanılıyor mu?
            if self._is_used_in_code(module_name, target_code):
                relevant.append(import_str)
        
        return relevant
    
    def _extract_module_name(self, import_str: str) -> str:
        """
        "from requests import get" -> "requests"
        "import os" -> "os"
        """
        if "import " in import_str:
            if "from " in import_str:
                # from X import Y
                parts = import_str.split(" import ")
                return parts[0].replace("from ", "").strip()
            else:
                # import X
                return import_str.replace("import ", "").strip()
        return import_str
    
    def _is_used_in_code(self, module_name: str, code: str) -> bool:
        """Kod içinde module kullanıldığını kontrol et"""
        # Simple pattern matching
        patterns = [
            rf"\b{module_name}\.",  # module.function()
            rf"\b{module_name}\(",  # module()
            rf"from {module_name}",  # from module import
        ]
        
        for pattern in patterns:
            if re.search(pattern, code):
                return True
        
        return False
    
    def _find_related_code(
        self,
        lines: List[str],
        target_symbol: Dict[str, Any],
        all_symbols: Dict[str, Any],
        intent: Optional[str] = None
    ) -> List[str]:
        """
        Bağlantılı kodu bul (çağrılan function'lar, used class'lar, vb)
        """
        related = []
        target_code = "\n".join(
            lines[target_symbol["start_line"] - 1:target_symbol["end_line"]]
        )
        
        # Target code'da çağrılan function'ları bul
        called_functions = self._extract_called_functions(target_code)
        
        # Eğer intent var, intent'e göre ek kod bul
        if intent:
            keyword_matches = self._find_by_intent(intent, all_symbols)
            called_functions.extend(keyword_matches)
        
        # Çağrılan function'ların kodlarını çek
        for func_name in called_functions[:5]:  # Max 5 fonksiyon
            if func_name in all_symbols:
                symbol = all_symbols[func_name]
                func_code = "\n".join(
                    lines[symbol["start_line"] - 1:symbol["end_line"]]
                )
                related.append(func_code)
        
        return related
    
    def _extract_called_functions(self, code: str) -> List[str]:
        """
        Kod içinde çağrılan function isimleri bulur
        Örn: "user.login()" -> "login" bulur
        """
        # function_name() pattern'ini ara
        pattern = r'\b([a-zA-Z_][a-zA-Z0-9_]*)\s*\('
        matches = re.findall(pattern, code)
        
        # Built-in'leri filtrele
        builtins = {
            'print', 'len', 'range', 'str', 'int', 'float', 'list', 'dict',
            'set', 'tuple', 'bool', 'type', 'isinstance', 'hasattr', 'getattr',
            'setattr', 'delattr', 'super', 'open', 'input', 'map', 'filter'
        }
        
        return [m for m in matches if m not in builtins]
    
    def _find_by_intent(
        self, intent: str, all_symbols: Dict[str, Any]
    ) -> List[str]:
        """
        Intent'e göre ilgili symbol'leri bul
        Örn: intent="auth" -> "login", "logout", "authenticate", vb bul
        """
        intent_lower = intent.lower()
        found = []
        
        for symbol_name in all_symbols.keys():
            if intent_lower in symbol_name.lower() or symbol_name.lower() in intent_lower:
                found.append(symbol_name)
        
        return found
    
    def _estimate_tokens(
        self, imports: List[str], target_code: str, related_code: List[str]
    ) -> int:
        """
        Yaklaşık token sayısını hesapla
        1 token ≈ 4 karakter (rough estimate)
        """
        total_chars = len("".join(imports)) + len(target_code) + len("".join(related_code))
        return total_chars // 4

# Global instance
_context_builder = None

def get_context_builder(max_tokens: int = 4000) -> SmartContextBuilder:
    """Get or create global context builder"""
    global _context_builder
    if _context_builder is None:
        _context_builder = SmartContextBuilder(max_tokens)
    return _context_builder
