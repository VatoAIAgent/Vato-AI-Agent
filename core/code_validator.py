"""
Smart Code Validator for Vato AI Agent
Kod değişikliklerini doğrular ve hataları tespit eder
"""
import ast
import json
import re
import os
from typing import List, Optional, Any
from dataclasses import dataclass

@dataclass
class ValidationIssue:
    severity: str  # "error", "warning", "info"
    message: str
    line: Optional[int] = None
    column: Optional[int] = None
    code: str = ""
    suggestion: str = ""

@dataclass
class ActionValidationResult:
    is_valid: bool
    issues: List[ValidationIssue]

class CodeValidator:
    def __init__(self):
        self.python_keywords = {
            'def', 'class', 'if', 'else', 'elif', 'for', 'while', 'try', 'except', 
            'finally', 'with', 'import', 'from', 'as', 'return', 'yield', 'lambda',
            'global', 'nonlocal', 'assert', 'del', 'pass', 'break', 'continue',
            'and', 'or', 'not', 'in', 'is', 'None', 'True', 'False'
        }
    
    def validate_code(self, content: str, file_path: str) -> List[ValidationIssue]:
        """Kodu doğrular"""
        issues = []
        
        # Dil tespiti
        language = self._detect_language(file_path)
        
        # Dil spesifik validation
        if language == 'python':
            issues.extend(self._validate_python(content))
        elif language == 'javascript':
            issues.extend(self._validate_javascript(content))
        elif language == 'html':
            issues.extend(self._validate_html(content))
        elif language == 'css':
            issues.extend(self._validate_css(content))
        elif language == 'json':
            issues.extend(self._validate_json(content))
        elif language == 'php':
            issues.extend(self._validate_php(content))
        
        # Genel validation
        issues.extend(self._validate_general(content))
        
        return issues

    def validate_action(self, action: Any) -> ActionValidationResult:
        """Action doğrulaması için hafif uyumluluk katmanı."""
        issues: List[ValidationIssue] = []
        action_kind = getattr(action, 'action_type', None) or getattr(action, 'type', None)
        if action_kind is None and isinstance(action, dict):
            action_kind = action.get('action_type') or action.get('type')

        if isinstance(action_kind, str) and not action_kind.strip():
            issues.append(ValidationIssue(
                severity="warning",
                message="Action type is empty",
                suggestion="Provide a non-empty action type"
            ))

        return ActionValidationResult(
            is_valid=not any(issue.severity == "error" for issue in issues),
            issues=issues,
        )
    
    def _detect_language(self, file_path: str) -> str:
        """Dosya dilini tespit eder"""
        ext = os.path.splitext(file_path)[1].lower()
        language_map = {
            '.py': 'python',
            '.js': 'javascript',
            '.ts': 'typescript',
            '.jsx': 'javascript',
            '.tsx': 'typescript',
            '.html': 'html',
            '.htm': 'html',
            '.css': 'css',
            '.scss': 'css',
            '.sass': 'css',
            '.json': 'json',
            '.php': 'php'
        }
        return language_map.get(ext, 'text')
    
    def _validate_python(self, content: str) -> List[ValidationIssue]:
        """Python kodunu doğrular"""
        issues = []
        
        try:
            # AST parse et
            tree = ast.parse(content)
            
            # Syntax check
            issues.extend(self._check_python_syntax(tree))
            
            # Import check
            issues.extend(self._check_python_imports(tree))
            
            # Function/class check
            issues.extend(self._check_python_structure(tree))
            
        except SyntaxError as e:
            issues.append(ValidationIssue(
                severity="error",
                message=f"Syntax Error: {e.msg}",
                line=e.lineno,
                column=e.offset,
                code=content.split('\n')[e.lineno-1] if e.lineno else ""
            ))
        
        return issues
    
    def _check_python_syntax(self, tree: ast.AST) -> List[ValidationIssue]:
        """Python syntax kontrolü"""
        issues = []
        
        for node in ast.walk(tree):
            # Indentation kontrolü
            if isinstance(node, (ast.For, ast.While, ast.If, ast.With, ast.Try)):
                if hasattr(node, 'body') and not node.body:
                    issues.append(ValidationIssue(
                        severity="warning",
                        message=f"Empty {node.__class__.__name__.lower()} block",
                        line=getattr(node, 'lineno', None),
                        suggestion="Add 'pass' statement"
                    ))
        
        return issues

    def _validate_json(self, content: str) -> List[ValidationIssue]:
        """JSON içeriğini doğrular"""
        issues = []
        text = str(content or '').strip()
        if not text:
            return issues

        try:
            json.loads(text)
        except json.JSONDecodeError as e:
            code_line = ""
            try:
                code_line = text.splitlines()[max(0, (e.lineno or 1) - 1)]
            except Exception:
                code_line = ""
            issues.append(ValidationIssue(
                severity="error",
                message=f"Invalid JSON: {e.msg}",
                line=e.lineno,
                column=e.colno,
                code=code_line,
                suggestion="Use strict JSON without comments, trailing commas, or unquoted keys"
            ))
        return issues

    def _validate_php(self, content: str) -> List[ValidationIssue]:
        """PHP içeriğinde truncation/prompt leak benzeri kritik hataları doğrular"""
        issues = []
        text = str(content or '')
        lower = text.lower()

        suspicious_markers = [
            '[ara kısım kesildi]',
            '---last_output_tail---',
            'critical rules for continuation',
            '[system]',
            '[read_file_result]',
            '<call name=',
            '<parameter name=',
            'partial file recovered:',
            'validation rewrite allowed:',
        ]
        for marker in suspicious_markers:
            if marker in lower:
                issues.append(ValidationIssue(
                    severity="error",
                    message=f"Suspicious truncated/system content leaked into PHP file: {marker}",
                    suggestion="Rewrite the file with only valid PHP/HTML source code"
                ))
                break

        if '<?php' not in lower and ('$_session' in lower or 'password_hash' in lower or 'require_once' in lower):
            issues.append(ValidationIssue(
                severity="warning",
                message="PHP file appears to contain PHP logic without an opening <?php tag",
                suggestion="Add a proper PHP opening tag or rewrite the file as plain HTML"
            ))

        return issues
    
    def _check_python_imports(self, tree: ast.AST) -> List[ValidationIssue]:
        """Python import kontrolü"""
        issues = []
        
        imports = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    imports.append(alias.name)
            elif isinstance(node, ast.ImportFrom):
                module = node.module or ""
                for alias in node.names:
                    imports.append(f"{module}.{alias.name}")
        
        # Duplicate import check
        duplicate_imports = [imp for imp in set(imports) if imports.count(imp) > 1]
        for imp in duplicate_imports:
            issues.append(ValidationIssue(
                severity="warning",
                message=f"Duplicate import: {imp}",
                suggestion="Remove duplicate import"
            ))
        
        return issues
    
    def _check_python_structure(self, tree: ast.AST) -> List[ValidationIssue]:
        """Python yapı kontrolü"""
        issues = []
        
        # Function names
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef):
                # Naming convention
                if not re.match(r'^[a-z_][a-z0-9_]*$', node.name):
                    issues.append(ValidationIssue(
                        severity="warning",
                        message=f"Function name should follow snake_case: {node.name}",
                        line=node.lineno,
                        suggestion=f"Rename to: {self._to_snake_case(node.name)}"
                    ))
                
                # Docstring check
                if not ast.get_docstring(node):
                    issues.append(ValidationIssue(
                        severity="info",
                        message=f"Function {node.name} missing docstring",
                        line=node.lineno,
                        suggestion="Add docstring"
                    ))
            
            elif isinstance(node, ast.ClassDef):
                # Naming convention
                if not re.match(r'^[A-Z][a-zA-Z0-9]*$', node.name):
                    issues.append(ValidationIssue(
                        severity="warning",
                        message=f"Class name should follow PascalCase: {node.name}",
                        line=node.lineno,
                        suggestion=f"Rename to: {self._to_pascal_case(node.name)}"
                    ))
        
        return issues
    
    def _validate_javascript(self, content: str) -> List[ValidationIssue]:
        """JavaScript kodunu doğrular"""
        issues = []
        
        # Basic syntax checks
        lines = content.split('\n')
        for i, line in enumerate(lines, 1):
            line = line.strip()
            
            # Semicolon check
            if line and not line.startswith('//') and not line.startswith('/*'):
                if (line.endswith('{') or line.endswith('}') or 
                    line.endswith(',') or line.endswith(';') or
                    'function' in line or 'if' in line or 'for' in line):
                    continue
                
                if any(char in line for char in ['=', '+', '-', '*', '/']):
                    issues.append(ValidationIssue(
                        severity="warning",
                        message="Missing semicolon",
                        line=i,
                        code=line,
                        suggestion="Add semicolon at end of line"
                    ))
        
        return issues
    
    def _validate_html(self, content: str) -> List[ValidationIssue]:
        """HTML kodunu doğrular"""
        issues = []
        
        # Tag matching
        open_tags = re.findall(r'<(\w+)[^>]*>', content)
        close_tags = re.findall(r'</(\w+)>', content)
        
        # Self-closing tags
        self_closing = {'img', 'br', 'hr', 'input', 'meta', 'link', 'area', 'base', 'col', 'embed', 'source', 'track', 'wbr'}
        
        # Açık kalan tag'ları bul
        unclosed = []
        for tag in open_tags:
            tag_name = tag.split()[0]
            if tag_name not in self_closing and tag_name not in close_tags:
                unclosed.append(tag_name)
        
        for tag in unclosed:
            issues.append(ValidationIssue(
                severity="warning",
                message=f"Unclosed tag: <{tag}>",
                suggestion=f"Add </{tag}> closing tag"
            ))
        
        return issues
    
    def _validate_css(self, content: str) -> List[ValidationIssue]:
        """CSS kodunu doğrular"""
        issues = []
        
        # Basic CSS syntax
        lines = content.split('\n')
        for i, line in enumerate(lines, 1):
            line = line.strip()
            
            if not line or line.startswith('/*'):
                continue
            
            # Property ending with semicolon
            if ':' in line and not line.endswith(';') and not line.endswith('{'):
                issues.append(ValidationIssue(
                    severity="warning",
                    message="Missing semicolon",
                    line=i,
                    code=line,
                    suggestion="Add semicolon at end"
                ))
        
        return issues
    
    def _validate_general(self, content: str) -> List[ValidationIssue]:
        """Genel kod doğrulaması"""
        issues = []
        
        lines = content.split('\n')
        
        for i, line in enumerate(lines, 1):
            # Trailing whitespace
            if line.endswith(' ') or line.endswith('\t'):
                issues.append(ValidationIssue(
                    severity="info",
                    message="Trailing whitespace",
                    line=i,
                    suggestion="Remove trailing spaces"
                ))
            
            # Very long lines
            if len(line) > 120:
                issues.append(ValidationIssue(
                    severity="info",
                    message=f"Line too long ({len(line)} characters)",
                    line=i,
                    suggestion="Consider breaking this line"
                ))
        
        return issues
    
    def validate_edit(self, old_content: str, new_content: str, file_path: str) -> List[ValidationIssue]:
        """Edit işlemini doğrular"""
        issues = []
        
        # Yeni kodu doğrula
        issues.extend(self.validate_code(new_content, file_path))
        
        # Değişiklik analizi
        old_lines = old_content.split('\n')
        new_lines = new_content.split('\n')
        
        # Çok büyük değişiklik kontrolü
        line_diff = abs(len(new_lines) - len(old_lines))
        if line_diff > 100:
            issues.append(ValidationIssue(
                severity="warning",
                message=f"Large change: {line_diff} lines difference",
                suggestion="Consider breaking this into smaller changes"
            ))
        
        # Critical structure kontrolü
        if file_path.endswith('.py'):
            issues.extend(self._validate_python_edit(old_content, new_content))
        
        return issues
    
    def _validate_python_edit(self, old_content: str, new_content: str) -> List[ValidationIssue]:
        """Python edit'ini doğrular"""
        issues = []
        
        try:
            old_tree = ast.parse(old_content)
            new_tree = ast.parse(new_content)
            
            # Function/class silme kontrolü
            old_functions = {node.name for node in ast.walk(old_tree) if isinstance(node, ast.FunctionDef)}
            new_functions = {node.name for node in ast.walk(new_tree) if isinstance(node, ast.FunctionDef)}
            
            deleted_functions = old_functions - new_functions
            for func in deleted_functions:
                issues.append(ValidationIssue(
                    severity="warning",
                    message=f"Function deleted: {func}",
                    suggestion="Make sure this function is not used elsewhere"
                ))
            
            # Class silme kontrolü
            old_classes = {node.name for node in ast.walk(old_tree) if isinstance(node, ast.ClassDef)}
            new_classes = {node.name for node in ast.walk(new_tree) if isinstance(node, ast.ClassDef)}
            
            deleted_classes = old_classes - new_classes
            for cls in deleted_classes:
                issues.append(ValidationIssue(
                    severity="warning",
                    message=f"Class deleted: {cls}",
                    suggestion="Make sure this class is not used elsewhere"
                ))
                
        except SyntaxError:
            # Syntax error zaten validate_code'da tespit edildi
            pass
        
        return issues
    
    def _to_snake_case(self, name: str) -> str:
        """CamelCase'i snake_case'e çevirir"""
        s1 = re.sub('(.)([A-Z][a-z]+)', r'\1_\2', name)
        return re.sub('([a-z0-9])([A-Z])', r'\1_\2', s1).lower()
    
    def _to_pascal_case(self, name: str) -> str:
        """snake_case'i PascalCase'e çevirir"""
        return ''.join(word.capitalize() for word in name.split('_'))
    
    def get_quick_fixes(self, issue: ValidationIssue) -> List[str]:
        """Quick fix önerileri döndürür"""
        fixes = []
        
        if issue.suggestion:
            fixes.append(issue.suggestion)
        
        # Severity'e göre genel fix'ler
        if issue.severity == "error":
            fixes.append("Check syntax and fix errors")
        elif issue.severity == "warning":
            fixes.append("Review code quality")
        
        return fixes
