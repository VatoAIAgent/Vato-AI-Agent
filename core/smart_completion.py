"""
Sprint 2: Code Completion System
Intelligent context-aware code completion
"""

import re
from typing import Dict, List, Optional, Tuple, Any
from dataclasses import dataclass, field
from collections import defaultdict

@dataclass
class CompletionCodeContext:
    """Code context information"""
    file_path: str
    position: int
    current_line: str
    line_number: int
    column_number: int
    surrounding_lines: List[str]
    function_scope: Optional[str] = None
    class_scope: Optional[str] = None
    variable_scope: List[str] = field(default_factory=list)
    import_statements: List[str] = field(default_factory=list)
    type_hints: Dict[str, str] = field(default_factory=dict)
    project_context: Dict[str, Any] = field(default_factory=dict)

@dataclass
class CompletionSuggestion:
    """Code completion suggestion"""
    text: str
    type: str  # variable, function, class, import, keyword
    confidence: float
    priority: int
    description: str
    insert_text: str
    documentation: str = ""
    context_relevance: float = 0.0

class ContextAnalyzer:
    """Advanced code context analyzer"""
    
    def __init__(self):
        self.language_patterns = {
            'python': {
                'function_def': r'def\s+(\w+)\s*\(',
                'class_def': r'class\s+(\w+)',
                'import': r'import\s+(\w+)|from\s+(\w+)\s+import',
                'variable': r'(\w+)\s*=',
                'type_hint': r'(\w+)\s*:\s*(\w+)',
                'method_call': r'(\w+)\.(\w+)\s*\('
            },
            'javascript': {
                'function_def': r'function\s+(\w+)|const\s+(\w+)\s*=\s*\(',
                'class_def': r'class\s+(\w+)',
                'import': r'import.*from\s+[\'"](\w+)[\'"]',
                'variable': r'(const|let|var)\s+(\w+)\s*=',
                'method_call': r'(\w+)\.(\w+)\s*\('
            },
            'html': {
                'tag': r'<(\w+)',
                'attribute': r'(\w+)="',
                'class': r'class="([^"]*)"',
                'id': r'id="([^"]*)"'
            },
            'css': {
                'selector': r'([.#\w-]+)\s*\{',
                'property': r'(\w+):\s*',
                'class': r'\.(\w+)',
                'id': r'#(\w+)'
            }
        }
    
    def analyze_context(self, code: str, position: int, file_path: str) -> CompletionCodeContext:
        """Kod context'ini analiz et"""
        lines = code.split('\n')
        line_number = code[:position].count('\n')
        # Satır başındaki offset'i hesapla. İlk satırda \n yoktur;
        # diğer satırlarda önceki satırların toplamı + aralarındaki \n sayısı.
        if line_number == 0:
            line_start = 0
        else:
            # lines[:line_number] -> önceki satırlar. Aralarında line_number adet \n.
            line_start = sum(len(lines[i]) for i in range(line_number)) + line_number
        column_number = position - line_start
        
        current_line = lines[line_number] if line_number < len(lines) else ""
        
        # Surrounding lines (3 lines before and after)
        start_line = max(0, line_number - 3)
        end_line = min(len(lines), line_number + 4)
        surrounding_lines = lines[start_line:end_line]
        
        # Language detection
        language = self._detect_language(file_path, code)
        
        # Scope analysis
        function_scope, class_scope = self._analyze_scope(code, line_number, language)
        
        # Variable scope
        variable_scope = self._analyze_variables(code, line_number, language)
        
        # Import statements
        import_statements = self._analyze_imports(code, language)
        
        # Type hints
        type_hints = self._analyze_type_hints(code, language)
        
        return CompletionCodeContext(
            file_path=file_path,
            position=position,
            current_line=current_line,
            line_number=line_number,
            column_number=column_number,
            surrounding_lines=surrounding_lines,
            function_scope=function_scope,
            class_scope=class_scope,
            variable_scope=variable_scope,
            import_statements=import_statements,
            type_hints=type_hints
        )
    
    def _detect_language(self, file_path: str, code: str) -> str:
        """Programlama dilini tespit et"""
        file_ext = file_path.split('.')[-1].lower()
        
        language_map = {
            'py': 'python',
            'js': 'javascript',
            'ts': 'javascript',
            'html': 'html',
            'css': 'css',
            'jsx': 'javascript',
            'tsx': 'javascript'
        }
        
        if file_ext in language_map:
            return language_map[file_ext]
        
        # Content-based detection
        if 'def ' in code and 'import ' in code:
            return 'python'
        elif 'function' in code or 'const ' in code:
            return 'javascript'
        elif '<' in code and '>' in code and 'html' in code.lower():
            return 'html'
        elif '{' in code and '}' in code and ':' in code:
            return 'css'
        
        return 'text'
    
    def _analyze_scope(self, code: str, line_number: int, language: str) -> Tuple[Optional[str], Optional[str]]:
        """Function ve class scope'ını analiz et"""
        if language not in self.language_patterns:
            return None, None
        
        patterns = self.language_patterns[language]
        lines = code.split('\n')
        
        function_scope = None
        class_scope = None
        
        # Backward search for function and class definitions
        for i in range(line_number, -1, -1):
            line = lines[i]
            
            # Function scope
            if 'function_def' in patterns:
                func_match = re.search(patterns['function_def'], line)
                if func_match:
                    function_scope = func_match.group(1)
                    break
            
            # Class scope
            if 'class_def' in patterns:
                class_match = re.search(patterns['class_def'], line)
                if class_match:
                    class_scope = class_match.group(1)
        
        return function_scope, class_scope
    
    def _analyze_variables(self, code: str, line_number: int, language: str) -> List[str]:
        """Variable scope'ını analiz et"""
        if language not in self.language_patterns:
            return []
        
        patterns = self.language_patterns[language]
        lines = code.split('\n')
        variables = []
        
        for i in range(line_number):
            line = lines[i]
            
            if 'variable' in patterns:
                var_matches = re.findall(patterns['variable'], line)
                for match in var_matches:
                    if isinstance(match, tuple):
                        variables.extend(match)
                    else:
                        variables.append(match)
        
        return list(set(variables))  # Remove duplicates
    
    def _analyze_imports(self, code: str, language: str) -> List[str]:
        """Import statement'larını analiz et"""
        if language not in self.language_patterns:
            return []
        
        patterns = self.language_patterns[language]
        imports = []
        
        if 'import' in patterns:
            import_matches = re.findall(patterns['import'], code, re.MULTILINE)
            for match in import_matches:
                if isinstance(match, tuple):
                    imports.extend(match)
                else:
                    imports.append(match)
        
        return list(set(imports))
    
    def _analyze_type_hints(self, code: str, language: str) -> Dict[str, str]:
        """Type hint'lerini analiz et"""
        if language not in self.language_patterns:
            return {}
        
        patterns = self.language_patterns[language]
        type_hints = {}
        
        if 'type_hint' in patterns:
            hint_matches = re.findall(patterns['type_hint'], code)
            for var_name, type_name in hint_matches:
                type_hints[var_name] = type_name
        
        return type_hints

class SmartCompletionEngine:
    """AI-powered smart completion engine"""
    
    def __init__(self):
        self.context_analyzer = ContextAnalyzer()
        self.completion_database: Dict[str, Dict[str, List[Dict[str, str]]]] = self._initialize_completion_database()
        self.user_preferences: Dict[str, float] = defaultdict(float)
        self.learning_rate = 0.1
        self.recent_completions: List[str] = []
        self.max_recent_size = 100
        
    def _initialize_completion_database(self) -> Dict[str, Dict[str, List[Dict[str, str]]]]:
        """Completion database'ini başlat"""
        return {
            'python': {
                'keywords': [
                    {'text': 'def', 'type': 'keyword', 'description': 'Function definition'},
                    {'text': 'class', 'type': 'keyword', 'description': 'Class definition'},
                    {'text': 'import', 'type': 'keyword', 'description': 'Import module'},
                    {'text': 'from', 'type': 'keyword', 'description': 'Import from module'},
                    {'text': 'if', 'type': 'keyword', 'description': 'Conditional statement'},
                    {'text': 'for', 'type': 'keyword', 'description': 'For loop'},
                    {'text': 'while', 'type': 'keyword', 'description': 'While loop'},
                    {'text': 'try', 'type': 'keyword', 'description': 'Try block'},
                    {'text': 'except', 'type': 'keyword', 'description': 'Except block'},
                    {'text': 'finally', 'type': 'keyword', 'description': 'Finally block'},
                    {'text': 'with', 'type': 'keyword', 'description': 'Context manager'},
                    {'text': 'return', 'type': 'keyword', 'description': 'Return statement'},
                    {'text': 'yield', 'type': 'keyword', 'description': 'Yield statement'},
                    {'text': 'lambda', 'type': 'keyword', 'description': 'Lambda function'},
                    {'text': 'async', 'type': 'keyword', 'description': 'Async function'},
                    {'text': 'await', 'type': 'keyword', 'description': 'Await expression'}
                ],
                'builtins': [
                    {'text': 'print', 'type': 'function', 'description': 'Print to console'},
                    {'text': 'len', 'type': 'function', 'description': 'Get length'},
                    {'text': 'str', 'type': 'function', 'description': 'Convert to string'},
                    {'text': 'int', 'type': 'function', 'description': 'Convert to integer'},
                    {'text': 'float', 'type': 'function', 'description': 'Convert to float'},
                    {'text': 'list', 'type': 'function', 'description': 'Create list'},
                    {'text': 'dict', 'type': 'function', 'description': 'Create dictionary'},
                    {'text': 'set', 'type': 'function', 'description': 'Create set'},
                    {'text': 'tuple', 'type': 'function', 'description': 'Create tuple'},
                    {'text': 'range', 'type': 'function', 'description': 'Create range'},
                    {'text': 'enumerate', 'type': 'function', 'description': 'Enumerate items'},
                    {'text': 'zip', 'type': 'function', 'description': 'Zip iterables'},
                    {'text': 'map', 'type': 'function', 'description': 'Map function'},
                    {'text': 'filter', 'type': 'function', 'description': 'Filter items'},
                    {'text': 'sorted', 'type': 'function', 'description': 'Sort items'},
                    {'text': 'sum', 'type': 'function', 'description': 'Sum items'},
                    {'text': 'max', 'type': 'function', 'description': 'Maximum value'},
                    {'text': 'min', 'type': 'function', 'description': 'Minimum value'},
                    {'text': 'abs', 'type': 'function', 'description': 'Absolute value'},
                    {'text': 'round', 'type': 'function', 'description': 'Round number'}
                ],
                'modules': [
                    {'text': 'os', 'type': 'module', 'description': 'Operating system interface'},
                    {'text': 'sys', 'type': 'module', 'description': 'System-specific parameters'},
                    {'text': 'json', 'type': 'module', 'description': 'JSON encoder/decoder'},
                    {'text': 're', 'type': 'module', 'description': 'Regular expressions'},
                    {'text': 'time', 'type': 'module', 'description': 'Time functions'},
                    {'text': 'datetime', 'type': 'module', 'description': 'Date and time'},
                    {'text': 'math', 'type': 'module', 'description': 'Mathematical functions'},
                    {'text': 'random', 'type': 'module', 'description': 'Random numbers'},
                    {'text': 'collections', 'type': 'module', 'description': 'Container datatypes'},
                    {'text': 'itertools', 'type': 'module', 'description': 'Iterator tools'},
                    {'text': 'functools', 'type': 'module', 'description': 'Functional tools'},
                    {'text': 'operator', 'type': 'module', 'description': 'Function operators'},
                    {'text': 'pathlib', 'type': 'module', 'description': 'Path manipulation'},
                    {'text': 'urllib', 'type': 'module', 'description': 'URL handling'},
                    {'text': 'http', 'type': 'module', 'description': 'HTTP modules'},
                    {'text': 'sqlite3', 'type': 'module', 'description': 'SQLite database'},
                    {'text': 'threading', 'type': 'module', 'description': 'Thread-based parallelism'},
                    {'text': 'multiprocessing', 'type': 'module', 'description': 'Process-based parallelism'},
                    {'text': 'asyncio', 'type': 'module', 'description': 'Async I/O'},
                    {'text': 'logging', 'type': 'module', 'description': 'Logging facility'},
                    {'text': 'unittest', 'type': 'module', 'description': 'Unit testing framework'}
                ]
            },
            'javascript': {
                'keywords': [
                    {'text': 'function', 'type': 'keyword', 'description': 'Function declaration'},
                    {'text': 'const', 'type': 'keyword', 'description': 'Constant declaration'},
                    {'text': 'let', 'type': 'keyword', 'description': 'Block-scoped variable'},
                    {'text': 'var', 'type': 'keyword', 'description': 'Variable declaration'},
                    {'text': 'if', 'type': 'keyword', 'description': 'Conditional statement'},
                    {'text': 'else', 'type': 'keyword', 'description': 'Else clause'},
                    {'text': 'for', 'type': 'keyword', 'description': 'For loop'},
                    {'text': 'while', 'type': 'keyword', 'description': 'While loop'},
                    {'text': 'do', 'type': 'keyword', 'description': 'Do-while loop'},
                    {'text': 'switch', 'type': 'keyword', 'description': 'Switch statement'},
                    {'text': 'case', 'type': 'keyword', 'description': 'Case clause'},
                    {'text': 'break', 'type': 'keyword', 'description': 'Break statement'},
                    {'text': 'continue', 'type': 'keyword', 'description': 'Continue statement'},
                    {'text': 'return', 'type': 'keyword', 'description': 'Return statement'},
                    {'text': 'try', 'type': 'keyword', 'description': 'Try block'},
                    {'text': 'catch', 'type': 'keyword', 'description': 'Catch block'},
                    {'text': 'finally', 'type': 'keyword', 'description': 'Finally block'},
                    {'text': 'throw', 'type': 'keyword', 'description': 'Throw exception'},
                    {'text': 'async', 'type': 'keyword', 'description': 'Async function'},
                    {'text': 'await', 'type': 'keyword', 'description': 'Await expression'},
                    {'text': 'class', 'type': 'keyword', 'description': 'Class declaration'},
                    {'text': 'extends', 'type': 'keyword', 'description': 'Inheritance'},
                    {'text': 'super', 'type': 'keyword', 'description': 'Parent class reference'},
                    {'text': 'this', 'type': 'keyword', 'description': 'Current object reference'},
                    {'text': 'new', 'type': 'keyword', 'description': 'Create new instance'},
                    {'text': 'import', 'type': 'keyword', 'description': 'Import module'},
                    {'text': 'export', 'type': 'keyword', 'description': 'Export module'},
                    {'text': 'default', 'type': 'keyword', 'description': 'Default export'}
                ],
                'builtins': [
                    {'text': 'console', 'type': 'object', 'description': 'Console object'},
                    {'text': 'log', 'type': 'method', 'description': 'Console log method'},
                    {'text': 'error', 'type': 'method', 'description': 'Console error method'},
                    {'text': 'warn', 'type': 'method', 'description': 'Console warn method'},
                    {'text': 'document', 'type': 'object', 'description': 'Document object'},
                    {'text': 'getElementById', 'type': 'method', 'description': 'Get element by ID'},
                    {'text': 'querySelector', 'type': 'method', 'description': 'Query selector'},
                    {'text': 'addEventListener', 'type': 'method', 'description': 'Add event listener'},
                    {'text': 'Array', 'type': 'class', 'description': 'Array class'},
                    {'text': 'map', 'type': 'method', 'description': 'Array map method'},
                    {'text': 'filter', 'type': 'method', 'description': 'Array filter method'},
                    {'text': 'reduce', 'type': 'method', 'description': 'Array reduce method'},
                    {'text': 'forEach', 'type': 'method', 'description': 'Array forEach method'},
                    {'text': 'find', 'type': 'method', 'description': 'Array find method'},
                    {'text': 'some', 'type': 'method', 'description': 'Array some method'},
                    {'text': 'every', 'type': 'method', 'description': 'Array every method'},
                    {'text': 'includes', 'type': 'method', 'description': 'Array includes method'},
                    {'text': 'push', 'type': 'method', 'description': 'Array push method'},
                    {'text': 'pop', 'type': 'method', 'description': 'Array pop method'},
                    {'text': 'shift', 'type': 'method', 'description': 'Array shift method'},
                    {'text': 'unshift', 'type': 'method', 'description': 'Array unshift method'},
                    {'text': 'slice', 'type': 'method', 'description': 'Array slice method'},
                    {'text': 'splice', 'type': 'method', 'description': 'Array splice method'},
                    {'text': 'sort', 'type': 'method', 'description': 'Array sort method'},
                    {'text': 'reverse', 'type': 'method', 'description': 'Array reverse method'}
                ]
            },
            'html': {
                'tags': [
                    {'text': 'div', 'type': 'tag', 'description': 'Division container'},
                    {'text': 'span', 'type': 'tag', 'description': 'Inline container'},
                    {'text': 'p', 'type': 'tag', 'description': 'Paragraph'},
                    {'text': 'h1', 'type': 'tag', 'description': 'Heading 1'},
                    {'text': 'h2', 'type': 'tag', 'description': 'Heading 2'},
                    {'text': 'h3', 'type': 'tag', 'description': 'Heading 3'},
                    {'text': 'h4', 'type': 'tag', 'description': 'Heading 4'},
                    {'text': 'h5', 'type': 'tag', 'description': 'Heading 5'},
                    {'text': 'h6', 'type': 'tag', 'description': 'Heading 6'},
                    {'text': 'a', 'type': 'tag', 'description': 'Anchor/link'},
                    {'text': 'img', 'type': 'tag', 'description': 'Image'},
                    {'text': 'ul', 'type': 'tag', 'description': 'Unordered list'},
                    {'text': 'ol', 'type': 'tag', 'description': 'Ordered list'},
                    {'text': 'li', 'type': 'tag', 'description': 'List item'},
                    {'text': 'table', 'type': 'tag', 'description': 'Table'},
                    {'text': 'tr', 'type': 'tag', 'description': 'Table row'},
                    {'text': 'td', 'type': 'tag', 'description': 'Table cell'},
                    {'text': 'th', 'type': 'tag', 'description': 'Table header'},
                    {'text': 'form', 'type': 'tag', 'description': 'Form'},
                    {'text': 'input', 'type': 'tag', 'description': 'Input field'},
                    {'text': 'button', 'type': 'tag', 'description': 'Button'},
                    {'text': 'select', 'type': 'tag', 'description': 'Select dropdown'},
                    {'text': 'textarea', 'type': 'tag', 'description': 'Text area'},
                    {'text': 'header', 'type': 'tag', 'description': 'Header section'},
                    {'text': 'footer', 'type': 'tag', 'description': 'Footer section'},
                    {'text': 'nav', 'type': 'tag', 'description': 'Navigation section'},
                    {'text': 'main', 'type': 'tag', 'description': 'Main content'},
                    {'text': 'section', 'type': 'tag', 'description': 'Section'},
                    {'text': 'article', 'type': 'tag', 'description': 'Article'},
                    {'text': 'aside', 'type': 'tag', 'description': 'Aside content'}
                ],
                'attributes': [
                    {'text': 'class', 'type': 'attribute', 'description': 'CSS class'},
                    {'text': 'id', 'type': 'attribute', 'description': 'Unique identifier'},
                    {'text': 'style', 'type': 'attribute', 'description': 'Inline CSS'},
                    {'text': 'href', 'type': 'attribute', 'description': 'Link URL'},
                    {'text': 'src', 'type': 'attribute', 'description': 'Source URL'},
                    {'text': 'alt', 'type': 'attribute', 'description': 'Alternative text'},
                    {'text': 'title', 'type': 'attribute', 'description': 'Tooltip text'},
                    {'text': 'type', 'type': 'attribute', 'description': 'Input type'},
                    {'text': 'name', 'type': 'attribute', 'description': 'Field name'},
                    {'text': 'value', 'type': 'attribute', 'description': 'Field value'},
                    {'text': 'placeholder', 'type': 'attribute', 'description': 'Placeholder text'},
                    {'text': 'disabled', 'type': 'attribute', 'description': 'Disabled state'},
                    {'text': 'readonly', 'type': 'attribute', 'description': 'Readonly state'},
                    {'text': 'required', 'type': 'attribute', 'description': 'Required field'},
                    {'text': 'checked', 'type': 'attribute', 'description': 'Checked state'},
                    {'text': 'selected', 'type': 'attribute', 'description': 'Selected option'},
                    {'text': 'multiple', 'type': 'attribute', 'description': 'Multiple selection'},
                    {'text': 'hidden', 'type': 'attribute', 'description': 'Hidden element'},
                    {'text': 'autofocus', 'type': 'attribute', 'description': 'Auto focus'},
                    {'text': 'autocomplete', 'type': 'attribute', 'description': 'Autocomplete'},
                    {'text': 'minlength', 'type': 'attribute', 'description': 'Minimum length'},
                    {'text': 'maxlength', 'type': 'attribute', 'description': 'Maximum length'},
                    {'text': 'min', 'type': 'attribute', 'description': 'Minimum value'},
                    {'text': 'max', 'type': 'attribute', 'description': 'Maximum value'},
                    {'text': 'step', 'type': 'attribute', 'description': 'Step value'},
                    {'text': 'pattern', 'type': 'attribute', 'description': 'Input pattern'}
                ]
            },
            'css': {
                'properties': [
                    {'text': 'color', 'type': 'property', 'description': 'Text color'},
                    {'text': 'background', 'type': 'property', 'description': 'Background'},
                    {'text': 'background-color', 'type': 'property', 'description': 'Background color'},
                    {'text': 'background-image', 'type': 'property', 'description': 'Background image'},
                    {'text': 'background-size', 'type': 'property', 'description': 'Background size'},
                    {'text': 'background-position', 'type': 'property', 'description': 'Background position'},
                    {'text': 'background-repeat', 'type': 'property', 'description': 'Background repeat'},
                    {'text': 'margin', 'type': 'property', 'description': 'Margin'},
                    {'text': 'padding', 'type': 'property', 'description': 'Padding'},
                    {'text': 'border', 'type': 'property', 'description': 'Border'},
                    {'text': 'border-radius', 'type': 'property', 'description': 'Border radius'},
                    {'text': 'width', 'type': 'property', 'description': 'Width'},
                    {'text': 'height', 'type': 'property', 'description': 'Height'},
                    {'text': 'display', 'type': 'property', 'description': 'Display type'},
                    {'text': 'position', 'type': 'property', 'description': 'Position type'},
                    {'text': 'top', 'type': 'property', 'description': 'Top position'},
                    {'text': 'right', 'type': 'property', 'description': 'Right position'},
                    {'text': 'bottom', 'type': 'property', 'description': 'Bottom position'},
                    {'text': 'left', 'type': 'property', 'description': 'Left position'},
                    {'text': 'float', 'type': 'property', 'description': 'Float'},
                    {'text': 'clear', 'type': 'property', 'description': 'Clear'},
                    {'text': 'overflow', 'type': 'property', 'description': 'Overflow'},
                    {'text': 'z-index', 'type': 'property', 'description': 'Z-index'},
                    {'text': 'opacity', 'type': 'property', 'description': 'Opacity'},
                    {'text': 'visibility', 'type': 'property', 'description': 'Visibility'},
                    {'text': 'font-family', 'type': 'property', 'description': 'Font family'},
                    {'text': 'font-size', 'type': 'property', 'description': 'Font size'},
                    {'text': 'font-weight', 'type': 'property', 'description': 'Font weight'},
                    {'text': 'text-align', 'type': 'property', 'description': 'Text alignment'},
                    {'text': 'text-decoration', 'type': 'property', 'description': 'Text decoration'},
                    {'text': 'line-height', 'type': 'property', 'description': 'Line height'},
                    {'text': 'letter-spacing', 'type': 'property', 'description': 'Letter spacing'},
                    {'text': 'word-spacing', 'type': 'property', 'description': 'Word spacing'},
                    {'text': 'text-transform', 'type': 'property', 'description': 'Text transform'},
                    {'text': 'text-shadow', 'type': 'property', 'description': 'Text shadow'},
                    {'text': 'box-shadow', 'type': 'property', 'description': 'Box shadow'},
                    {'text': 'transition', 'type': 'property', 'description': 'Transition'},
                    {'text': 'transform', 'type': 'property', 'description': 'Transform'},
                    {'text': 'animation', 'type': 'property', 'description': 'Animation'},
                    {'text': 'flex-direction', 'type': 'property', 'description': 'Flex direction'},
                    {'text': 'justify-content', 'type': 'property', 'description': 'Justify content'},
                    {'text': 'align-items', 'type': 'property', 'description': 'Align items'},
                    {'text': 'grid-template-columns', 'type': 'property', 'description': 'Grid columns'},
                    {'text': 'grid-template-rows', 'type': 'property', 'description': 'Grid rows'}
                ],
                'values': [
                    {'text': 'auto', 'type': 'value', 'description': 'Automatic value'},
                    {'text': 'inherit', 'type': 'value', 'description': 'Inherit from parent'},
                    {'text': 'initial', 'type': 'value', 'description': 'Initial value'},
                    {'text': 'unset', 'type': 'value', 'description': 'Unset value'},
                    {'text': 'none', 'type': 'value', 'description': 'No value'},
                    {'text': 'block', 'type': 'value', 'description': 'Block display'},
                    {'text': 'inline', 'type': 'value', 'description': 'Inline display'},
                    {'text': 'inline-block', 'type': 'value', 'description': 'Inline-block display'},
                    {'text': 'flex', 'type': 'value', 'description': 'Flex display'},
                    {'text': 'grid', 'type': 'value', 'description': 'Grid display'},
                    {'text': 'absolute', 'type': 'value', 'description': 'Absolute positioning'},
                    {'text': 'relative', 'type': 'value', 'description': 'Relative positioning'},
                    {'text': 'fixed', 'type': 'value', 'description': 'Fixed positioning'},
                    {'text': 'sticky', 'type': 'value', 'description': 'Sticky positioning'},
                    {'text': 'static', 'type': 'value', 'description': 'Static positioning'},
                    {'text': 'left', 'type': 'value', 'description': 'Left alignment'},
                    {'text': 'right', 'type': 'value', 'description': 'Right alignment'},
                    {'text': 'center', 'type': 'value', 'description': 'Center alignment'},
                    {'text': 'justify', 'type': 'value', 'description': 'Justify alignment'},
                    {'text': 'solid', 'type': 'value', 'description': 'Solid border'},
                    {'text': 'dotted', 'type': 'value', 'description': 'Dotted border'},
                    {'text': 'dashed', 'type': 'value', 'description': 'Dashed border'},
                    {'text': 'double', 'type': 'value', 'description': 'Double border'},
                    {'text': 'hidden', 'type': 'value', 'description': 'Hidden border'},
                    {'text': 'transparent', 'type': 'value', 'description': 'Transparent color'},
                    {'text': 'currentColor', 'type': 'value', 'description': 'Current text color'},
                    {'text': 'rgba', 'type': 'function', 'description': 'RGBA color function'},
                    {'text': 'rgb', 'type': 'function', 'description': 'RGB color function'},
                    {'text': 'hsl', 'type': 'function', 'description': 'HSL color function'},
                    {'text': 'hsla', 'type': 'function', 'description': 'HSLA color function'}
                ]
            }
        }
    
    def generate_completions(self, code: str, position: int, file_path: str) -> List[CompletionSuggestion]:
        """Context-aware completion suggestions generate et"""
        # Context analiz et
        context = self.context_analyzer.analyze_context(code, position, file_path)
        
        # Language-specific completions
        language = self.context_analyzer._detect_language(file_path, code)
        
        all_suggestions = []
        
        # 1. Language keywords
        if language in self.completion_database:
            for category, items in self.completion_database[language].items():
                for item in items:
                    suggestion = self._create_suggestion(item, context, category)
                    all_suggestions.append(suggestion)
        
        # 2. Context-specific suggestions
        context_suggestions = self._generate_context_suggestions(context, language)
        all_suggestions.extend(context_suggestions)
        
        # 3. User preference-based suggestions
        preference_suggestions = self._generate_preference_suggestions(context, language)
        all_suggestions.extend(preference_suggestions)
        
        # 4. Recent completions
        recent_suggestions = self._generate_recent_suggestions(context)
        all_suggestions.extend(recent_suggestions)
        
        # Filter and rank
        filtered_suggestions = self._filter_suggestions(all_suggestions, context)
        ranked_suggestions = self._rank_suggestions(filtered_suggestions, context)
        
        return ranked_suggestions[:20]  # Top 20 suggestions
    
    def _create_suggestion(self, item: Dict, context: CompletionCodeContext, category: str) -> CompletionSuggestion:
        """Completion suggestion oluştur"""
        base_confidence = 0.5
        
        # Context relevance hesapla
        context_relevance = self._calculate_context_relevance(item, context)
        
        # User preference bonus
        preference_bonus = self.user_preferences.get(item['text'], 0.0)
        
        # Recent usage bonus
        recent_bonus = 0.1 if item['text'] in self.recent_completions else 0.0
        
        confidence = min(base_confidence + context_relevance + preference_bonus + recent_bonus, 1.0)
        
        return CompletionSuggestion(
            text=item['text'],
            type=item['type'],
            confidence=confidence,
            priority=int(confidence * 100),
            description=item['description'],
            insert_text=item['text'],
            context_relevance=context_relevance
        )
    
    def _calculate_context_relevance(self, item: Dict, context: CompletionCodeContext) -> float:
        """Context relevance hesapla"""
        relevance = 0.0
        
        # Current line'da geçiyorsa bonus
        if item['text'].lower() in context.current_line.lower():
            relevance += 0.3
        
        # Function scope içindeyse ve function ise bonus
        if context.function_scope and item['type'] in ['function', 'method']:
            relevance += 0.2
        
        # Import edilmiş module ise bonus
        if item['text'] in context.import_statements:
            relevance += 0.4
        
        # Variable scope içindeyse ve variable ise bonus
        if item['text'] in context.variable_scope and item['type'] == 'variable':
            relevance += 0.3
        
        # Type hint ile uyumlu ise bonus
        for _var_name, var_type in context.type_hints.items():
            if item['text'] == var_type:
                relevance += 0.2
        
        return min(relevance, 0.8)
    
    def _generate_context_suggestions(self, context: CompletionCodeContext, language: str) -> List[CompletionSuggestion]:
        """Context-specific suggestions"""
        suggestions = []
        
        # Function scope içindeki değişkenler
        for var in context.variable_scope:
            suggestion = CompletionSuggestion(
                text=var,
                type='variable',
                confidence=0.8,
                priority=80,
                description=f'Variable: {var}',
                insert_text=var,
                context_relevance=0.9
            )
            suggestions.append(suggestion)
        
        # Import edilmiş module'ler
        for module in context.import_statements:
            suggestion = CompletionSuggestion(
                text=module,
                type='module',
                confidence=0.7,
                priority=70,
                description=f'Imported module: {module}',
                insert_text=module,
                context_relevance=0.8
            )
            suggestions.append(suggestion)
        
        return suggestions
    
    def _generate_preference_suggestions(self, context: CompletionCodeContext, language: str) -> List[CompletionSuggestion]:
        """User preference-based suggestions"""
        suggestions = []
        
        # User'ın sık kullandığı keyword'ler
        preferred_keywords = sorted(self.user_preferences.items(), key=lambda x: x[1], reverse=True)[:5]
        
        for keyword, score in preferred_keywords:
            if score > 0.3:  # Sadece yüksek skorlu preference'ler
                suggestion = CompletionSuggestion(
                    text=keyword,
                    type='preference',
                    confidence=score,
                    priority=int(score * 100),
                    description=f'Frequently used: {keyword}',
                    insert_text=keyword,
                    context_relevance=0.6
                )
                suggestions.append(suggestion)
        
        return suggestions
    
    def _generate_recent_suggestions(self, context: CompletionCodeContext) -> List[CompletionSuggestion]:
        """Recent completion suggestions"""
        suggestions = []
        
        # Son kullanılan completions
        for recent_item in self.recent_completions[-10:]:  # Son 10
            suggestion = CompletionSuggestion(
                text=recent_item,
                type='recent',
                confidence=0.4,
                priority=40,
                description=f'Recently used: {recent_item}',
                insert_text=recent_item,
                context_relevance=0.5
            )
            suggestions.append(suggestion)
        
        return suggestions
    
    def _filter_suggestions(self, suggestions: List[CompletionSuggestion], context: CompletionCodeContext) -> List[CompletionSuggestion]:
        """Suggestions'ı filtrele"""
        filtered = []
        current_prefix = context.current_line[:context.column_number]
        
        for suggestion in suggestions:
            # Prefix match
            if suggestion.text.lower().startswith(current_prefix.lower()):
                filtered.append(suggestion)
            # High confidence suggestions'ı ekle (prefix olmasa bile)
            elif suggestion.confidence > 0.8:
                filtered.append(suggestion)
        
        return filtered
    
    def _rank_suggestions(self, suggestions: List[CompletionSuggestion], context: CompletionCodeContext) -> List[CompletionSuggestion]:
        """Suggestions'ı sırala"""
        # Context relevance ve confidence'a göre sırala
        return sorted(suggestions, key=lambda x: (x.context_relevance, x.confidence), reverse=True)
    
    def learn_from_selection(self, selected_text: str, all_suggestions: List[CompletionSuggestion]):
        """User selection'dan öğren"""
        # Seçilen suggestion'ı bul
        for suggestion in all_suggestions:
            if suggestion.text == selected_text:
                # User preference'ini güncelle
                current_preference = self.user_preferences[selected_text]
                new_preference = min(current_preference + self.learning_rate, 1.0)
                self.user_preferences[selected_text] = new_preference
                
                # Recent completions'e ekle
                if selected_text not in self.recent_completions:
                    self.recent_completions.append(selected_text)
                    # Listeyi sınırla
                    if len(self.recent_completions) > self.max_recent_size:
                        self.recent_completions.pop(0)
                
                break
    
    def get_completion_metrics(self) -> Dict[str, Any]:
        """Completion metriklerini al"""
        return {
            'total_completions': len(self.user_preferences),
            'recent_completions': len(self.recent_completions),
            'average_preference': sum(self.user_preferences.values()) / len(self.user_preferences) if self.user_preferences else 0,
            'language_support': list(self.completion_database.keys()),
            'learning_rate': self.learning_rate
        }

# Global instances
context_analyzer = ContextAnalyzer()
smart_completion_engine = SmartCompletionEngine()

def get_code_completions(code: str, position: int, file_path: str) -> List[CompletionSuggestion]:
    """Code completion suggestions al"""
    return smart_completion_engine.generate_completions(code, position, file_path)

def learn_from_completion_selection(selected_text: str, all_suggestions: List[CompletionSuggestion]):
    """Completion selection'dan öğren"""
    smart_completion_engine.learn_from_selection(selected_text, all_suggestions)

def get_completion_metrics() -> Dict[str, Any]:
    """Completion metriklerini al"""
    return smart_completion_engine.get_completion_metrics()
