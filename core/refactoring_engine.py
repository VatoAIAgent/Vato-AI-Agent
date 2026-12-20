"""
Sprint 3: AI Refactoring Engine
Intelligent refactoring suggestions and transformations
"""

import re
from typing import Dict, List, Optional
from dataclasses import dataclass

@dataclass
class EngineRefactoringSuggestion:
    """Refactoring suggestion data structure"""
    suggestion_id: str
    suggestion_type: str  # extract_method, rename_variable, remove_duplication, optimize
    title: str
    description: str
    before_code: str
    after_code: str
    line_numbers: List[int]
    confidence: float
    effort: str  # low, medium, high
    benefit: str  # low, medium, high
    auto_applicable: bool = False
    risk_level: str = "low"

from core.code_quality_analyzer import CodeQualityIssue, QualityMetrics, analyze_code_quality

class RefactoringEngine:
    """AI-powered refactoring suggestion engine"""
    
    def __init__(self):
        self.refactoring_rules = self._initialize_refactoring_rules()
        self.transformation_patterns = self._initialize_transformation_patterns()
        self.priority_weights = {
            'security': 1.0,
            'performance': 0.8,
            'complexity': 0.6,
            'style': 0.3,
            'duplication': 0.7
        }
    
    def _initialize_refactoring_rules(self) -> Dict[str, Dict]:
        """Refactoring kurallarını başlat"""
        return {
            'extract_method': {
                'description': 'Extract complex code into separate methods',
                'conditions': ['high_complexity', 'long_function'],
                'benefit': 'high',
                'effort': 'medium',
                'confidence': 0.8
            },
            'rename_variable': {
                'description': 'Rename variables to follow naming conventions',
                'conditions': ['naming_violation'],
                'benefit': 'medium',
                'effort': 'low',
                'confidence': 0.9
            },
            'remove_duplication': {
                'description': 'Extract duplicated code into shared methods',
                'conditions': ['code_duplication'],
                'benefit': 'high',
                'effort': 'medium',
                'confidence': 0.7
            },
            'optimize_performance': {
                'description': 'Optimize performance bottlenecks',
                'conditions': ['performance_issue'],
                'benefit': 'high',
                'effort': 'medium',
                'confidence': 0.8
            },
            'fix_security': {
                'description': 'Fix security vulnerabilities',
                'conditions': ['security_issue'],
                'benefit': 'critical',
                'effort': 'high',
                'confidence': 0.9
            },
            'improve_style': {
                'description': 'Improve code style and formatting',
                'conditions': ['style_violation'],
                'benefit': 'low',
                'effort': 'low',
                'confidence': 0.7
            },
            'simplify_logic': {
                'description': 'Simplify complex conditional logic',
                'conditions': ['complex_conditionals'],
                'benefit': 'medium',
                'effort': 'low',
                'confidence': 0.6
            },
            'add_type_hints': {
                'description': 'Add type hints for better code documentation',
                'conditions': ['missing_types'],
                'benefit': 'medium',
                'effort': 'low',
                'confidence': 0.8
            }
        }
    
    def _initialize_transformation_patterns(self) -> Dict[str, Dict[str, str]]:
        """Transformation pattern'lerini başlat"""
        return {
            'python': {
                'extract_method': r'''
def {method_name}({params}):
    \"\"\"{description}\"\"\"
    {extracted_code}
    return {return_value}
''',
                'add_type_hint': r'{name}: {type}',
                'format_import': r'import {module}',
                'format_function': r'def {name}({params}) -> {return_type}:'
            },
            'javascript': {
                'extract_method': r'''
function {method_name}({params}) {{
    // {description}
    {extracted_code}
    return {return_value};
}}
''',
                'format_import': r'import {module} from \'{path}\';',
                'format_function': r'function {name}({params}) {{',
                'arrow_function': r'const {name} = ({params}) => {{'
            }
        }
    
    def suggest_refactorings(self, code: str, file_path: str) -> List[EngineRefactoringSuggestion]:
        """Refactoring önerileri oluştur"""
        # Code quality analysis
        issues, metrics = analyze_code_quality(code, file_path)
        
        suggestions = []
        
        # Issue-based suggestions
        for issue in issues:
            suggestion = self._create_issue_suggestion(issue, code)
            if suggestion:
                suggestions.append(suggestion)
        
        # Metric-based suggestions
        metric_suggestions = self._create_metric_suggestions(metrics, code)
        suggestions.extend(metric_suggestions)
        
        # Pattern-based suggestions
        pattern_suggestions = self._create_pattern_suggestions(code, file_path)
        suggestions.extend(pattern_suggestions)
        
        # Rank and filter suggestions
        ranked_suggestions = self._rank_suggestions(suggestions)
        
        return ranked_suggestions[:20]  # Top 20 suggestions
    
    def _create_issue_suggestion(self, issue: CodeQualityIssue, code: str) -> Optional[EngineRefactoringSuggestion]:
        """Issue'dan suggestion oluştur"""
        suggestion_type = self._map_issue_to_suggestion(issue.issue_type)
        
        if suggestion_type not in self.refactoring_rules:
            return None
        
        rule = self.refactoring_rules[suggestion_type]
        
        # Generate before/after code
        before_code = self._extract_code_snippet(code, issue.line_number, issue.line_number)
        after_code = self._generate_fix_code(issue, code, suggestion_type)
        
        return EngineRefactoringSuggestion(
            suggestion_id=f"{suggestion_type}_{issue.line_number}",
            suggestion_type=suggestion_type,
            title=rule['description'],
            description=issue.description,
            before_code=before_code,
            after_code=after_code,
            line_numbers=[issue.line_number],
            confidence=rule['confidence'],
            effort=rule['effort'],
            benefit=rule['benefit'],
            auto_applicable=issue.auto_fixable,
            risk_level=self._calculate_risk_level(issue, suggestion_type)
        )
    
    def _create_metric_suggestions(self, metrics: QualityMetrics, code: str) -> List[EngineRefactoringSuggestion]:
        """Metric'lerden suggestion'lar oluştur"""
        suggestions = []
        
        # Complexity-based suggestions
        if metrics.complexity_score > 70:
            suggestions.append(EngineRefactoringSuggestion(
                suggestion_id="reduce_complexity",
                suggestion_type="extract_method",
                title="Reduce code complexity",
                description="The code has high complexity score and should be simplified",
                before_code=code[:200] + "...",
                after_code="# Refactored code with lower complexity\n" + code[:200] + "...",
                line_numbers=list(range(1, len(code.split('\n')))),
                confidence=0.7,
                effort="medium",
                benefit="high",
                risk_level="low"
            ))
        
        # Duplication-based suggestions
        if metrics.duplication_ratio > 0.1:
            suggestions.append(EngineRefactoringSuggestion(
                suggestion_id="remove_duplication",
                suggestion_type="remove_duplication",
                title="Remove code duplication",
                description=f"Code duplication ratio is {metrics.duplication_ratio:.1%}",
                before_code=code[:200] + "...",
                after_code="# Refactored code without duplication\n" + code[:200] + "...",
                line_numbers=list(range(1, len(code.split('\n')))),
                confidence=0.8,
                effort="medium",
                benefit="high",
                risk_level="medium"
            ))
        
        # Maintainability suggestions
        if metrics.maintainability_index < 60:
            suggestions.append(EngineRefactoringSuggestion(
                suggestion_id="improve_maintainability",
                suggestion_type="extract_method",
                title="Improve code maintainability",
                description=f"Maintainability index is {metrics.maintainability_index:.1f}",
                before_code=code[:200] + "...",
                after_code="# More maintainable code\n" + code[:200] + "...",
                line_numbers=list(range(1, len(code.split('\n')))),
                confidence=0.6,
                effort="medium",
                benefit="high",
                risk_level="low"
            ))
        
        return suggestions
    
    def _create_pattern_suggestions(self, code: str, file_path: str) -> List[EngineRefactoringSuggestion]:
        """Pattern-based suggestion'lar oluştur"""
        suggestions = []
        language = self._detect_language(file_path, code)
        
        if language == 'python':
            suggestions.extend(self._python_pattern_suggestions(code))
        elif language == 'javascript':
            suggestions.extend(self._javascript_pattern_suggestions(code))
        
        return suggestions
    
    def _python_pattern_suggestions(self, code: str) -> List[EngineRefactoringSuggestion]:
        """Python pattern suggestion'ları"""
        suggestions = []
        lines = code.split('\n')
        
        # Missing type hints
        for i, line in enumerate(lines):
            func_match = re.search(r'def\s+(\w+)', line)
            if re.match(r'def\s+\w+\([^)]*\):', line) and '->' not in line and func_match:
                func_name = func_match.group(1)
                suggestions.append(EngineRefactoringSuggestion(
                    suggestion_id=f"add_type_hint_{i}",
                    suggestion_type="add_type_hints",
                    title="Add type hints",
                    description=f"Function '{func_name}' should have type hints",
                    before_code=line,
                    after_code=line.replace(':', ' -> None:'),
                    line_numbers=[i + 1],
                    confidence=0.8,
                    effort="low",
                    benefit="medium",
                    auto_applicable=True,
                    risk_level="low"
                ))
        
        # List comprehension suggestions
        loop_pattern = r'(\w+)\s*=\s*\[\]\s*\n\s*for\s+(\w+)\s+in\s+(\w+):\s*\n\s*(\w+)\.append\(([^)]+)\)'
        for match in re.finditer(loop_pattern, code, re.MULTILINE):
            suggestions.append(EngineRefactoringSuggestion(
                suggestion_id=f"list_comprehension_{match.start()}",
                suggestion_type="optimize_performance",
                title="Use list comprehension",
                description="Replace loop with list comprehension for better performance",
                before_code=match.group(0),
                after_code=f"{match.group(1)} = [{match.group(5)} for {match.group(2)} in {match.group(3)}]",
                line_numbers=[code[:match.start()].count('\n') + 1],
                confidence=0.9,
                effort="low",
                benefit="medium",
                auto_applicable=True,
                risk_level="low"
            ))
        
        return suggestions
    
    def _javascript_pattern_suggestions(self, code: str) -> List[EngineRefactoringSuggestion]:
        """JavaScript pattern suggestion'ları"""
        suggestions = []
        
        # Arrow function suggestions
        func_pattern = r'function\s+(\w+)\s*\([^)]*\)\s*\{'
        for match in re.finditer(func_pattern, code):
            func_name = match.group(1)
            suggestions.append(EngineRefactoringSuggestion(
                suggestion_id=f"arrow_function_{match.start()}",
                suggestion_type="simplify_logic",
                title="Use arrow function",
                description=f"Convert function '{func_name}' to arrow function",
                before_code=match.group(0),
                after_code=f"const {func_name} = () => {{",
                line_numbers=[code[:match.start()].count('\n') + 1],
                confidence=0.7,
                effort="low",
                benefit="low",
                auto_applicable=True,
                risk_level="low"
            ))
        
        return suggestions
    
    def _map_issue_to_suggestion(self, issue_type: str) -> str:
        """Issue type'ı suggestion type'ına map et"""
        mapping = {
            'complexity': 'extract_method',
            'style': 'improve_style',
            'security': 'fix_security',
            'performance': 'optimize_performance',
            'maintenance': 'extract_method'
        }
        return mapping.get(issue_type, 'extract_method')
    
    def _extract_code_snippet(self, code: str, start_line: int, end_line: int) -> str:
        """Kod snippet'i çıkar"""
        lines = code.split('\n')
        start_idx = max(0, start_line - 1)
        end_idx = min(len(lines), end_line)
        return '\n'.join(lines[start_idx:end_idx])
    
    def _generate_fix_code(self, issue: CodeQualityIssue, code: str, suggestion_type: str) -> str:
        """Fix kodu oluştur"""
        # Simplified implementation - would need more sophisticated code generation
        if suggestion_type == 'rename_variable':
            return f"# Renamed variable following conventions\n{self._extract_code_snippet(code, issue.line_number, issue.line_number)}"
        elif suggestion_type == 'add_type_hints':
            return f"# Added type hints\n{self._extract_code_snippet(code, issue.line_number, issue.line_number)}"
        else:
            return f"# Refactored code for {issue.issue_type}\n{self._extract_code_snippet(code, issue.line_number, issue.line_number)}"
    
    def _calculate_risk_level(self, issue: CodeQualityIssue, suggestion_type: str) -> str:
        """Risk seviyesi hesapla"""
        if issue.issue_type == 'security':
            return 'high'
        elif issue.issue_type == 'complexity':
            return 'medium'
        elif issue.auto_fixable:
            return 'low'
        else:
            return 'medium'
    
    def _detect_language(self, file_path: str, code: str) -> str:
        """Programlama dilini tespit et"""
        file_ext = file_path.split('.')[-1].lower()
        
        if file_ext == 'py':
            return 'python'
        elif file_ext in ['js', 'ts', 'jsx', 'tsx']:
            return 'javascript'
        elif file_ext == 'html':
            return 'html'
        elif file_ext == 'css':
            return 'css'
        
        # Content-based detection
        if 'def ' in code and 'import ' in code:
            return 'python'
        elif 'function' in code or 'const ' in code:
            return 'javascript'
        elif '<' in code and '>' in code:
            return 'html'
        elif '{' in code and ':' in code:
            return 'css'
        
        return 'text'
    
    def _rank_suggestions(self, suggestions: List[EngineRefactoringSuggestion]) -> List[EngineRefactoringSuggestion]:
        """Suggestion'ları sırala"""
        def calculate_priority(suggestion: EngineRefactoringSuggestion) -> float:
            # Base priority from benefit and confidence
            benefit_weights = {'critical': 1.0, 'high': 0.8, 'medium': 0.6, 'low': 0.3}
            effort_weights = {'low': 0.9, 'medium': 0.7, 'high': 0.5}
            
            benefit_weight = benefit_weights.get(suggestion.benefit, 0.5)
            effort_weight = effort_weights.get(suggestion.effort, 0.7)
            
            # Type-based priority
            type_weight = self.priority_weights.get(suggestion.suggestion_type, 0.5)
            
            # Calculate final priority
            priority = (suggestion.confidence * 0.3 + 
                       benefit_weight * 0.3 + 
                       effort_weight * 0.2 + 
                       type_weight * 0.2)
            
            return priority
        
        return sorted(suggestions, key=calculate_priority, reverse=True)

# Global instance
refactoring_engine = RefactoringEngine()

def get_refactoring_suggestions(code: str, file_path: str) -> List[EngineRefactoringSuggestion]:
    """Refactoring önerileri al"""
    return refactoring_engine.suggest_refactorings(code, file_path)
