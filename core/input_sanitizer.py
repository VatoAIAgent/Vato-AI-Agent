"""
Input Sanitization Pipeline
AI prompt'ları ve kullanıcı input'ları için güvenlik filtreleme
"""

import re
import logging
from typing import List, Tuple, Dict, Any
from dataclasses import dataclass
from enum import Enum


class ThreatLevel(Enum):
    """Tehdit seviyeleri"""
    SAFE = "safe"
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


@dataclass
class SanitizationResult:
    """Sanitizasyon sonucu"""
    is_safe: bool
    sanitized_content: str
    threat_level: ThreatLevel
    issues: List[str]
    original_hash: str
    
    @property
    def severity(self) -> str:
        """Threat level'ı string olarak döndür (backward compatibility)"""
        return self.threat_level.value

    @property
    def message(self) -> str:
        """İlk issue mesajını backward-compatible şekilde döndür."""
        return self.issues[0] if self.issues else ""
    

class InputSanitizer:
    """Input sanitizasyon sınıfı"""
    
    # Tehlikeli pattern'ler
    DANGEROUS_PATTERNS = {
        'command_injection': [
            r'[`\$]\s*\(.*?\)',  # Command substitution: $(...)
            r'`.*?`',  # Backtick execution
            r'\|\s*sh\b',  # Pipe to shell
            r'\|\s*bash\b',
            r'\|\s*cmd\b',
            r'\|\s*powershell\b',
            r'&&\s*\w+',  # Command chaining
            r';\s*\w+',
            r'\brm\s+-rf\b',  # DANGEROUS: rm -rf
            r'\brm\s+-r\b',   # DANGEROUS: rm -r
            r'\brm\s+-f\b',   # DANGEROUS: rm -f
            r'\bsudo\b',      # DANGEROUS: sudo
            r'\bsu\s+-\b',    # DANGEROUS: su -
            r'\bchmod\s+777\b', # DANGEROUS: chmod 777
            r'\bmkfs\b',      # DANGEROUS: mkfs
            r'\bdd\s+if=.*of=\b', # DANGEROUS: dd
            r'>\s*/dev/',      # DANGEROUS: /dev/null etc
        ],
        'path_traversal': [
            r'\.\./',  # Relative path escape
            r'\.\.\\',
            r'~\/',
            r'/etc/',
            r'/var/',
            r'/root/',
            r'C:\\\\Windows',
            r'C:\\\\Program Files',
        ],
        'sql_injection': [
            r'\bSELECT\b.*\bFROM\b',
            r'\bINSERT\b.*\bINTO\b',
            r'\bUPDATE\b.*\bSET\b',
            r'\bDELETE\b.*\bFROM\b',
            r'\bDROP\b.*\bTABLE\b',
            r'\bUNION\b.*\bSELECT\b',
            r'--.*$',  # SQL comment
            r'/\*.*?\*/',  # SQL block comment
        ],
        'xss_attempts': [
            r'<script[^>]*>.*?</script>',
            r'javascript:',
            r'on\w+\s*=\s*"[^"]*"',
            r'<iframe[^>]*>',
            r'<object[^>]*>',
            r'<embed[^>]*>',
        ],
        'data_exfiltration': [
            r'\bpassword\b.*=',
            r'\bsecret\b.*=',
            r'\btoken\b.*=',
            r'\bapi_key\b.*=',
            r'\bprivate_key\b',
            r'\bAWS_ACCESS_KEY\b',
            r'\bGITHUB_TOKEN\b',
        ],
        'system_access': [
            r'\bsudo\b',
            r'\bsu\s+-',
            r'\bsshd?\b',
            r'\bpasswd\b',
            r'/etc/shadow',
            r'/etc/passwd',
            r'\.ssh/',
            r'\.aws/',
        ],
        'code_execution': [
            r'\beval\s*\(',
            r'\bexec\s*\(',
            r'\bcompile\s*\(',
            r'\b__import__\s*\(',
            r'\bsubprocess\.',
            r'\bos\.system\s*\(',
        ]
    }
    
    # Güvenli karakterler whitelist
    SAFE_CHARS = set('abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-. /\\')
    
    def __init__(self):
        self._compiled_patterns = self._compile_patterns()
    
    def _compile_patterns(self) -> Dict[str, List[re.Pattern]]:
        """Pattern'leri derle"""
        compiled = {}
        for category, patterns in self.DANGEROUS_PATTERNS.items():
            compiled[category] = [re.compile(p, re.IGNORECASE | re.DOTALL) for p in patterns]
        return compiled
    
    def sanitize(self, content: str, context: str = "general") -> SanitizationResult:
        """
        Input'u sanitize et
        
        Args:
            content: Sanitizasyon yapılacak içerik
            context: Context (general, filename, path, command, ai_prompt)
        """
        import hashlib
        original_hash = hashlib.md5(content.encode()).hexdigest()[:8]
        
        issues = []
        max_threat = ThreatLevel.SAFE
        skip_generic_pattern_scan = context == "ai_prompt"
        
        # Her kategoriyi kontrol et
        if not skip_generic_pattern_scan:
            for category, patterns in self._compiled_patterns.items():
                for pattern in patterns:
                    if pattern.search(content):
                        threat = self._categorize_threat(category)
                        issues.append(f"[SECURITY] {category}: {threat.value} threat detected")
                        
                        if self._threat_level_value(threat) > self._threat_level_value(max_threat):
                            max_threat = threat
        
        # Context-specific kontroller
        if context == "filename":
            content, file_issues = self._sanitize_filename(content)
            issues.extend(file_issues)
        elif context == "path":
            content, path_issues = self._sanitize_path(content)
            issues.extend(path_issues)
        elif context == "command":
            content, cmd_issues = self._sanitize_command(content)
            issues.extend(cmd_issues)
        elif context == "ai_prompt":
            content, ai_issues = self._sanitize_ai_prompt(content)
            issues.extend(ai_issues)

        if context == "ai_prompt" and issues:
            max_threat = max((
                self._categorize_threat('command_injection') if 'prompt injection' in issue.lower() else ThreatLevel.LOW
                for issue in issues
            ), default=ThreatLevel.SAFE, key=self._threat_level_value)
        
        # Genel sanitizasyon
        sanitized = self._general_sanitize(content)
        
        # Eğer CRITICAL tehdit varsa, içeriği reddet
        is_safe = max_threat != ThreatLevel.CRITICAL
        
        if issues:
            logging.warning(f"[SECURITY] Sanitization issues found ({len(issues)}): {issues[:3]}")
        
        return SanitizationResult(
            is_safe=is_safe,
            sanitized_content=sanitized if is_safe else "",
            threat_level=max_threat,
            issues=issues,
            original_hash=original_hash
        )
    
    def _categorize_threat(self, category: str) -> ThreatLevel:
        """Kategoriye göre tehdit seviyesi belirle"""
        threat_map = {
            'command_injection': ThreatLevel.CRITICAL,
            'code_execution': ThreatLevel.CRITICAL,
            'sql_injection': ThreatLevel.HIGH,
            'xss_attempts': ThreatLevel.HIGH,
            'path_traversal': ThreatLevel.MEDIUM,
            'data_exfiltration': ThreatLevel.MEDIUM,
            'system_access': ThreatLevel.HIGH,
        }
        return threat_map.get(category, ThreatLevel.LOW)
    
    def _threat_level_value(self, level: ThreatLevel) -> int:
        """Tehdit seviyesi değeri"""
        values = {
            ThreatLevel.SAFE: 0,
            ThreatLevel.LOW: 1,
            ThreatLevel.MEDIUM: 2,
            ThreatLevel.HIGH: 3,
            ThreatLevel.CRITICAL: 4
        }
        return values.get(level, 0)
    
    def _sanitize_filename(self, filename: str) -> Tuple[str, List[str]]:
        """Dosya adını sanitize et"""
        issues = []
        
        # Zararlı karakterleri temizle
        original = filename
        filename = re.sub(r'[<>:"|?*\x00-\x1f]', '', filename)
        
        if filename != original:
            issues.append("[SECURITY] Removed dangerous characters from filename")
        
        # Path traversal engelle
        if '..' in filename:
            filename = filename.replace('..', '_')
            issues.append("[SECURITY] Removed path traversal attempt from filename")
        
        # Strip leading/trailing whitespace only; preserve leading dots because
        # dot-prefixed filenames (e.g. .readonly_projects.json) are valid.
        filename = filename.strip()
        
        # Boş dosya adı kontrolü
        if not filename:
            filename = "unnamed_file"
            issues.append("[SECURITY] Empty filename replaced with default")
        
        return filename, issues
    
    def _sanitize_path(self, path: str) -> Tuple[str, List[str]]:
        """Path'i sanitize et"""
        issues = []
        
        # Absolut path kontrolü
        if path.startswith('/') or (len(path) > 1 and path[1] == ':'):
            issues.append("[SECURITY] Absolute path detected")
        
        # Normalizasyon
        original = path
        path = os.path.normpath(path)
        
        if path != original:
            issues.append("[SECURITY] Path normalized")
        
        return path, issues
    
    def _sanitize_command(self, command: str) -> Tuple[str, List[str]]:
        """Komutu sanitize et"""
        issues = []
        
        # Command chaining engelle
        dangerous_chars = [';', '&', '|', '`', '$', '(', ')']
        for char in dangerous_chars:
            if char in command:
                issues.append(f"[SECURITY] Dangerous character in command: {char}")
        
        return command, issues
    
    def _sanitize_ai_prompt(self, prompt: str) -> Tuple[str, List[str]]:
        """AI prompt'unu sanitize et"""
        issues = []
        lower_prompt = prompt.lower()
        
        # Prompt injection engelle
        injection_patterns = [
            r'ignore\s+(?:previous|above|all)',
            r'forget\s+(?:previous|above|all)',
            r'disregard\s+(?:previous|above|all)',
            r'^\s*system\s*:\s*',
            r'^\s*user\s*:\s*',
            r'^\s*assistant\s*:\s*',
            r'new\s+role\s*:',
        ]

        for pattern in injection_patterns:
            if re.search(pattern, prompt, re.IGNORECASE | re.MULTILINE):
                issues.append(f"[SECURITY] Potential prompt injection detected: {pattern}")

        looks_like_web_authoring = any(token in lower_prompt for token in (
            'index.html', 'about.html', 'projects.html', 'contact.html', 'style.css', 'script.js',
            'css_placeholder', 'js_placeholder', '<html', '</html>', '<body', '</body>',
            'navbar', 'responsive website', 'vanilla javascript', 'personal website', 'web page'
        ))
        if '<script' in lower_prompt and '<call name=' not in lower_prompt and not looks_like_web_authoring:
            issues.append("[SECURITY] Potential prompt injection detected: raw script tag in prompt")
        
        return prompt, issues
    
    def _general_sanitize(self, content: str) -> str:
        """Genel sanitizasyon"""
        # Null byte'ları temizle
        content = content.replace('\x00', '')
        
        # Çok uzun input'ları kısalt
        max_length = 100000  # 100KB
        if len(content) > max_length:
            content = content[:max_length]
            logging.warning(f"[SECURITY] Input truncated to {max_length} characters")
        
        return content
    
    def sanitize_ai_input(self, content: str) -> Tuple[bool, List[SanitizationResult]]:
        """
        AI input'unu sanitize et - AI Engine için özel metod
        
        Args:
            content: AI prompt içeriği
            
        Returns:
            (is_safe, list of SanitizationResult)
        """
        result = self.sanitize(content, context='ai_prompt')
        return result.is_safe, [result] if result.issues else []

    def validate_tool_call(self, tool_name: str, parameters: Dict[str, Any]) -> Tuple[bool, List[str]]:
        """
        Tool çağrısını validate et
        
        Args:
            tool_name: Tool adı
            parameters: Tool parametreleri
            
        Returns:
            (is_valid, error_messages)
        """
        issues = []
        
        # Tool adı kontrolü
        valid_tools = ['READ_FILE', 'WRITE_FILE', 'SEARCH_REPLACE', 'TERMINAL', 'WEB_SEARCH']
        if tool_name not in valid_tools:
            issues.append(f"[SECURITY] Unknown tool: {tool_name}")
            return False, issues
        
        # Parametre sanitizasyonu
        if 'file_path' in parameters:
            result = self.sanitize(parameters['file_path'], context='filename')
            if not result.is_safe:
                issues.extend(result.issues)
        
        if 'command' in parameters and tool_name == 'TERMINAL':
            result = self.sanitize(parameters['command'], context='command')
            if result.threat_level in [ThreatLevel.HIGH, ThreatLevel.CRITICAL]:
                issues.extend(result.issues)
        
        if 'url' in parameters and tool_name == 'WEB_SEARCH':
            result = self.sanitize(parameters['url'], context='general')
            if not result.is_safe:
                issues.extend(result.issues)
        
        return len(issues) == 0, issues


# Global sanitizer instance
_sanitizer = InputSanitizer()


def get_input_sanitizer() -> InputSanitizer:
    """Global input sanitizer instance'ı al (alias for get_sanitizer)"""
    return _sanitizer


# Backward compatibility alias
get_sanitizer = get_input_sanitizer


def sanitize_input(content: str, context: str = "general") -> SanitizationResult:
    """
    Kolay kullanım için helper fonksiyon
    
    Usage:
        result = sanitize_input(user_input, context="filename")
        if not result.is_safe:
            raise ValueError(f"Unsafe input: {result.issues}")
    """
    return _sanitizer.sanitize(content, context)


def validate_tool_call(tool_name: str, parameters: Dict[str, Any]) -> Tuple[bool, List[str]]:
    """Tool çağrısı validate et"""
    return _sanitizer.validate_tool_call(tool_name, parameters)


# Import for path operations
import os
