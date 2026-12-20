"""
Smart Response Parser for Vato AI Agent
AI yanıtlarını akıllı parse eder ve kodları doğrular
"""
import re
import os
from typing import List, Dict, Optional, Any
from dataclasses import dataclass

@dataclass
class CodeAction:
    action_type: str  # "create", "edit", "delete", "rename"
    file_path: str
    content: Optional[str] = None
    old_content: Optional[str] = None
    new_content: Optional[str] = None
    line_start: Optional[int] = None
    line_end: Optional[int] = None
    confidence: float = 0.0

class ResponseParser:
    def __init__(self):
        # Cache for better performance
        self._pattern_cache = {}
        self._last_response = ""
        
        self.patterns = {
            'xml_call': re.compile(r'<(?:call|invoke)\s+name=["\']([^"\']+)["\']>(.*?)</(?:call|invoke)>', re.DOTALL | re.IGNORECASE),
            # DeepSeek v4/v4-flash sometimes emits <｜｜DSML｜｜> instead of <parameter>.
            # Sanitization normally runs upstream, but we accept both shapes here
            # as defense-in-depth.
            'xml_param': re.compile(
                r'<(?:parameter|｜｜DSML｜｜)\s+name=["\']([^"\']+)["\']>(.*?)</(?:parameter|｜｜DSML｜｜)>',
                re.DOTALL | re.IGNORECASE
            ),
            'xml_thought': re.compile(r'<thought>(.*?)</thought>', re.DOTALL | re.IGNORECASE),
            'file_creation': re.compile(r'(?:CREATE|YENİ DOSYA|Oluştur|Yaz|Kaydet)\s*[:\-]?\s*([^\s]+\.[^\s]+)', re.IGNORECASE),
            'file_edit': re.compile(r'(?:EDIT|DÜZENLE|GÜNCELLE)\s*[:\-]?\s*([^\s]+\.[^\s]+)', re.IGNORECASE),
            'search_replace': re.compile(r'(?:SEARCH_REPLACE|DEĞİŞTİR|ARA_DEĞİŞTİR)\s*[:\-]?\s*([^\s]+\.[^\s]+)', re.IGNORECASE),
            'delete': re.compile(r'(?:DELETE|SİL|KALDIR)\s*[:\-]?\s*([^\s]+\.[^\s]+)', re.IGNORECASE),
            'code_block': re.compile(r'```(\w+)?\n(.*?)\n```', re.DOTALL),
            'file_path': re.compile(r'([a-zA-Z]:\\[^\\:*?"<>|]*\.[a-zA-Z0-9]+|[^\s:*?"<>|]+\.[a-zA-Z0-9]+)'),
            # Dosya adı tespiti için gelişmiş pattern'ler
            'python_file': re.compile(r'\bpython\b.*\b(?:app|dosya|uygulama|program)\b', re.IGNORECASE),
            'javascript_file': re.compile(r'\b(?:javascript|js)\b.*\b(?:app|dosya|uygulama|web)\b', re.IGNORECASE),
            'html_file': re.compile(r'\bhtml\b.*\b(?:index|sayfa|web|page)\b', re.IGNORECASE),
            'css_file': re.compile(r'\bcss\b.*\b(?:style|stil|styles|theme)\b', re.IGNORECASE),
            # Legacy fallback patterns for non-XML responses (defensive)
            'poetry_creation': re.compile(r'\b(?:şiir|poem|şiir yaz|write a poem)\b', re.IGNORECASE),
            'txt_file_creation': re.compile(r'\b(?:metin|text|txt dosya|create txt)\b', re.IGNORECASE),
            'save_to_file': re.compile(r'(?:save|kaydet)\s*(?:to|dosyaya)?\s*[\:\-]?\s*([^\s]+\.[^\s]+)', re.IGNORECASE),
        }
    
    def parse_response(self, response: str) -> List[CodeAction]:
        """AI yanıtını parse eder - optimize edilmiş"""
        # Cache kontrolü - aynı response tekrar parse edilmesin
        if response == self._last_response:
            return list(getattr(self, '_last_actions', []))
        
        actions = []
        
        # 1. XML Call'ları bul (Yeni format)
        xml_actions = self._parse_xml_calls(response)
        if xml_actions:
            actions.extend(xml_actions)
        
        # Eğer XML action'ları bulunamadıysa eski yöntemleri dene (Geriye dönük uyumluluk)
        if not actions:
            # 1. Code bloklarını bul
            code_blocks = self._extract_code_blocks(response)
            
            # 2. Dosya yollarını bul
            file_paths = self._extract_file_paths(response)
            
            # 3. Action'ları tespit et - hızlandırılmış
            actions.extend(self._detect_file_actions(response, file_paths, code_blocks))
            
            # 4. Search/Replace action'larını bul
            actions.extend(self._detect_search_replace(response))
        
        # 5. Validation ve confidence hesaplama
        actions = self._validate_actions(actions)
        
        # Cache'e kaydet
        self._last_response = response
        self._last_actions = actions
        
        return actions

    def _parse_xml_calls(self, response: str) -> List[CodeAction]:
        """XML formatındaki tool call'ları parse eder - CDATA desteği ile"""
        # Sanitize DSML leakage before parsing so file paths don't get corrupted.
        try:
            from core.atomic_response_parser import sanitize_ai_response
            response = sanitize_ai_response(response)
        except Exception:
            pass  # fallback to raw response if import fails
        actions = []
        matches = self.patterns['xml_call'].finditer(response)
        
        for match in matches:
            tool_name = match.group(1).upper()
            inner_content = match.group(2)
            
            # Parametreleri çıkar - CDATA desteği ile
            params = {}
            param_matches = self.patterns['xml_param'].finditer(inner_content)
            for p_match in param_matches:
                param_name = p_match.group(1)
                param_value = p_match.group(2).strip()
                
                # 🆕 Base64 ve CDATA içeriğini çıkar
                cdata_pattern = r'<!\[CDATA\[(.*?)\]\]>'
                cdata_match = re.search(cdata_pattern, param_value, re.DOTALL)
                if cdata_match:
                    param_value = cdata_match.group(1).strip()
                
                # 🆕 Base64 decode desteği - profesyonel çözüm
                if param_value.startswith('[BASE64:') and param_value.endswith(']'):
                    try:
                        import base64
                        encoded = param_value[8:-1]  # [BASE64: ve ]'yi kaldır
                        param_value = base64.b64decode(encoded).decode('utf-8')
                    except Exception:
                        # Decode hatası olursa raw değeri kullan
                        pass
                
                params[param_name] = param_value
            
            if tool_name == "WRITE_FILE" and "file_path" in params and "content" in params:
                actions.append(CodeAction(
                    action_type="create",
                    file_path=params["file_path"],
                    content=params["content"],
                    confidence=1.0
                ))
            elif tool_name == "SEARCH_REPLACE" and "file_path" in params and "search" in params and "replace" in params:
                actions.append(CodeAction(
                    action_type="edit",
                    file_path=params["file_path"],
                    old_content=params["search"],
                    new_content=params["replace"],
                    confidence=1.0
                ))
            elif tool_name == "READ_FILE" and "file_path" in params:
                # READ_FILE UI tarafında değil AI Engine içinde işlenmeli, 
                # ancak parser'ın bunu tanıması önemli.
                pass
            elif tool_name == "TERMINAL" and "command" in params:
                # Terminal komutları için özel bir action eklenebilir
                pass
        
        return actions
    
    def _extract_code_blocks(self, response: str) -> List[Dict]:
        """Code bloklarını çıkarır"""
        blocks = []
        matches = self.patterns['code_block'].finditer(response)
        
        for match in matches:
            language = match.group(1) or 'text'
            content = match.group(2).strip()
            
            blocks.append({
                'language': language,
                'content': content,
                'start_pos': match.start(),
                'end_pos': match.end()
            })
        
        return blocks
    
    def _extract_file_paths(self, response: str) -> List[str]:
        """Dosya yollarını çıkarır"""
        paths = []
        matches = self.patterns['file_path'].finditer(response)
        
        for match in matches:
            path = match.group(1)
            if path not in paths:
                paths.append(path)
        
        return paths
    
    def _detect_file_actions(self, response: str, file_paths: List[str], code_blocks: List[Dict]) -> List[CodeAction]:
        """Dosya action'larını tespit eder"""
        actions = []
        response_lower = response.lower()
        
        # 1. Özel şiir oluşturma kontrolü
        if self.patterns['poetry_creation'].search(response_lower):
            # Şiir içeriğini bul
            poetry_content = self._extract_poetry_content(response)
            if poetry_content:
                # Varsayılan dosya adı veya belirtilen dosya
                file_path = self._extract_poetry_filename(response) or "şiir.txt"
                actions.append(CodeAction(
                    action_type="create",
                    file_path=file_path,
                    content=poetry_content,
                    confidence=0.9
                ))
        
        # 2. TXT dosyası oluşturma kontrolü
        if self.patterns['txt_file_creation'].search(response_lower):
            # Metin içeriğini bul
            text_content = self._extract_text_content(response)
            if text_content:
                file_path = self._extract_text_filename(response) or "metin.txt"
                actions.append(CodeAction(
                    action_type="create",
                    file_path=file_path,
                    content=text_content,
                    confidence=0.8
                ))
        
        # 3. Kaydet komutu kontrolü
        save_match = self.patterns['save_to_file'].search(response)
        if save_match:
            file_path = save_match.group(1)
            # İçeriği bul
            content = self._find_code_for_file(file_path, code_blocks) or self._extract_text_content(response)
            if content:
                actions.append(CodeAction(
                    action_type="create",
                    file_path=file_path,
                    content=content,
                    confidence=0.8
                ))
        
        # 4. Normal dosya işlemleri
        for file_path in file_paths:
            # Action type'ı tespit et
            action_type = self._detect_action_type(response_lower, file_path)
            
            if action_type == 'create':
                # İlgili code bloğunu bul
                content = self._find_code_for_file(file_path, code_blocks)
                if content:
                    actions.append(CodeAction(
                        action_type='create',
                        file_path=file_path,
                        content=content,
                        confidence=0.8
                    ))
            
            elif action_type == 'edit':
                # Search/Replace pattern'ini ara
                search_replace = self._find_search_replace_for_file(file_path, response)
                if search_replace:
                    actions.append(CodeAction(
                        action_type='edit',
                        file_path=file_path,
                        old_content=search_replace['old'],
                        new_content=search_replace['new'],
                        confidence=0.9
                    ))
                else:
                    # Code bloğunu bul
                    content = self._find_code_for_file(file_path, code_blocks)
                    if content:
                        actions.append(CodeAction(
                            action_type='edit',
                            file_path=file_path,
                            content=content,
                            confidence=0.7
                        ))
            
            elif action_type == 'delete':
                actions.append(CodeAction(
                    action_type='delete',
                    file_path=file_path,
                    confidence=0.6
                ))
        
        return actions
    
    def _detect_action_type(self, response: str, file_path: str) -> Optional[str]:
        """Action type'ı tespit eder"""
        file_context = response.lower()
        
        # Dosya adının civarındaki kelimeleri kontrol et
        file_index = file_context.find(file_path.lower())
        if file_index == -1:
            return None
        
        # Önceki ve sonraki 50 karakteri al
        start = max(0, file_index - 50)
        end = len(file_context)
        context = file_context[start:end]
        
        # Action kelimelerini ara
        if any(word in context for word in ['create', 'yeni dosya', 'oluştur', 'yeni']):
            return 'create'
        elif any(word in context for word in ['edit', 'düzenle', 'güncelle', 'değiştir']):
            return 'edit'
        elif any(word in context for word in ['delete', 'sil', 'kaldir', 'sil']):
            return 'delete'
        
        return None
    
    def _find_code_for_file(self, file_path: str, code_blocks: List[Dict]) -> Optional[str]:
        """Dosya için code bloğunu bulur"""
        # Dosya adına göre en uygun code bloğunu seç
        file_name = os.path.basename(file_path)
        ext = os.path.splitext(file_name)[1]
        
        for block in code_blocks:
            # Dil uyumunu kontrol et
            if ext == '.py' and block['language'] in ['python', 'py']:
                return block['content']
            elif ext == '.js' and block['language'] in ['javascript', 'js']:
                return block['content']
            elif ext == '.html' and block['language'] in ['html', 'htm']:
                return block['content']
            elif ext == '.css' and block['language'] in ['css']:
                return block['content']
        
        # Eğer dil uyumu bulamazsa, ilk code bloğunu döndür
        return code_blocks[0]['content'] if code_blocks else None
    
    def _find_search_replace_for_file(self, file_path: str, response: str) -> Optional[Dict]:
        """Dosya için search/replace pattern'ini bulur"""
        # Search/Replace pattern'ini bul
        pattern = rf'(?:SEARCH_REPLACE|DEĞİŞTİR|ARA_DEĞİŞTİR)\s*[:\-]?\s*{re.escape(file_path)}\s*---\s*SEARCH\s*(.*?)\s*REPLACE\s*(.*?)\s*---'
        
        match = re.search(pattern, response, re.DOTALL | re.IGNORECASE)
        if match:
            return {
                'old': match.group(1).strip(),
                'new': match.group(2).strip()
            }
        
        return None
    
    def _detect_search_replace(self, response: str) -> List[CodeAction]:
        """SEARCH_REPLACE pattern'lerini tespit eder - AGGRESSIVE & FUZZY"""
        actions = []
        
        # 1. Standart XML-benzeri veya blok formatı
        sr_patterns = [
            # SEARCH_REPLACE filename SEARCH content REPLACE content
            r'SEARCH_REPLACE\s*\n?\s*([^\n]+)\s*\n\s*SEARCH\s*\n(.*?)\s*\n\s*REPLACE\s*\n(.*?)(?:\n\n|\n[A-Z_]+:|$)',
            # Backtick'li format (Kullanıcının şikayet ettiği durum)
            r'```\s*SEARCH_REPLACE\s*\n?([^\n]+)\s*```\s*\n```\s*SEARCH\s*\n(.*?)\n```\s*\n```\s*REPLACE\s*\n(.*?)\n```',
            # Basit blok formatı
            r'SEARCH\s*[:\-]?\s*\n(.*?)\nREPLACE\s*[:\-]?\s*\n(.*?)(?:\n---|\n```|$)'
        ]
        
        for pattern in sr_patterns:
            matches = re.finditer(pattern, response, re.DOTALL | re.IGNORECASE)
            for match in matches:
                if len(match.groups()) == 3:
                    filename = match.group(1).strip().strip('`*')
                    search_text = match.group(2).strip()
                    replace_text = match.group(3).strip()
                else:
                    # Dosya adı yakındaki metinden tahmin edilmeli
                    filename = self._guess_filename_nearby(response, match.start())
                    search_text = match.group(1).strip()
                    replace_text = match.group(2).strip()
                
                if filename and search_text:
                    actions.append(CodeAction(
                        action_type='edit',
                        file_path=filename,
                        old_content=search_text,
                        new_content=replace_text,
                        confidence=0.9
                    ))
        
        return actions

    def _guess_filename_nearby(self, response: str, position: int) -> Optional[str]:
        """Pozisyona yakın bir dosya adı tahmin eder"""
        search_area = response[max(0, position-200):position]
        match = self.patterns['file_path'].search(search_area)
        return match.group(1) if match else None
    
    def _validate_actions(self, actions: List[CodeAction]) -> List[CodeAction]:
        """Action'ları doğrular ve confidence hesaplar"""
        validated = []
        
        for action in actions:
            # Action confidence hesapla
            confidence = self._calculate_action_confidence(action)
            action.confidence = confidence
            
            # Eğer confidence yeterince yüksekse ekle
            if confidence >= 0.5:
                validated.append(action)
        
        return validated
    
    def _calculate_action_confidence(self, action: CodeAction) -> float:
        """Action confidence'ını hesaplar"""
        confidence = 0.5
        
        # Action type'a göre confidence
        if action.action_type == 'search_replace':
            confidence += 0.4
        elif action.action_type == 'edit' and action.old_content and action.new_content:
            confidence += 0.3
        elif action.action_type == 'create' and action.content:
            confidence += 0.2
        
        # Dosya yolu kontrolü
        if self._is_valid_file_path(action.file_path):
            confidence += 0.1
        
        # Content kontrolü
        if action.content and len(action.content) > 10:
            confidence += 0.1
        
        return min(confidence, 1.0)
    
    def _is_valid_file_path(self, file_path: str) -> bool:
        """Dosya yolunu doğrular"""
        # Basit validation
        if not file_path:
            return False
        
        # Extension kontrolü
        valid_exts = ['.py', '.js', '.ts', '.html', '.css', '.java', '.cpp', '.c', '.go', '.rs', '.txt', '.md']
        return any(file_path.endswith(ext) for ext in valid_exts)
    
    def extract_explanation(self, response: str) -> str:
        """Açıklama metnini çıkarır"""
        # Code bloklarını ve action'ları çıkar
        cleaned = response
        
        # Code bloklarını kaldır
        cleaned = self.patterns['code_block'].sub('[CODE BLOCK]', cleaned)
        
        # Action pattern'lerini kaldır
        cleaned = re.sub(r'(?:CREATE|EDIT|DELETE|SEARCH_REPLACE|YENİ|DÜZENLE|SİL|DEĞİŞTİR)\s*[:\-]?\s*[^\n]+\n?', '', cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r'---\s*SEARCH\s*.*?REPLACE\s*.*?---', '', cleaned, flags=re.DOTALL | re.IGNORECASE)
        
        # Temizle
        cleaned = re.sub(r'\n+', '\n', cleaned).strip()
        
        return cleaned
    
    def detect_file_type_and_name(self, user_request: str) -> Dict[str, Any]:
        """Kullanıcı isteğinden dosya türü ve adını tespit eder"""
        request_lower = user_request.lower()
        
        # Dil tespiti
        language = None
        extension = None
        filename = None
        
        # Python
        if 'python' in request_lower:
            language = 'python'
            extension = '.py'
            if 'app' in request_lower or 'uygulama' in request_lower:
                filename = 'app.py'
            elif 'main' in request_lower:
                filename = 'main.py'
            elif 'test' in request_lower:
                filename = 'test.py'
            else:
                filename = 'app.py'
        
        # JavaScript
        elif 'javascript' in request_lower or 'js' in request_lower:
            language = 'javascript'
            extension = '.js'
            if 'app' in request_lower or 'uygulama' in request_lower:
                filename = 'app.js'
            elif 'index' in request_lower:
                filename = 'index.js'
            elif 'main' in request_lower:
                filename = 'main.js'
            else:
                filename = 'app.js'
        
        # HTML
        elif 'html' in request_lower:
            language = 'html'
            extension = '.html'
            if 'index' in request_lower or 'sayfa' in request_lower:
                filename = 'index.html'
            elif 'main' in request_lower:
                filename = 'main.html'
            elif 'app' in request_lower:
                filename = 'app.html'
            else:
                filename = 'index.html'
        
        # CSS
        elif 'css' in request_lower:
            language = 'css'
            extension = '.css'
            if 'style' in request_lower or 'stil' in request_lower:
                filename = 'styles.css'
            elif 'main' in request_lower:
                filename = 'main.css'
            elif 'app' in request_lower:
                filename = 'app.css'
            else:
                filename = 'styles.css'
        
        # Varsayılan
        else:
            language = 'text'
            extension = '.txt'
            filename = 'document.txt'
        
        return {
            'language': language,
            'extension': extension,
            'filename': filename,
            'confidence': self._calculate_confidence(request_lower, language)
        }
    
    def _calculate_confidence(self, request_lower: str, language: str) -> float:
        """Dil tespiti güven skorunu hesaplar"""
        if language == 'text':
            return 0.3
        
        # Dil keyword'lerinin sayısı
        language_keywords = {
            'python': ['python', 'tkinter', 'pyqt', 'flask', 'django'],
            'javascript': ['javascript', 'js', 'node', 'react', 'vue', 'angular'],
            'html': ['html', 'web', 'sayfa', 'page', 'bootstrap'],
            'css': ['css', 'style', 'stil', 'theme', 'bootstrap']
        }
        
        if language in language_keywords:
            keyword_count = sum(1 for keyword in language_keywords[language] if keyword in request_lower)
            return min(keyword_count * 0.3, 1.0)
        
        return 0.5
    
    def _is_poetry_line_optimized(self, line: str) -> bool:
        """Satırın şiir satırı olup olmadığını hızlı kontrol eder"""
        if not line or len(line) < 2:
            return False
        
        # Hızlı teknik kontrol - blacklist kullanarak
        technical_blacklist = ['def ', 'class ', 'import ', 'from ', 'function', 'var ', 'let ', 'const ', '<', '>', 'http', 'www.', '://', '/*', '*/', '#', 'print(']
        line_lower = line.lower()
        
        # Eğer teknik içerik varsa, şiir değildir
        if any(blacklist_item in line_lower for blacklist_item in technical_blacklist):
            return False
        
        # Eğer sadece rakamlar ve semboller varsa, şiir değildir
        if all(char in '0123456789()[]{};:,.+-*/=<>' for char in line):
            return False
        
        # Poetic indicators - olumlu işaretler
        poetic_indicators = ['❤️', '🌹', '🌸', '🌙', '⭐', '✨', '🌺', '🌷', '🌼', '🌸', '💫']
        if any(indicator in line for indicator in poetic_indicators):
            return True
        
        # Hece veya kafiye pattern'leri
        if len(line.split()) >= 2 and any(char in line for char in 'aeıioöüAEIİOÖÜ'):
            return True
        
        return True

    def _extract_poetry_content(self, response: str) -> Optional[str]:
        """Şiir içeriğini response içinden çıkarır"""
        lines = response.split('\n')
        poetry_lines = []
        in_poetry = False

        for line in lines:
            stripped = line.strip()

            if any(keyword in stripped.lower() for keyword in ['şiir:', 'poem:', 'işte şiir:', 'şiir şu şekilde:']):
                in_poetry = True
                continue

            if stripped.startswith('```'):
                continue

            if not stripped and not in_poetry:
                continue

            if in_poetry or self._is_poetry_line_optimized(stripped):
                poetry_lines.append(stripped)
                in_poetry = True

        return '\n'.join(poetry_lines).strip() if poetry_lines else None
    
    def _extract_text_content(self, response: str) -> Optional[str]:
        """Metin içeriğini çıkarır"""
        lines = response.split('\n')
        text_lines = []
        in_text = False
        
        for line in lines:
            line = line.strip()
            
            # Metin başlangıç işaretleri
            if any(keyword in line.lower() for keyword in ['metin:', 'text:', 'işte metin:', 'metin şu şekilde:']):
                in_text = True
                continue
            
            # Code bloklarını atla
            if line.startswith('```'):
                continue
            
            # Boş satırları atla (metin içinde değilse)
            if not line and not in_text:
                continue
            
            # Satırı ekle
            if in_text or self._is_text_line(line):
                text_lines.append(line)
                in_text = True
        
        return '\n'.join(text_lines).strip() if text_lines else None
    
    def _is_poetry_line(self, line: str) -> bool:
        """Satırın şiir satırı olup olmadığını kontrol eder"""
        if not line:
            return False
        
        # Çok kısa satırları atla
        if len(line) < 3:
            return False
        
        # Teknik terimleri içeren satırları atla
        technical_keywords = ['def ', 'class ', 'import ', 'from ', 'function', 'var ', 'let ', 'const ', '<', '>', 'http', 'www.']
        if any(keyword in line.lower() for keyword in technical_keywords):
            return False
        
        # Emojili veya sembollü satırları kabul et
        if any(char in line for char in ['❤️', '🌹', '🌸', '🌙', '⭐', '✨']):
            return True
        
        return True
    
    def _is_text_line(self, line: str) -> bool:
        """Satırın metin satırı olup olmadığını kontrol eder"""
        if not line:
            return False
        
        # Çok kısa satırları atla
        if len(line) < 3:
            return False
        
        # Teknik terimleri içeren satırları atla
        technical_keywords = ['def ', 'class ', 'import ', 'from ', 'function', 'var ', 'let ', 'const ', '<', '>', 'http', 'www.']
        if any(keyword in line.lower() for keyword in technical_keywords):
            return False
        
        return True
    
    def _extract_poetry_filename(self, response: str) -> Optional[str]:
        """Şiir için dosya adını çıkarır"""
        patterns = [
            r'şiir[^:]*[:\-]\s*([^\s]+\.txt)',
            r'poem[^:]*[:\-]\s*([^\s]+\.txt)',
            r'dosya[^:]*[:\-]\s*([^\s]+\.txt)',
        ]
        
        for pattern in patterns:
            match = re.search(pattern, response, re.IGNORECASE)
            if match:
                return match.group(1)
        
        return None
    
    def _extract_text_filename(self, response: str) -> Optional[str]:
        """Metin için dosya adını çıkarır"""
        patterns = [
            r'metin[^:]*[:\-]\s*([^\s]+\.txt)',
            r'text[^:]*[:\-]\s*([^\s]+\.txt)',
            r'dosya[^:]*[:\-]\s*([^\s]+\.txt)',
        ]
        
        for pattern in patterns:
            match = re.search(pattern, response, re.IGNORECASE)
            if match:
                return match.group(1)
        
        return None
