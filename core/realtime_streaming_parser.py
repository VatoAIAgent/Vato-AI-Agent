"""
Real-time Streaming Parser - AI konuşurken dosya oluşturur
"""

import re
import base64
import logging
from typing import List, Dict, Any, Optional
from dataclasses import dataclass
from enum import Enum

class CommandType(Enum):
    CREATE = "create"
    EDIT = "edit"
    DELETE = "delete"

@dataclass
class StreamingCommand:
    """Streaming command structure"""
    command_type: str
    file_path: str
    content: str
    confidence: float = 0.0
    chunk_position: int = 0

class RealTimeStreamingParser:
    """Real-time streaming parser - AI konuşurken çalışır"""
    
    def __init__(self):
        self.active_commands: dict[str, StreamingCommand] = {}  # Aktif komutlar
        self.pending_commands: list[StreamingCommand] = []
        self.completed_commands: list[StreamingCommand] = []  # Tamamlanan komutlar
        self.buffer = ""  # Akış buffer'ı
        self.should_stop = False  # 🆕 Durdurma sinyali
        
        # 🆕 STOP phrases - AI'ın durması gereken sinyaller
        self.stop_phrases = [
            '<ALL_TASKS_COMPLETED>',
            '</ALL_TASKS_COMPLETED>',
            'ALL_TASKS_COMPLETED',
            '🛑 AI generation stopped',
            'All tasks completed successfully'
        ]
        
        # Real-time pattern'ler - DAHA AKILLI
        self.patterns = {
            'xml_call_start': re.compile(r'<(?:call|invoke)\s+name=["\']([^"\']+)["\']>', re.IGNORECASE),
            'xml_param_start': re.compile(r'<parameter\s+name=["\']([^"\']+)["\']>', re.IGNORECASE),
            'xml_param_end': re.compile(r'</parameter>', re.IGNORECASE),
            'xml_call_end': re.compile(r'</(?:call|invoke)>', re.IGNORECASE),
            'xml_thought_start': re.compile(r'<thought>', re.IGNORECASE),
            'xml_thought_end': re.compile(r'</thought>', re.IGNORECASE),
            'file_creation': re.compile(r'(?:oluşturuyorum|yazıyorum|kaydediyorum|creating|writing|saving)\s+(?:için|for)?\s*([a-zA-Z0-9_\-./\\]+\.[a-zA-Z0-9]{1,8})', re.IGNORECASE),
            'html_creation': re.compile(r'(?:html|web|sayfa).*?(?:oluşturuyorum|yazıyorum|kaydediyorum|creating|writing|saving)\s+(?:için|for)?\s*([a-zA-Z0-9_\-./\\]+\.html)', re.IGNORECASE),
            'css_creation': re.compile(r'(?:css|style|stil).*?(?:oluşturuyorum|yazıyorum|kaydediyorum|creating|writing|saving)\s+(?:için|for)?\s*([a-zA-Z0-9_\-./\\]+\.css)', re.IGNORECASE),
            'js_creation': re.compile(r'(?:javascript|js|script).*?(?:oluşturuyorum|yazıyorum|kaydediyorum|creating|writing|saving)\s+(?:için|for)?\s*([a-zA-Z0-9_\-./\\]+\.(js|ts))', re.IGNORECASE),
            'file_mention': re.compile(r'(?<!\w)([a-zA-Z0-9_\-./\\]+\.(html|css|js|py|json|md|txt|log|cfg|ini|yaml|yml|xml|csv|env|gitignore|dockerfile))(?!\w)', re.IGNORECASE),  # 🎯 Non-validation dosyaları eklendi
            'action_start': re.compile(r'(?:ilk adım|adım|şimdi|şimdi|first step|step|now)\s+(?:olarak|as)?', re.IGNORECASE),
        }
    
    def _is_inside_code_block(self, text: str, position: int) -> bool:
        """Pozisyonun code block içinde olup olmadığını kontrol et"""
        # Text'i baştan pozisyona kadar olan kısmı al
        text_before = text[:position]
        # ``` sayısını say (tek sayı ise code block içindedir)
        code_block_markers = text_before.count('```')
        return code_block_markers % 2 == 1
    
    def _is_inside_html_tag(self, text: str, position: int) -> bool:
        """Pozisyonun HTML etiketi içinde olup olmadığını kontrol et"""
        # Text'i baştan pozisyona kadar olan kısmı al ve son < işaretini bul
        text_before = text[:position]
        last_open = text_before.rfind('<')
        last_close = text_before.rfind('>')
        
        # Eğer son < >'dan sonra ise ve pozisyondan sonra > varsa HTML içindedir
        if last_open > last_close:
            text_after = text[position:]
            next_close = text_after.find('>')
            if next_close != -1:
                return True
        return False
    
    def _is_technology_name(self, filename: str) -> bool:
        """Dosya adının popüler bir teknoloji/framework adı olup olmadığını kontrol et"""
        # Noktadan önceki kısmı al (örn: Node.js -> node)
        name_without_ext = filename.lower().split('.')[0] if '.' in filename else filename.lower()
        
        # Popüler teknoloji/framework adları
        tech_names = [
            'node', 'react', 'vue', 'angular', 'express', 'next', 'nuxt', 'nest',
            'd3', 'three', 'chart', 'jquery', 'bootstrap', 'tailwind', 'sass',
            'typescript', 'webpack', 'vite', 'rollup', 'parcel', 'babel', 'eslint',
            'prettier', 'npm', 'yarn', 'pnpm', 'npx', 'git', 'github', 'gitlab',
            'firebase', 'supabase', 'mongodb', 'mysql', 'postgresql', 'sqlite',
            'redis', 'docker', 'kubernetes', 'aws', 'azure', 'gcp', 'vercel',
            'netlify', 'heroku', 'cloudflare', 'stripe', 'paypal', 'twilio',
            'lodash', 'moment', 'dayjs', 'axios', 'fetch', 'redux', 'mobx',
            'zustand', 'recoil', 'graphql', 'apollo', 'prisma', 'sequelize',
            'mongoose', 'typeorm', 'electron', 'reactnative', 'flutter', 'dart',
            'kotlin', 'swift', 'go', 'rust', 'ruby', 'rails', 'django', 'flask',
            'fastapi', 'laravel', 'symfony', 'spring', 'dotnet', 'csharp',
            'visualstudio', 'vscode', 'atom', 'sublime', 'vim', 'neovim',
            'emacs', 'postman', 'insomnia', 'figma', 'sketch', 'adobe',
            'photoshop', 'illustrator', 'premiere', 'aftereffects', 'blender',
            'unity', 'unreal', 'godot', 'php', 'python', 'java', 'cpp', 'c++',
            'javascript', 'js', 'html5', 'css3', 'es6', 'es7', 'es8', 'es9',
            'es2015', 'es2016', 'es2017', 'es2018', 'es2019', 'es2020',
            'material', 'mui', 'ant', 'chakra', 'semantic', 'bulma', 'foundation',
            'backbone', 'ember', 'svelte', 'solid', 'alpine', 'htmx', 'preact',
            'inferno', 'lit', 'polymer', 'angularjs', 'vuex', 'pinia', 'router',
            'vue-router', 'react-router', 'redux-saga', 'redux-thunk', 'mobx',
            'rxjs', 'xstate', 'formik', 'reacthook', 'query', 'swr', 'urql',
            'styled', 'emotion', 'jss', 'aphrodite', 'radium', 'glamor',
            'gatsby', 'gridsome', 'nuxtjs', 'nextjs', 'remix', 'solidstart',
            'astro', 'eleventy', 'hugo', 'jekyll', 'hexo', 'vuepress', 'docusaurus',
            'storybook', 'chromatic', 'percy', 'cypress', 'playwright', 'puppeteer',
            'selenium', 'jest', 'mocha', 'chai', 'jasmine', 'vitest', 'ava', 'tap',
            'karma', 'cucumber'  # Test framework'leri
        ]
        
        return name_without_ext in tech_names
    
    def _is_valid_filename(self, filename: str, buffer_context: str = "", match_start: int = 0) -> bool:
        """Geçerli dosya adı kontrolü - NON-VALIDATION DOSYALARI İÇİN ESNEK"""
        if not filename:
            return False
        
        # Eğer match code block içindeyse ignore et
        if buffer_context and self._is_inside_code_block(buffer_context, match_start):
            return False
        
        # Eğer match HTML etiketi içindeyse ignore et
        if buffer_context and self._is_inside_html_tag(buffer_context, match_start):
            return False
        
        # Temizle
        filename = filename.strip('*`[](){}<>').replace('\\', '/')
        if not filename or '//' in filename:
            return False
        path_parts = [part for part in filename.split('/') if part]
        if not path_parts or any(part in {'.', '..'} for part in path_parts):
            return False
        basename = path_parts[-1]
        if '.' not in basename:
            return False
        
        # NON-VALIDATION DOSYALARI İÇİN BASİT KONTROL
        non_validation_exts = ['txt', 'log', 'cfg', 'ini', 'yaml', 'yml', 'xml', 'csv', 'env', 'gitignore', 'dockerfile']
        file_ext = basename.split('.')[-1].lower() if '.' in basename else ''
        
        if file_ext in non_validation_exts:
            # Sadece basit karakter kontrolü yap
            return len(filename) > 1 and not any(char in filename for char in ['<', '>', ':', '"', '|', '?', '*'])
        
        # Popüler teknoloji/framework adları mı kontrol et (sadece validation dosyaları için)
        if self._is_technology_name(basename):
            return False
        
        # HTML/CSS içerik kontrolü - eğer HTML içinde geçiyorsa ignore et (sadece validation dosyaları için)
        html_indicators = ['<', '>', '=', 'style=', 'class=', 'id=', 'href=', 'src=', 'var(', '--', 'color:', 'font-', 'text-', 'bg-', 'data-', 'aria-', 'role=', 'alt=', 'title=', 'http', 'https://', 'www.', '.com', '.org', '.net', 'placeholder']
        if any(indicator in filename.lower() for indicator in html_indicators):
            return False
        
        # Geçersiz karakterler (sadece validation dosyaları için katı)
        invalid_chars = ['<', '>', ':', '"', '|', '?', '*', 'href=', 'src=', 'class=', 'id=', 'text-', 'bg-', 'font-', 'data-', 'aria-', 'role=']
        if any(char in filename for char in invalid_chars):
            return False
        
        # Sadece alfanumerik ve geçerli karakterler (sadece validation dosyaları için)
        pattern = r'^[a-zA-Z0-9_\-./]+\.[a-zA-Z0-9]{1,8}$'
        return bool(re.match(pattern, filename))
    
    def _process_xml_chunk(self, chunk: str, chunk_position: int) -> List[StreamingCommand]:
        """XML formatındaki chunk'ları işler - Base64 destekli"""
        commands = []
        
        # XML Call Start
        call_match = self.patterns['xml_call_start'].search(self.buffer)
        if call_match:
            tool_name = call_match.group(1).upper()
            call_end_match = self.patterns["xml_call_end"].search(self.buffer, call_match.end())
            if not call_end_match:
                return []
            inner_call = self.buffer[call_match.end() : call_end_match.start()]
            
            # Tüm parametreleri bul
            params = {}
            param_matches = list(self.patterns['xml_param_start'].finditer(inner_call))
            
            for param_match in param_matches:
                param_name = param_match.group(1)
                param_end = inner_call.find('</parameter>', param_match.end())
                
                if param_end != -1:
                    param_value = inner_call[param_match.end():param_end].strip()
                    
                    # 🆕 Base64 decode desteği - profesyonel çözüm
                    if param_value.startswith('[BASE64:') and param_value.endswith(']'):
                        try:
                            # [BASE64:...] formatını parse et
                            encoded = param_value[8:-1]  # [BASE64: ve ]'yi kaldır
                            param_value = base64.b64decode(encoded).decode('utf-8')
                        except Exception:
                            # Decode hatası olursa raw değeri kullan
                            pass
                    
                    params[param_name] = param_value
            
            # WRITE_FILE için
            if tool_name == "WRITE_FILE" and 'file_path' in params and 'content' in params:
                file_path = params['file_path']
                content = params.get('content', '')
                invalid_content = bool(isinstance(content, str) and content.startswith('[BASE64:') and not content.endswith(']'))
                
                if not invalid_content and file_path not in self.active_commands:
                    cmd = StreamingCommand("create", file_path, content, 1.0, chunk_position)
                    self.active_commands[file_path] = cmd
                    commands.append(cmd)
            
            # ask_user_option için
            elif tool_name == "ASK_USER_OPTION" and 'question' in params and 'options' in params:
                # Interactive seçenekleri işle - content artık decode edilmiş
                question = params.get('question', '')
                options = params.get('options', '')
                invalid_question = bool(isinstance(question, str) and question.startswith('[BASE64:') and not question.endswith(']'))
                invalid_options = bool(isinstance(options, str) and options.startswith('[BASE64:') and not options.endswith(']'))
                # Bu bilgileri command olarak kaydet
                if not invalid_question and not invalid_options:
                    cmd = StreamingCommand(
                        command_type="interactive",
                        file_path="ask_user_option",
                        content=f"Q:{question}\nOPTS:{options}",
                        confidence=1.0,
                        chunk_position=chunk_position
                    )
                    commands.append(cmd)

            elif tool_name == "SEARCH_REPLACE" and 'file_path' in params and 'search' in params and 'replace' in params:
                file_path = params['file_path']
                search_text = params.get('search', '')
                replace_text = params.get('replace', '')
                invalid_search = bool(isinstance(search_text, str) and search_text.startswith('[BASE64:') and not search_text.endswith(']'))
                invalid_replace = bool(isinstance(replace_text, str) and replace_text.startswith('[BASE64:') and not replace_text.endswith(']'))
                content = f"SEARCH:{search_text}\nREPLACE:{replace_text}"
                dedupe_key = f"SEARCH_REPLACE::{file_path}::{len(content)}::{content[:32]}"
                if not invalid_search and not invalid_replace and dedupe_key not in self.active_commands:
                    cmd = StreamingCommand("edit", file_path, content, 1.0, chunk_position)
                    self.active_commands[dedupe_key] = cmd
                    commands.append(cmd)

            self.buffer = self.buffer[call_end_match.end() :]
        
        return commands

    def process_chunk(self, chunk: str, chunk_position: int = 0) -> List[StreamingCommand]:
        """Her chunk'ı gerçek zamanlı işler"""
        commands = []
        
        # Buffer'a ekle
        self.buffer += chunk
        
        # 🆕 STOP phrase kontrolü - AI'ın durması gereken sinyalleri kontrol et
        if not self.should_stop:
            buffer_lower = self.buffer.upper()
            for phrase in self.stop_phrases:
                if phrase.upper() in buffer_lower:
                    self.should_stop = True
                    logging.info(f"🛑 STOP PHRASE DETECTED: {phrase}")
                    break
        
        # 1. XML Call'ları işle (ÖNCELİKLİ)
        while True:
            before = self.buffer
            xml_commands = self._process_xml_chunk("", chunk_position)
            if xml_commands:
                commands.extend(xml_commands)
            if self.buffer == before:
                break
        has_xml_start = bool(self.patterns['xml_call_start'].search(self.buffer))
        has_xml_end = bool(self.patterns['xml_call_end'].search(self.buffer))
        if has_xml_start and not has_xml_end:
            return commands
        
        # Buffer'ı temizle (çok büyük olmasın)
        if len(self.buffer) > 5000:
            self.buffer = self.buffer[-2000:]
        
        # 2. Dosya oluşturma pattern'lerini ara (Geriye dönük uyumluluk)
        creation_matches = self.patterns['file_creation'].finditer(self.buffer)
        for match in creation_matches:
            file_path = match.group(1).strip('*`[]')
            match_start = match.start()
            if not self._is_valid_filename(file_path, self.buffer, match_start):
                continue
            if file_path not in self.active_commands:
                command = StreamingCommand("create", file_path, "", 0.8, chunk_position)
                self.active_commands[file_path] = command
                commands.append(command)
        
        # 2. Spesifik dosya tipleri için ara
        html_matches = self.patterns['html_creation'].finditer(self.buffer)
        for match in html_matches:
            file_path = match.group(1).strip('*`[]')
            match_start = match.start()
            if not self._is_valid_filename(file_path, self.buffer, match_start):
                continue
            if file_path not in self.active_commands:
                command = StreamingCommand(
                    command_type="create",
                    file_path=file_path,
                    content="",
                    confidence=0.9,
                    chunk_position=chunk_position
                )
                self.active_commands[file_path] = command
                commands.append(command)
        
        css_matches = self.patterns['css_creation'].finditer(self.buffer)
        for match in css_matches:
            file_path = match.group(1).strip('*`[]')
            match_start = match.start()
            if not self._is_valid_filename(file_path, self.buffer, match_start):
                continue
            if file_path not in self.active_commands:
                command = StreamingCommand(
                    command_type="create",
                    file_path=file_path,
                    content="",
                    confidence=0.9,
                    chunk_position=chunk_position
                )
                self.active_commands[file_path] = command
                commands.append(command)
        
        js_matches = self.patterns['js_creation'].finditer(self.buffer)
        for match in js_matches:
            file_path = match.group(1).strip('*`[]')
            match_start = match.start()
            if not self._is_valid_filename(file_path, self.buffer, match_start):
                continue
            if file_path not in self.active_commands:
                command = StreamingCommand(
                    command_type="create",
                    file_path=file_path,
                    content="",
                    confidence=0.9,
                    chunk_position=chunk_position
                )
                self.active_commands[file_path] = command
                commands.append(command)
        
        # 3. Dosya mention'larını ara (daha az confidence)
        file_mentions = self.patterns['file_mention'].finditer(self.buffer)
        for match in file_mentions:
            file_path = match.group(1)
            match_start = match.start()
            
            # Dosya adı validasyonu - buffer context ile
            if not self._is_valid_filename(file_path, self.buffer, match_start):
                continue
            
            # Eğer daha önce oluşturulmadıysa
            if file_path not in self.active_commands and file_path not in [cmd.file_path for cmd in self.completed_commands]:
                command = StreamingCommand(
                    command_type="create",
                    file_path=file_path,
                    content="",
                    confidence=0.6,
                    chunk_position=chunk_position
                )
                
                self.active_commands[file_path] = command
                commands.append(command)
        
        return commands
    
    def update_command_content(self, file_path: str, content: str):
        """Komut içeriğini günceller - CONTENT-TYPE VALIDATION"""
        if file_path in self.active_commands:
            # 🎯 Content-type validation - yanlış içeriği engelle
            file_ext = file_path.split('.')[-1].lower() if '.' in file_path else ''
            
            # CSS içeriği JS dosyasına gitmesin
            if file_ext == 'js' and self._is_css_content(content):
                return False  # CSS'i JS dosyasına yazma
                
            # JS içeriği CSS dosyasına gitmesin  
            elif file_ext == 'css' and self._is_js_content(content):
                return False  # JS'i CSS dosyasına yazma
                
            # HTML içeriği CSS/JS dosyasına gitmesin
            elif file_ext in ['css', 'js'] and self._is_html_content(content):
                return False  # HTML'i CSS/JS dosyasına yazma
                
            self.active_commands[file_path].content += content
            return True
        return False
    
    def _is_css_content(self, content: str) -> bool:
        """İçeriğin CSS olup olmadığını kontrol eder"""
        css_indicators = ['{', '}', ':', ';', 'color:', 'background:', 'margin:', 'padding:', 'border:', 'font-', 'text-', 'display:', 'position:', 'width:', 'height:', '@media', '@import', '@font-face']
        content_lower = content.lower()
        return sum(1 for indicator in css_indicators if indicator in content_lower) >= 3
    
    def _is_js_content(self, content: str) -> bool:
        """İçeriğin JavaScript olup olmadığını kontrol eder"""
        js_indicators = ['function', 'var ', 'let ', 'const ', 'if (', 'for (', 'while (', 'return ', '=>', '{', '}', 'document.', 'window.', 'console.', 'addEventListener', 'querySelector', 'getElementById']
        content_lower = content.lower()
        return sum(1 for indicator in js_indicators if indicator in content_lower) >= 3
    
    def _is_html_content(self, content: str) -> bool:
        """İçeriğin HTML olup olmadığını kontrol eder"""
        html_indicators = ['<html', '<head', '<body', '<div', '<span', '<p>', '<a ', '<img', '<script', '<link', '<meta', '<title', '<!doctype', '</html>', '</head>', '</body>', '</div>', '</span>', '</p>', '</a>', '</script>', '</link>']
        content_lower = content.lower()
        return sum(1 for indicator in html_indicators if indicator in content_lower) >= 3
    
    def get_command_content(self, file_path: str) -> str:
        """Komut içeriğini al"""
        if file_path in self.active_commands:
            return self.active_commands[file_path].content
        return ""
    
    def complete_command(self, file_path: str):
        """Komutu tamamlar"""
        if file_path in self.active_commands:
            command = self.active_commands.pop(file_path)
            self.completed_commands.append(command)
            return command
        return None
    
    def get_pending_commands(self) -> List[StreamingCommand]:
        """Bekleyen komutları döndürür"""
        return list(self.active_commands.values())
    
    def get_completed_commands(self) -> List[StreamingCommand]:
        """Tamamlanan komutları döndürür"""
        return self.completed_commands
    
    def reset(self):
        """Parser'ı sıfırlar"""
        self.active_commands.clear()
        self.completed_commands.clear()
        self.buffer = ""


class StreamingCallExtractor:
    """Streaming sırasında tamamlanan XML tool call'ları tespit eder.
    
    İki ana işlev:
    1. extract_new_complete_calls(): Yeni tamamlanan <call>...</call> bloklarını bulur
    2. extract_partial_write_file(): Truncation'da kesilmiş WRITE_FILE içeriğini kurtarır
    """
    
    def __init__(self):
        self._executed_end_positions = set()
        self._call_pattern = re.compile(
            r'<(?:call|invoke)\s+name=["\']([^"\']+)["\']>(.*?)</(?:call|invoke)>',
            re.DOTALL | re.IGNORECASE
        )
        # DeepSeek v4/v4-flash sometimes emits <｜｜DSML｜｜ name="..."> instead of <parameter name="...">.
        self._param_pattern = re.compile(
            r'<(?:parameter|｜｜DSML｜｜)\s+name=["\']([^"\']+)["\']>(.*?)(?=</parameter>|</｜｜DSML｜｜>|<(?:parameter|｜｜DSML｜｜)\s+name=|</(?:call|invoke)>|$)',
            re.DOTALL | re.IGNORECASE
        )
    
    def reset(self):
        """State'i sıfırla (yeni task başlangıcında çağrılır)"""
        self._executed_end_positions.clear()
    
    def _parse_params(self, inner_content: str) -> dict:
        """XML call içindeki parametreleri parse et"""
        params = {}
        for pm in self._param_pattern.finditer(inner_content):
            pname = pm.group(1)
            pvalue = pm.group(2).strip()
            # CDATA handling
            cdata_m = re.search(r'<!\[CDATA\[(.*?)\]\]>', pvalue, re.DOTALL)
            if cdata_m:
                pvalue = cdata_m.group(1).strip()
            # Base64 handling
            if pvalue.startswith('[BASE64:') and pvalue.endswith(']'):
                try:
                    pvalue = base64.b64decode(pvalue[8:-1]).decode('utf-8')
                except Exception:
                    pass
            params[pname] = pvalue
        return params
    
    def extract_new_complete_calls(self, full_response: str) -> list:
        """Henüz işlenmemiş, tamamlanmış <call>...</call> bloklarını bul.
        
        Returns: list of dict {'tool_name': str, 'params': dict, 'end_pos': int}
        """
        new_calls = []
        for match in self._call_pattern.finditer(full_response):
            end_pos = match.end()
            if end_pos in self._executed_end_positions:
                continue
            self._executed_end_positions.add(end_pos)
            new_calls.append({
                'tool_name': match.group(1).upper(),
                'params': self._parse_params(match.group(2)),
                'end_pos': end_pos
            })
        return new_calls
    
    def extract_partial_write_file(self, full_response: str) -> Optional[Dict[str, Any]]:
        """Truncation'da kesilmiş WRITE_FILE call'ından kısmi içerik kurtarır.
        
        Returns: {'file_path': str, 'content': str, 'is_partial': True} veya None
        """
        # Son açılmış WRITE_FILE call'ını bul
        opens = list(re.finditer(
            r'<(?:call|invoke)\s+name=["\']WRITE_FILE["\']>',
            full_response, re.IGNORECASE
        ))
        if not opens:
            return None
        
        last_open = opens[-1]
        remaining = full_response[last_open.start():]
        
        # Eğer </call> veya </invoke> varsa tamamlanmış demek (zaten extract_new_complete_calls tarafından handle ediliyor)
        if re.search(r'</(?:call|invoke)>', remaining, re.IGNORECASE):
            return None
        
        # file_path parametresini çıkar
        fp_match = re.search(
            r'<parameter\s+name=["\']file_path["\']>(.*?)(?:</parameter>|<parameter\s+name=)',
            remaining, re.DOTALL | re.IGNORECASE
        )
        if not fp_match:
            return None
        file_path = fp_match.group(1).strip()
        
        # content parametresini çıkar (kesilmiş olabilir)
        content_match = re.search(
            r'<parameter\s+name=["\']content["\']>(.*)',
            remaining, re.DOTALL | re.IGNORECASE
        )
        if not content_match:
            return None
        
        content = content_match.group(1)
        
        # CDATA handling
        if '<![CDATA[' in content:
            cdata_start = content.find('<![CDATA[') + len('<![CDATA[')
            cdata_end = content.find(']]>')
            if cdata_end > cdata_start:
                content = content[cdata_start:cdata_end]
            else:
                content = content[cdata_start:]  # CDATA kapanmamış — kesilmiş
        
        # Sonundaki XML artıklarını temizle
        content = re.sub(r'</parameter>\s*$', '', content)
        content = re.sub(r'<parameter\s+name=.*$', '', content, flags=re.DOTALL)
        content = content.rstrip()
        
        if not content or len(content) < 20:
            return None
        
        return {
            'file_path': file_path,
            'content': content,
            'is_partial': True
        }


# Test
if __name__ == "__main__":
    print("🧪 Real-time Streaming Parser Test")
    print("=" * 50)
    
    parser = RealTimeStreamingParser()
    
    # Test chunks
    test_chunks = [
        "İlk adım olarak ",
        "**HTML** dosyasını oluşturuyorum. ",
        "index.html dosyasını oluşturuyorum. ",
        "Bu dosya modern bir web sitesi olacak. ",
        "Şimdi de CSS dosyasını hazırlayacağım. ",
        "style.css dosyasını oluşturuyorum...",
        "JavaScript de ekleyeceğim.",
        "script.js dosyasını oluşturuyorum."
    ]
    
    for i, chunk in enumerate(test_chunks, 1):
        print(f"\n📦 Chunk {i}: '{chunk}'")
        commands = parser.process_chunk(chunk, i)
        if commands:
            print(f"🎯 Commands detected: {len(commands)}")
            for cmd in commands:
                print(f"   - {cmd.command_type}: {cmd.file_path} (confidence: {cmd.confidence})")
        else:
            print("❌ No commands detected")
    
    print("\n📊 Final Results:")
    print(f"   Pending commands: {len(parser.get_pending_commands())}")
    print(f"   Completed commands: {len(parser.get_completed_commands())}")
    
    for cmd in parser.get_pending_commands():
        print(f"   - {cmd.command_type}: {cmd.file_path}")
