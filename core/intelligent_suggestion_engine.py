"""
Sprint 5: Intelligent Suggestion Engine
Project-aware and context-intelligent suggestions
"""

import time
import os
from typing import Dict, List, Optional, Any
from dataclasses import dataclass, field
import re

from core.context_understanding_engine import UnderstandingProjectContext, understand_project_context
from core.smart_completion import get_code_completions
from core.refactoring_engine import get_refactoring_suggestions

@dataclass
class IntelligentSuggestion:
    """Intelligent suggestion data structure"""
    suggestion_id: str
    suggestion_type: str  # completion, refactoring, error_prediction, pattern_suggestion
    title: str
    description: str
    context_relevance: float
    project_awareness: float
    confidence: float
    priority: str  # high, medium, low
    reasoning: str
    related_files: List[str] = field(default_factory=list)
    suggested_code: str = ""
    impact_assessment: str = ""

class IntelligentSuggestionEngine:
    """Advanced intelligent suggestion generation system"""
    
    def __init__(self):
        self.context_cache = {}
        self.cache_timeout = 300  # 5 minutes
        self.suggestion_weights = {
            'context_relevance': 0.3,
            'project_awareness': 0.25,
            'user_preference': 0.2,
            'pattern_match': 0.15,
            'impact_assessment': 0.1
        }
        self.pattern_library = {
            'project_patterns': {
                'mvc': ['controller_method', 'model_validation', 'view_template'],
                'rest_api': ['endpoint_handler', 'request_validation', 'response_format'],
                'microservice': ['service_method', 'data_transfer_object', 'error_handling'],
                'component': ['component_lifecycle', 'props_validation', 'state_management'],
                'data_pipeline': ['data_transformation', 'error_handling', 'logging']
            },
            'language_patterns': {
                'python': ['list_comprehension', 'context_manager', 'decorator_pattern'],
                'javascript': ['arrow_function', 'promise_chain', 'async_await'],
                'react': ['functional_component', 'hook_usage', 'state_management'],
                'django': ['model_definition', 'view_method', 'template_context']
            }
        }
    
    def generate_intelligent_suggestions(self, project_path: str, current_file: str, current_code: str, cursor_position: int) -> List[IntelligentSuggestion]:
        """Intelligent öneriler oluştur"""
        # Get or create project context
        project_context = self._get_project_context(project_path)
        
        # Analyze current context
        current_context = self._analyze_current_context(current_file, current_code, cursor_position, project_context)
        
        # Generate different types of suggestions
        suggestions = []
        
        # Project-aware completions
        completion_suggestions = self._generate_project_aware_completions(current_context, project_context)
        suggestions.extend(completion_suggestions)
        
        # Context-aware refactorings
        refactoring_suggestions = self._generate_context_aware_refactorings(current_context, project_context)
        suggestions.extend(refactoring_suggestions)
        
        # Pattern-based suggestions
        pattern_suggestions = self._generate_pattern_suggestions(current_context, project_context)
        suggestions.extend(pattern_suggestions)
        
        # Cross-file insights
        cross_file_suggestions = self._generate_cross_file_suggestions(current_context, project_context)
        suggestions.extend(cross_file_suggestions)
        
        # Rank and filter suggestions
        ranked_suggestions = self._rank_intelligent_suggestions(suggestions, current_context, project_context)
        
        return ranked_suggestions[:15]  # Top 15 suggestions
    
    def _get_project_context(self, project_path: str) -> UnderstandingProjectContext:
        """Project context'i al (cache ile)"""
        cache_key = project_path
        current_time = time.time()
        
        # Check cache
        if cache_key in self.context_cache:
            cached_context, timestamp = self.context_cache[cache_key]
            if current_time - timestamp < self.cache_timeout:
                return cached_context
        
        # Generate new context
        project_context = understand_project_context(project_path)
        
        # Cache it
        self.context_cache[cache_key] = (project_context, current_time)
        
        return project_context
    
    def _analyze_current_context(self, current_file: str, current_code: str, cursor_position: int, project_context: UnderstandingProjectContext) -> Dict[str, Any]:
        """Mevcut context'i analiz et"""
        # Get language
        language = self._detect_language_from_file(current_file)
        
        # Analyze current line and surrounding context
        lines = current_code.split('\n')
        line_number = current_code[:cursor_position].count('\n')
        current_line = lines[line_number] if line_number < len(lines) else ""
        
        # Get surrounding lines for context
        context_lines = 3
        start_line = max(0, line_number - context_lines)
        end_line = min(len(lines), line_number + context_lines + 1)
        surrounding_code = '\n'.join(lines[start_line:end_line])
        
        # Extract current word/prefix
        cursor_in_line = cursor_position - len('\n'.join(lines[:line_number]))
        current_prefix = current_line[:cursor_in_line]
        
        # Find current function/class scope
        current_function = self._find_current_function(current_code, line_number, language)
        current_class = self._find_current_class(current_code, line_number, language)
        
        return {
            'file_path': current_file,
            'language': language,
            'line_number': line_number,
            'current_line': current_line,
            'current_prefix': current_prefix,
            'surrounding_code': surrounding_code,
            'current_function': current_function,
            'current_class': current_class,
            'imports': self._extract_imports(current_code, language),
            'variables': self._extract_variables(current_code, line_number, language)
        }
    
    def _detect_language_from_file(self, file_path: str) -> str:
        """Dosya yolundan dil tespit et"""
        ext = os.path.splitext(file_path)[1].lower()
        
        language_map = {
            '.py': 'python',
            '.js': 'javascript',
            '.ts': 'typescript',
            '.jsx': 'react',
            '.tsx': 'react_typescript',
            '.html': 'html',
            '.css': 'css',
            '.scss': 'scss',
            '.sass': 'sass'
        }
        
        return language_map.get(ext, 'unknown')
    
    def _find_current_function(self, code: str, line_number: int, language: str) -> Optional[str]:
        """Mevcut fonksiyonu bul"""
        lines = code.split('\n')
        
        if language == 'python':
            # Search backwards for function definition
            for i in range(line_number, -1, -1):
                line = lines[i].strip()
                if line.startswith('def '):
                    match = re.match(r'def\s+(\w+)\s*\(', line)
                    if match:
                        return match.group(1)
                elif line.startswith('class ') or line.startswith('def ') and i < line_number - 50:
                    break
        
        elif language in ['javascript', 'typescript', 'react', 'react_typescript']:
            # Search backwards for function definition
            for i in range(line_number, -1, -1):
                line = lines[i].strip()
                if 'function ' in line or '=>' in line:
                    if 'function ' in line:
                        match = re.match(r'function\s+(\w+)\s*\(', line)
                        if match:
                            return match.group(1)
                    else:
                        # Arrow function
                        match = re.match(r'(?:const|let|var)\s+(\w+)\s*=', line)
                        if match and '=>' in line:
                            return match.group(1)
                elif line.startswith('class ') and i < line_number - 50:
                    break
        
        return None
    
    def _find_current_class(self, code: str, line_number: int, language: str) -> Optional[str]:
        """Mevcut class'ı bul"""
        lines = code.split('\n')
        
        if language == 'python':
            # Search backwards for class definition
            for i in range(line_number, -1, -1):
                line = lines[i].strip()
                if line.startswith('class '):
                    match = re.match(r'class\s+(\w+)', line)
                    if match:
                        return match.group(1)
                elif line.startswith('def ') and i < line_number - 50:
                    break
        
        elif language in ['javascript', 'typescript', 'react', 'react_typescript']:
            # Search backwards for class definition
            for i in range(line_number, -1, -1):
                line = lines[i].strip()
                if line.startswith('class '):
                    match = re.match(r'class\s+(\w+)', line)
                    if match:
                        return match.group(1)
                elif (line.startswith('function ') or line.startswith('const ')) and i < line_number - 50:
                    break
        
        return None
    
    def _extract_imports(self, code: str, language: str) -> List[str]:
        """Import'ları çıkar"""
        imports = []
        
        if language == 'python':
            import_pattern = r'^(?:from\s+(\S+)\s+)?import\s+(.+)$'
            for match in re.finditer(import_pattern, code, re.MULTILINE):
                if match.group(1):
                    imports.append(match.group(1))
                else:
                    imports.extend([imp.strip() for imp in match.group(2).split(',')])
        
        elif language in ['javascript', 'typescript', 'react', 'react_typescript']:
            import_pattern = r'import.*from\s+[\'"]([^\'"]+)[\'"]'
            for match in re.finditer(import_pattern, code):
                imports.append(match.group(1))
        
        return list(set(imports))  # Remove duplicates
    
    def _extract_variables(self, code: str, line_number: int, language: str) -> List[str]:
        """Değişkenleri çıkar"""
        variables = []
        lines = code.split('\n')
        
        # Search backwards for variable assignments
        for i in range(line_number, -1, -1):
            line = lines[i].strip()
            
            if language == 'python':
                assignment_pattern = r'(\w+)\s*='
                matches = re.findall(assignment_pattern, line)
                variables.extend(matches)
            
            elif language in ['javascript', 'typescript', 'react', 'react_typescript']:
                assignment_pattern = r'(?:const|let|var)\s+(\w+)\s*='
                matches = re.findall(assignment_pattern, line)
                variables.extend(matches)
            
            # Stop searching if we go too far back
            if line_number - i > 20:
                break
        
        return list(set(variables))  # Remove duplicates
    
    def _generate_project_aware_completions(self, current_context: Dict[str, Any], project_context: UnderstandingProjectContext) -> List[IntelligentSuggestion]:
        """Project-aware completion'lar oluştur"""
        suggestions = []
        
        # Get base completions
        base_completions = get_code_completions(current_context['surrounding_code'], 
                                               current_context['line_number'] * 1000, 
                                               current_context['file_path'])
        
        # Enhance with project awareness
        for completion in base_completions[:10]:  # Top 10
            # Calculate project awareness score
            project_awareness = self._calculate_project_awareness(completion, current_context, project_context)
            
            # Calculate context relevance
            context_relevance = self._calculate_context_relevance(completion, current_context, project_context)
            
            # Generate reasoning
            reasoning = self._generate_completion_reasoning(completion, current_context, project_context)
            
            # Create intelligent suggestion
            suggestion = IntelligentSuggestion(
                suggestion_id=f"completion_{completion.text}_{hash(completion.text) % 10000}",
                suggestion_type="completion",
                title=f"Complete: {completion.text}",
                description=f"Project-aware completion for {completion.text}",
                context_relevance=context_relevance,
                project_awareness=project_awareness,
                confidence=completion.confidence,
                priority=self._determine_priority(context_relevance, project_awareness),
                reasoning=reasoning,
                suggested_code=completion.text
            )
            
            suggestions.append(suggestion)
        
        return suggestions
    
    def _generate_context_aware_refactorings(self, current_context: Dict[str, Any], project_context: UnderstandingProjectContext) -> List[IntelligentSuggestion]:
        """Context-aware refactoring'ler oluştur"""
        suggestions = []
        
        # Get base refactorings
        base_refactorings = get_refactoring_suggestions(current_context['surrounding_code'], 
                                                      current_context['file_path'])
        
        # Enhance with project context
        for refactoring in base_refactorings[:8]:  # Top 8
            # Calculate project awareness
            project_awareness = self._calculate_refactoring_project_awareness(refactoring, current_context, project_context)
            
            # Calculate context relevance
            context_relevance = self._calculate_refactoring_context_relevance(refactoring, current_context, project_context)
            
            # Generate reasoning
            reasoning = self._generate_refactoring_reasoning(refactoring, current_context, project_context)
            
            # Find related files
            related_files = self._find_related_files(refactoring, current_context, project_context)
            
            # Create intelligent suggestion
            suggestion = IntelligentSuggestion(
                suggestion_id=f"refactoring_{refactoring.suggestion_id}_{hash(refactoring.title) % 10000}",
                suggestion_type="refactoring",
                title=refactoring.title,
                description=f"Context-aware refactoring: {refactoring.description}",
                context_relevance=context_relevance,
                project_awareness=project_awareness,
                confidence=refactoring.confidence,
                priority=self._determine_priority(context_relevance, project_awareness),
                reasoning=reasoning,
                related_files=related_files,
                suggested_code=refactoring.after_code,
                impact_assessment=self._assess_refactoring_impact(refactoring, project_context)
            )
            
            suggestions.append(suggestion)
        
        return suggestions
    
    def _generate_pattern_suggestions(self, current_context: Dict[str, Any], project_context: UnderstandingProjectContext) -> List[IntelligentSuggestion]:
        """Pattern-based öneriler oluştur"""
        suggestions = []
        
        # Get project patterns
        architecture_style = project_context.architecture_style
        technology_stack = project_context.technology_stack
        
        # Suggest patterns based on project context
        if architecture_style in self.pattern_library['project_patterns']:
            patterns = self.pattern_library['project_patterns'][architecture_style]
            
            for pattern in patterns:
                # Check if pattern is relevant to current context
                if self._is_pattern_relevant(pattern, current_context, project_context):
                    suggestion = IntelligentSuggestion(
                        suggestion_id=f"pattern_{pattern}_{hash(pattern) % 10000}",
                        suggestion_type="pattern_suggestion",
                        title=f"Apply {pattern} pattern",
                        description=f"Suggested {pattern} pattern for {architecture_style} architecture",
                        context_relevance=0.8,
                        project_awareness=0.9,
                        confidence=0.7,
                        priority="medium",
                        reasoning=f"This pattern is commonly used in {architecture_style} projects with {', '.join(technology_stack[:2])}",
                        suggested_code=self._generate_pattern_code(pattern, current_context)
                    )
                    
                    suggestions.append(suggestion)
        
        return suggestions
    
    def _generate_cross_file_suggestions(self, current_context: Dict[str, Any], project_context: UnderstandingProjectContext) -> List[IntelligentSuggestion]:
        """Cross-file öneriler oluştur"""
        suggestions = []
        
        # Find similar files in the project
        similar_files = self._find_similar_files(current_context, project_context)
        
        for similar_file in similar_files[:3]:  # Top 3 similar files
            # Suggest borrowing patterns from similar files
            suggestion = IntelligentSuggestion(
                suggestion_id=f"cross_file_{similar_file}_{hash(similar_file) % 10000}",
                suggestion_type="cross_file_suggestion",
                title=f"Pattern from {similar_file}",
                description=f"Consider using patterns from {similar_file}",
                context_relevance=0.6,
                project_awareness=0.8,
                confidence=0.5,
                priority="low",
                reasoning=f"Similar file structure detected in {similar_file}",
                related_files=[similar_file]
            )
            
            suggestions.append(suggestion)
        
        return suggestions
    
    def _calculate_project_awareness(self, completion, current_context: Dict[str, Any], project_context: UnderstandingProjectContext) -> float:
        """Project awareness hesapla"""
        awareness = 0.0
        
        # Check if completion matches project technology stack
        if any(tech in completion.text.lower() for tech in project_context.technology_stack):
            awareness += 0.3
        
        # Check if completion matches project patterns
        for pattern in project_context.common_patterns:
            if any(word in completion.text.lower() for word in pattern.lower().split()):
                awareness += 0.2
        
        # Check if completion is used in other project files
        project_files = project_context.project_structure.files
        usage_count = sum(1 for f in project_files if completion.text in f.functions or completion.text in f.classes)
        if usage_count > 0:
            awareness += min(usage_count * 0.1, 0.3)
        
        return min(awareness, 1.0)
    
    def _calculate_context_relevance(self, completion, current_context: Dict[str, Any], project_context: UnderstandingProjectContext) -> float:
        """Context relevance hesapla"""
        relevance = 0.0
        
        # Check prefix match
        if completion.text.lower().startswith(current_context['current_prefix'].lower()):
            relevance += 0.4
        
        # Check scope relevance
        if current_context['current_function']:
            if any(word in completion.text.lower() for word in current_context['current_function'].lower().split()):
                relevance += 0.2
        
        # Check import relevance
        if completion.text in current_context['imports']:
            relevance += 0.3
        
        return min(relevance, 1.0)
    
    def _generate_completion_reasoning(self, completion, current_context: Dict[str, Any], project_context: UnderstandingProjectContext) -> str:
        """Completion reasoning oluştur"""
        reasons = []
        
        if completion.text in current_context['imports']:
            reasons.append("Matches imported module")
        
        if any(tech in completion.text.lower() for tech in project_context.technology_stack):
            reasons.append(f"Part of project's {project_context.technology_stack[0]} stack")
        
        if completion.type in ['function', 'method']:
            reasons.append("Function/method completion")
        
        return "; ".join(reasons) if reasons else "Contextually relevant completion"
    
    def _determine_priority(self, context_relevance: float, project_awareness: float) -> str:
        """Priority belirle"""
        combined_score = context_relevance + project_awareness
        
        if combined_score > 1.5:
            return "high"
        elif combined_score > 1.0:
            return "medium"
        else:
            return "low"
    
    # Additional helper methods would be implemented here...
    def _calculate_refactoring_project_awareness(self, refactoring, current_context: Dict[str, Any], project_context: UnderstandingProjectContext) -> float:
        """Refactoring project awareness hesapla"""
        return 0.7  # Simplified
    
    def _calculate_refactoring_context_relevance(self, refactoring, current_context: Dict[str, Any], project_context: UnderstandingProjectContext) -> float:
        """Refactoring context relevance hesapla"""
        return 0.7  # Simplified
    
    def _generate_refactoring_reasoning(self, refactoring, current_context: Dict[str, Any], project_context: UnderstandingProjectContext) -> str:
        """Refactoring reasoning oluştur"""
        return f"Improves code quality in {project_context.architecture_style} architecture"
    
    def _find_related_files(self, refactoring, current_context: Dict[str, Any], project_context: UnderstandingProjectContext) -> List[str]:
        """İlgili dosyaları bul"""
        return []  # Simplified
    
    def _assess_refactoring_impact(self, refactoring, project_context: UnderstandingProjectContext) -> str:
        """Refactoring impact değerlendir"""
        return "Medium impact on code maintainability"
    
    def _is_pattern_relevant(self, pattern: str, current_context: Dict[str, Any], project_context: UnderstandingProjectContext) -> bool:
        """Pattern relevance kontrol et"""
        return True  # Simplified
    
    def _generate_pattern_code(self, pattern: str, current_context: Dict[str, Any]) -> str:
        """Pattern kodu oluştur"""
        return f"# {pattern} pattern implementation"
    
    def _find_similar_files(self, current_context: Dict[str, Any], project_context: UnderstandingProjectContext) -> List[str]:
        """Benzer dosyaları bul"""
        return []  # Simplified
    
    def _rank_intelligent_suggestions(self, suggestions: List[IntelligentSuggestion], current_context: Dict[str, Any], project_context: UnderstandingProjectContext) -> List[IntelligentSuggestion]:
        """Intelligent önerileri sırala"""
        def calculate_score(suggestion: IntelligentSuggestion) -> float:
            return (
                suggestion.context_relevance * self.suggestion_weights['context_relevance'] +
                suggestion.project_awareness * self.suggestion_weights['project_awareness'] +
                suggestion.confidence * self.suggestion_weights['pattern_match']
            )
        
        return sorted(suggestions, key=calculate_score, reverse=True)

# Global instance
intelligent_suggestion_engine = IntelligentSuggestionEngine()

def generate_intelligent_suggestions(project_path: str, current_file: str, current_code: str, cursor_position: int) -> List[IntelligentSuggestion]:
    """Intelligent öneriler oluştur"""
    return intelligent_suggestion_engine.generate_intelligent_suggestions(project_path, current_file, current_code, cursor_position)
