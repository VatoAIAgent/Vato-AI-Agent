"""
Sprint 3: Intelligent Refactoring System
AI-powered code quality analysis and refactoring suggestions
"""

import ast
import re
from typing import List, Tuple
from dataclasses import dataclass
from collections import defaultdict
import logging

@dataclass
class CodeQualityIssue:
    """Code quality issue data structure"""
    issue_id: str
    issue_type: str  # complexity, duplication, security, performance, style
    severity: str  # low, medium, high, critical
    line_number: int
    column_number: int
    message: str
    description: str
    suggestion: str
    confidence: float
    auto_fixable: bool = False
    impact_score: float = 0.0

@dataclass
class RefactoringSuggestion:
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

@dataclass
class QualityMetrics:
    """Code quality metrics"""
    complexity_score: float
    duplication_ratio: float
    maintainability_index: float
    test_coverage: float
    security_score: float
    performance_score: float
    style_compliance: float

class CodeQualityAnalyzer:
    """Advanced code quality analyzer"""
    
    def __init__(self):
        self.complexity_thresholds = {
            'cyclomatic': 10,
            'cognitive': 15,
            'halstead': 100
        }
        self.style_patterns = {
            'python': {
                'line_length': 88,
                'function_name': r'^[a-z_][a-z0-9_]*$',
                'class_name': r'^[A-Z][a-zA-Z0-9]*$',
                'constant_name': r'^[A-Z_][A-Z0-9_]*$'
            },
            'javascript': {
                'line_length': 100,
                'function_name': r'^[a-z_][a-zA-Z0-9]*$',
                'class_name': r'^[A-Z][a-zA-Z0-9]*$',
                'constant_name': r'^[A-Z_][A-Z0-9_]*$'
            }
        }
        self.security_patterns = [
            r'eval\s*\(',  # eval usage
            r'exec\s*\(',  # exec usage
            r'shell=True',  # shell injection
            r'password\s*=',  # hardcoded password
            r'api_key\s*=',  # hardcoded API key
            r'secret\s*=',  # hardcoded secret
        ]
        self.performance_patterns = [
            r'for\s+\w+\s+in\s+\w+\.keys\(\):',  # inefficient iteration
            r'len\(\w+\)\s*>\s*0',  # inefficient length check
            r'\w+\s*\+\s*\w+\s*\+\s*\w+',  # string concatenation
            r'\.append\(.*\)\s*for\s+.*\s+in',  # list comprehension vs loop
        ]
    
    def analyze_code_quality(self, code: str, file_path: str) -> Tuple[List[CodeQualityIssue], QualityMetrics]:
        """Kod kalitesini analiz et"""
        issues = []
        
        # Language detection
        language = self._detect_language(file_path, code)
        
        # Parse code
        try:
            if language == 'python':
                tree = ast.parse(code)
                issues.extend(self._analyze_python_ast(tree, code))
            elif language == 'javascript':
                issues.extend(self._analyze_javascript_code(code))
            
            # General analysis
            issues.extend(self._analyze_general_patterns(code))
            issues.extend(self._analyze_security_patterns(code))
            issues.extend(self._analyze_performance_patterns(code))
            issues.extend(self._analyze_style_patterns(code, language))
            
        except Exception as e:
            logging.error(f"Code analysis failed: {e}")
        
        # Calculate metrics
        metrics = self._calculate_quality_metrics(code, issues, language)
        
        return issues, metrics
    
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
    
    def _analyze_python_ast(self, tree: ast.AST, code: str) -> List[CodeQualityIssue]:
        """Python AST analiz et"""
        issues = []
        
        for node in ast.walk(tree):
            # Cyclomatic complexity
            if isinstance(node, (ast.If, ast.While, ast.For, ast.ExceptHandler, ast.With)):
                complexity = self._calculate_cyclomatic_complexity(node)
                if complexity > self.complexity_thresholds['cyclomatic']:
                    issues.append(CodeQualityIssue(
                        issue_id=f"complexity_{node.lineno}",
                        issue_type="complexity",
                        severity="medium",
                        line_number=node.lineno,
                        column_number=node.col_offset if hasattr(node, 'col_offset') else 0,
                        message=f"High cyclomatic complexity: {complexity}",
                        description="This code block is too complex and should be simplified",
                        suggestion="Consider breaking this into smaller functions",
                        confidence=0.8,
                        impact_score=complexity / self.complexity_thresholds['cyclomatic']
                    ))
            
            # Function length
            elif isinstance(node, ast.FunctionDef):
                func_lines = self._get_function_lines(node, code)
                if len(func_lines) > 50:
                    issues.append(CodeQualityIssue(
                        issue_id=f"long_function_{node.lineno}",
                        issue_type="complexity",
                        severity="medium",
                        line_number=node.lineno,
                        column_number=node.col_offset if hasattr(node, 'col_offset') else 0,
                        message=f"Long function: {len(func_lines)} lines",
                        description="This function is too long and should be broken down",
                        suggestion="Consider extracting smaller functions from this one",
                        confidence=0.7,
                        impact_score=len(func_lines) / 50
                    ))
            
            # Variable naming
            elif isinstance(node, ast.Name):
                if isinstance(node.ctx, ast.Store):  # Assignment
                    if not re.match(r'^[a-z_][a-z0-9_]*$', node.id):
                        issues.append(CodeQualityIssue(
                            issue_id=f"naming_{node.lineno}",
                            issue_type="style",
                            severity="low",
                            line_number=node.lineno,
                            column_number=node.col_offset if hasattr(node, 'col_offset') else 0,
                            message=f"Invalid variable name: {node.id}",
                            description="Variable name should follow snake_case convention",
                            suggestion=f"Rename '{node.id}' to follow snake_case",
                            confidence=0.6,
                            impact_score=0.3
                        ))
        
        return issues
    
    def _analyze_javascript_code(self, code: str) -> List[CodeQualityIssue]:
        """JavaScript kodunu analiz et"""
        issues = []
        
        # Function complexity
        func_pattern = r'function\s+(\w+)\s*\([^)]*\)\s*\{'
        for match in re.finditer(func_pattern, code):
            func_name = match.group(1)
            start_line = code[:match.start()].count('\n')
            func_code = self._extract_javascript_function(code, match.start())
            
            complexity = self._estimate_js_complexity(func_code)
            if complexity > self.complexity_thresholds['cyclomatic']:
                issues.append(CodeQualityIssue(
                    issue_id=f"js_complexity_{start_line}",
                    issue_type="complexity",
                    severity="medium",
                    line_number=start_line + 1,
                    column_number=0,
                    message=f"High function complexity: {complexity}",
                    description=f"Function '{func_name}' is too complex",
                    suggestion="Consider breaking this function into smaller ones",
                    confidence=0.7,
                    impact_score=complexity / self.complexity_thresholds['cyclomatic']
                ))
        
        return issues
    
    def _analyze_general_patterns(self, code: str) -> List[CodeQualityIssue]:
        """Genel code pattern'lerini analiz et"""
        issues = []
        lines = code.split('\n')
        
        # Long lines
        for i, line in enumerate(lines):
            if len(line) > 120:  # General threshold
                issues.append(CodeQualityIssue(
                    issue_id=f"long_line_{i}",
                    issue_type="style",
                    severity="low",
                    line_number=i + 1,
                    column_number=120,
                    message=f"Line too long: {len(line)} characters",
                    description="Lines should be limited to 120 characters for readability",
                    suggestion="Break this line into multiple lines",
                    confidence=0.8,
                    impact_score=0.2
                ))
        
        # TODO comments
        todo_pattern = r'#\s*TODO|//\s*TODO|/\*\s*TODO'
        for match in re.finditer(todo_pattern, code):
            line_num = code[:match.start()].count('\n')
            issues.append(CodeQualityIssue(
                issue_id=f"todo_{line_num}",
                issue_type="maintenance",
                severity="low",
                line_number=line_num + 1,
                column_number=match.start() - code.rfind('\n', 0, match.start()),
                message="TODO comment found",
                description="TODO comments should be addressed",
                suggestion="Complete the TODO task or create an issue",
                confidence=0.9,
                auto_fixable=False,
                impact_score=0.4
            ))
        
        return issues
    
    def _analyze_security_patterns(self, code: str) -> List[CodeQualityIssue]:
        """Security pattern'lerini analiz et"""
        issues = []
        
        for pattern in self.security_patterns:
            for match in re.finditer(pattern, code, re.IGNORECASE):
                line_num = code[:match.start()].count('\n')
                col_num = match.start() - code.rfind('\n', 0, match.start())
                
                severity = "high" if "eval" in pattern or "exec" in pattern else "medium"
                
                issues.append(CodeQualityIssue(
                    issue_id=f"security_{line_num}_{col_num}",
                    issue_type="security",
                    severity=severity,
                    line_number=line_num + 1,
                    column_number=col_num,
                    message=f"Security issue: {pattern}",
                    description="This pattern may introduce security vulnerabilities",
                    suggestion="Use safer alternatives or proper input validation",
                    confidence=0.8,
                    auto_fixable=False,
                    impact_score=0.9 if severity == "high" else 0.6
                ))
        
        return issues
    
    def _analyze_performance_patterns(self, code: str) -> List[CodeQualityIssue]:
        """Performance pattern'lerini analiz et"""
        issues = []
        
        for pattern in self.performance_patterns:
            for match in re.finditer(pattern, code):
                line_num = code[:match.start()].count('\n')
                col_num = match.start() - code.rfind('\n', 0, match.start())
                
                issues.append(CodeQualityIssue(
                    issue_id=f"performance_{line_num}_{col_num}",
                    issue_type="performance",
                    severity="medium",
                    line_number=line_num + 1,
                    column_number=col_num,
                    message=f"Performance issue: {pattern}",
                    description="This pattern may cause performance issues",
                    suggestion="Use more efficient alternatives",
                    confidence=0.7,
                    impact_score=0.5
                ))
        
        return issues
    
    def _analyze_style_patterns(self, code: str, language: str) -> List[CodeQualityIssue]:
        """Style pattern'lerini analiz et"""
        issues = []
        
        if language not in self.style_patterns:
            return issues
        
        patterns = self.style_patterns[language]
        lines = code.split('\n')
        
        # Line length
        max_length = patterns['line_length']
        for i, line in enumerate(lines):
            if len(line) > max_length:
                issues.append(CodeQualityIssue(
                    issue_id=f"style_line_length_{i}",
                    issue_type="style",
                    severity="low",
                    line_number=i + 1,
                    column_number=max_length,
                    message=f"Line exceeds {max_length} characters: {len(line)}",
                    description=f"Lines should be limited to {max_length} characters",
                    suggestion="Break this line into multiple lines",
                    confidence=0.8,
                    impact_score=0.2
                ))
        
        return issues
    
    def _calculate_cyclomatic_complexity(self, node: ast.AST) -> int:
        """Cyclomatic complexity hesapla"""
        complexity = 1  # Base complexity
        
        for child in ast.walk(node):
            if isinstance(child, (ast.If, ast.While, ast.For, ast.ExceptHandler, ast.With, ast.And, ast.Or)):
                complexity += 1
        
        return complexity
    
    def _get_function_lines(self, node: ast.FunctionDef, code: str) -> List[str]:
        """Function satırlarını al"""
        lines = code.split('\n')
        start_line = node.lineno - 1
        end_lineno = getattr(node, 'end_lineno', None)
        end_line = (end_lineno - 1) if isinstance(end_lineno, int) else len(lines)
        return lines[start_line:end_line]
    
    def _extract_javascript_function(self, code: str, start_pos: int) -> str:
        """JavaScript function kodunu çıkar"""
        # Simplified extraction - would need proper parsing in production
        brace_count = 0
        in_function = False
        func_code = ""
        
        for _i, char in enumerate(code[start_pos:], start_pos):
            if char == '{':
                brace_count += 1
                in_function = True
            elif char == '}':
                brace_count -= 1
                if in_function and brace_count == 0:
                    func_code += char
                    break
            
            if in_function:
                func_code += char
        
        return func_code
    
    def _estimate_js_complexity(self, func_code: str) -> int:
        """JavaScript complexity tahmin et"""
        complexity = 1  # Base complexity
        
        complexity_patterns = [
            r'\bif\b', r'\bwhile\b', r'\bfor\b', r'\bcatch\b', r'\btry\b',
            r'\?\s*:', r'\|\|', r'\&\&'
        ]
        
        for pattern in complexity_patterns:
            complexity += len(re.findall(pattern, func_code))
        
        return complexity
    
    def _calculate_quality_metrics(self, code: str, issues: List[CodeQualityIssue], language: str) -> QualityMetrics:
        """Quality metriklerini hesapla"""
        # Complexity score
        complexity_issues = [i for i in issues if i.issue_type == "complexity"]
        complexity_score = sum(i.impact_score for i in complexity_issues) / max(len(complexity_issues), 1)
        
        # Duplication ratio (simplified)
        duplication_ratio = self._estimate_duplication(code)
        
        # Maintainability index (simplified)
        maintainability_index = max(0, 100 - (complexity_score * 10) - (duplication_ratio * 20))
        
        # Test coverage (placeholder - would need actual test analysis)
        test_coverage = 0.0  # Would need integration with test framework
        
        # Security score
        security_issues = [i for i in issues if i.issue_type == "security"]
        security_score = max(0, 100 - (len(security_issues) * 20))
        
        # Performance score
        performance_issues = [i for i in issues if i.issue_type == "performance"]
        performance_score = max(0, 100 - (len(performance_issues) * 10))
        
        # Style compliance
        style_issues = [i for i in issues if i.issue_type == "style"]
        style_compliance = max(0, 100 - (len(style_issues) * 5))
        
        return QualityMetrics(
            complexity_score=min(complexity_score, 100),
            duplication_ratio=duplication_ratio,
            maintainability_index=maintainability_index,
            test_coverage=test_coverage,
            security_score=security_score,
            performance_score=performance_score,
            style_compliance=style_compliance
        )
    
    def _estimate_duplication(self, code: str) -> float:
        """Kod duplikasyonunu tahmin et"""
        lines = code.split('\n')
        line_hashes = defaultdict(int)
        
        for line in lines:
            if line.strip():  # Ignore empty lines
                line_hash = hash(line.strip())
                line_hashes[line_hash] += 1
        
        # Calculate duplication ratio
        duplicated_lines = sum(count - 1 for count in line_hashes.values() if count > 1)
        total_lines = len([line for line in lines if line.strip()])
        
        return duplicated_lines / max(total_lines, 1)

# Global instance
code_quality_analyzer = CodeQualityAnalyzer()

def analyze_code_quality(code: str, file_path: str) -> Tuple[List[CodeQualityIssue], QualityMetrics]:
    """Kod kalitesini analiz et"""
    return code_quality_analyzer.analyze_code_quality(code, file_path)
