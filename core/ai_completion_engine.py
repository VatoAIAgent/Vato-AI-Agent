"""
AI-powered Code Completion Engine
VSCode/Cursor benzeri satır içi tamamlama
"""

import re
import asyncio
from typing import List
from dataclasses import dataclass
from core.ai_engine import AIEngine

@dataclass
class CompletionItem:
    """Code completion item"""
    text: str
    display_text: str
    type: str  # function, variable, class, etc.
    priority: int  # 1-10, higher is better
    description: str = ""
    insert_text: str = ""

class AICompletionEngine:
    """AI-powered code completion engine"""
    
    def __init__(self, ai_engine: AIEngine):
        self.ai_engine = ai_engine
        self.cache = {}  # Completion cache
        try:
            from core.adaptive_config import adaptive_get_int
            self.max_cache_size = adaptive_get_int('completion_cache_size')
        except Exception:
            self.max_cache_size = 1000
        
        # Language-specific patterns
        self.patterns = {
            'python': {
                'function_def': re.compile(r'def\s+(\w+)\s*\('),
                'class_def': re.compile(r'class\s+(\w+)\s*[:\(]'),
                'import': re.compile(r'import\s+(\w+)|from\s+(\w+)\s+import'),
                'variable': re.compile(r'(\w+)\s*=')
            },
            'javascript': {
                'function_def': re.compile(r'function\s+(\w+)\s*\(|const\s+(\w+)\s*=\s*\('),
                'class_def': re.compile(r'class\s+(\w+)\s*[{]'),
                'import': re.compile(r'import\s+.*from\s+[\'"](\w+)[\'"]|const\s+(\w+)\s*=.*require'),
                'variable': re.compile(r'(?:const|let|var)\s+(\w+)\s*=')
            },
            'html': {
                'tag': re.compile(r'<(\w+)[^>]*>'),
                'attribute': re.compile(r'(\w+)='),
                'class': re.compile(r'class=["\']([^"\']+)["\']')
            },
            'css': {
                'property': re.compile(r'(\w+):'),
                'selector': re.compile(r'([.#]?[\w-]+)\s*[{]'),
                'class': re.compile(r'\.(\w+)')
            }
        }
        
        # Common code snippets
        self.snippets = {
            'python': {
                'def': 'def function_name():\n    pass',
                'class': 'class ClassName:\n    def __init__(self):\n        pass',
                'if': 'if condition:\n    pass',
                'for': 'for item in iterable:\n    pass',
                'while': 'while condition:\n    pass',
                'try': 'try:\n    pass\nexcept Exception as e:\n    pass'
            },
            'javascript': {
                'function': 'function functionName() {\n    \n}',
                'arrow': 'const functionName = () => {\n    \n}',
                'class': 'class ClassName {\n    constructor() {\n        \n    }\n}',
                'if': 'if (condition) {\n    \n}',
                'for': 'for (let i = 0; i < array.length; i++) {\n    \n}'
            }
        }
    
    def detect_language(self, code: str, file_path: str = "") -> str:
        """Detect programming language from code and file path"""
        if file_path:
            ext = file_path.split('.')[-1].lower()
            if ext in ['py', 'python']:
                return 'python'
            elif ext in ['js', 'javascript', 'jsx', 'ts', 'tsx']:
                return 'javascript'
            elif ext in ['html', 'htm']:
                return 'html'
            elif ext in ['css', 'scss', 'sass', 'less']:
                return 'css'
        
        # Detect from code patterns
        if 'def ' in code and 'import ' in code:
            return 'python'
        elif 'function ' in code or 'const ' in code or 'let ' in code:
            return 'javascript'
        elif '<' in code and '>' in code:
            return 'html'
        elif '{' in code and ':' in code:
            return 'css'
        
        return 'python'  # Default
    
    def get_context(self, code: str, cursor_pos: int) -> str:
        """Get context around cursor for AI completion"""
        start = max(0, cursor_pos - 500)
        end = min(len(code), cursor_pos + 200)
        return code[start:end]
    
    def extract_current_word(self, code: str, cursor_pos: int) -> str:
        """Extract current word being typed"""
        # Find word boundaries
        start = cursor_pos
        while start > 0 and (code[start-1].isalnum() or code[start-1] in '_'):
            start -= 1
        
        end = cursor_pos
        while end < len(code) and (code[end].isalnum() or code[end] in '_'):
            end += 1
        
        return code[start:end]
    
    def get_pattern_based_completions(self, code: str, cursor_pos: int, language: str) -> List[CompletionItem]:
        """Get completions based on code patterns"""
        completions = []
        
        if language not in self.patterns:
            return completions
        
        patterns = self.patterns[language]
        context = self.get_context(code, cursor_pos)
        current_word = self.extract_current_word(code, cursor_pos)
        
        # Extract function names
        if 'function_def' in patterns:
            for match in patterns['function_def'].finditer(context):
                func_name = match.group(1) or match.group(2)
                if func_name and func_name.startswith(current_word):
                    completions.append(CompletionItem(
                        text=func_name,
                        display_text=f"🔧 {func_name}()",
                        type="function",
                        priority=8,
                        description=f"Function: {func_name}"
                    ))
        
        # Extract class names
        if 'class_def' in patterns:
            for match in patterns['class_def'].finditer(context):
                class_name = match.group(1)
                if class_name and class_name.startswith(current_word):
                    completions.append(CompletionItem(
                        text=class_name,
                        display_text=f"🏗️ {class_name}",
                        type="class",
                        priority=7,
                        description=f"Class: {class_name}"
                    ))
        
        # Extract variable names
        if 'variable' in patterns:
            for match in patterns['variable'].finditer(context):
                var_name = match.group(1)
                if var_name and var_name.startswith(current_word):
                    completions.append(CompletionItem(
                        text=var_name,
                        display_text=f"📦 {var_name}",
                        type="variable",
                        priority=6,
                        description=f"Variable: {var_name}"
                    ))
        
        return completions
    
    def get_snippet_completions(self, code: str, cursor_pos: int, language: str) -> List[CompletionItem]:
        """Get snippet completions"""
        completions = []
        current_word = self.extract_current_word(code, cursor_pos)
        
        if language in self.snippets:
            for trigger, snippet in self.snippets[language].items():
                if trigger.startswith(current_word):
                    completions.append(CompletionItem(
                        text=trigger,
                        display_text=f"📝 {trigger}",
                        type="snippet",
                        priority=9,
                        description=f"Snippet: {trigger}",
                        insert_text=snippet
                    ))
        
        return completions
    
    async def get_ai_completion(self, code: str, cursor_pos: int, language: str) -> List[CompletionItem]:
        """Get AI-powered completions"""
        cache_key = f"{language}:{cursor_pos}:{hash(code)}"
        if cache_key in self.cache:
            return self.cache[cache_key]

        context = self.get_context(code, cursor_pos)
        current_word = self.extract_current_word(code, cursor_pos)
        
        # Create AI prompt
        prompt = f"""Complete this {language} code. Only provide the completion, no explanation.

Context:
{context}

Current word: {current_word}

Provide 3-5 possible completions:"""
        
        try:
            messages = [{"role": "user", "content": prompt}]
            response = await asyncio.get_event_loop().run_in_executor(
                None, self.ai_engine.chat, messages
            )
            
            # Parse AI response
            completions = []
            lines = response.strip().split('\n')
            
            for line in lines[:5]:  # Max 5 completions
                completion = line.strip()
                if completion and completion != current_word:
                    completions.append(CompletionItem(
                        text=completion,
                        display_text=f"🤖 {completion}",
                        type="ai_suggestion",
                        priority=10,  # Highest priority
                        description="AI-powered suggestion"
                    ))
            
            # Store in cache with size enforcement
            if len(self.cache) >= self.max_cache_size:
                self.cache.pop(next(iter(self.cache)))
            self.cache[cache_key] = completions
            return completions

        except Exception as e:
            print(f"AI completion error: {e}")
            return []
    
    async def get_completions(self, code: str, cursor_pos: int, file_path: str = "") -> List[CompletionItem]:
        """Get all code completions"""
        # Detect language
        language = self.detect_language(code, file_path)
        
        # Get different types of completions
        completions = []
        
        # 1. Pattern-based completions
        pattern_completions = self.get_pattern_based_completions(code, cursor_pos, language)
        completions.extend(pattern_completions)
        
        # 2. Snippet completions
        snippet_completions = self.get_snippet_completions(code, cursor_pos, language)
        completions.extend(snippet_completions)
        
        # 3. AI completions (async)
        try:
            ai_completions = await self.get_ai_completion(code, cursor_pos, language)
            completions.extend(ai_completions)
        except Exception as e:
            print(f"AI completion failed: {e}")
        
        # Sort by priority and remove duplicates
        seen = set()
        unique_completions = []
        
        for completion in sorted(completions, key=lambda x: x.priority, reverse=True):
            if completion.text not in seen:
                seen.add(completion.text)
                unique_completions.append(completion)
        
        return unique_completions[:10]  # Return top 10
    
    def clear_cache(self):
        """Clear completion cache"""
        self.cache.clear()
