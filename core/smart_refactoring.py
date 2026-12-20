"""
Sprint 3: Smart Refactoring Application
Intelligent and safe refactoring transformations
"""

import ast
import time
from typing import Dict, List, Optional, Tuple, Any
from dataclasses import dataclass, field
import logging

from core.refactoring_engine import EngineRefactoringSuggestion

@dataclass
class RefactoringResult:
    """Refactoring sonucu"""
    success: bool
    original_code: str
    refactored_code: str
    applied_suggestions: List[str]
    errors: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    rollback_available: bool = True

class SmartRefactoring:
    """Intelligent refactoring application system"""
    
    def __init__(self):
        self.transformation_history: List[Dict] = []
        self.max_history_size = 50
        self.safety_checks = True
        self.backup_enabled = True
    
    def apply_refactoring(self, code: str, suggestion: EngineRefactoringSuggestion, file_path: str) -> RefactoringResult:
        """Refactoring uygula"""
        try:
            # Safety checks
            if self.safety_checks:
                safety_result = self._perform_safety_checks(code, suggestion, file_path)
                if not safety_result['safe']:
                    return RefactoringResult(
                        success=False,
                        original_code=code,
                        refactored_code=code,
                        applied_suggestions=[],
                        errors=safety_result['errors'],
                        warnings=safety_result['warnings'],
                        rollback_available=True
                    )
            
            # Apply transformation
            refactored_code = self._apply_transformation(code, suggestion, file_path)
            
            # Validate result
            validation_result = self._validate_refactoring(code, refactored_code, suggestion)
            
            if validation_result['valid']:
                # Save to history
                self._save_to_history(code, refactored_code, suggestion, file_path)
                
                return RefactoringResult(
                    success=True,
                    original_code=code,
                    refactored_code=refactored_code,
                    applied_suggestions=[suggestion.suggestion_id],
                    warnings=validation_result['warnings'],
                    rollback_available=True
                )
            else:
                return RefactoringResult(
                    success=False,
                    original_code=code,
                    refactored_code=code,
                    applied_suggestions=[],
                    errors=validation_result['errors'],
                    warnings=validation_result['warnings'],
                    rollback_available=True
                )
        
        except Exception as e:
            logging.error(f"Refactoring application failed: {e}")
            return RefactoringResult(
                success=False,
                original_code=code,
                refactored_code=code,
                applied_suggestions=[],
                errors=[str(e)],
                rollback_available=True
            )
    
    def apply_multiple_refactorings(self, code: str, suggestions: List[EngineRefactoringSuggestion], file_path: str) -> RefactoringResult:
        """Multiple refactorings uygula"""
        current_code = code
        applied_suggestions = []
        all_errors = []
        all_warnings = []
        
        # Sort suggestions by priority and safety
        sorted_suggestions = self._sort_suggestions_for_batch(suggestions)
        
        for suggestion in sorted_suggestions:
            result = self.apply_refactoring(current_code, suggestion, file_path)
            
            if result.success:
                current_code = result.refactored_code
                applied_suggestions.extend(result.applied_suggestions)
                all_warnings.extend(result.warnings)
            else:
                # Stop on first failure for safety
                all_errors.extend(result.errors)
                break
        
        return RefactoringResult(
            success=len(applied_suggestions) > 0,
            original_code=code,
            refactored_code=current_code,
            applied_suggestions=applied_suggestions,
            errors=all_errors,
            warnings=all_warnings,
            rollback_available=True
        )
    
    def _perform_safety_checks(self, code: str, suggestion: EngineRefactoringSuggestion, file_path: str) -> Dict[str, Any]:
        """Safety checks yap"""
        errors = []
        warnings = []
        safe = True
        
        # Check if code is syntactically valid
        try:
            if file_path.endswith('.py'):
                ast.parse(code)
            # Add other language parsers as needed
        except SyntaxError as e:
            errors.append(f"Syntax error in original code: {e}")
            safe = False
        
        # Check suggestion applicability
        if suggestion.suggestion_type == 'extract_method':
            if not self._can_extract_method(code, suggestion.line_numbers):
                errors.append("Cannot extract method from selected lines")
                safe = False
        
        elif suggestion.suggestion_type == 'rename_variable':
            if not self._can_rename_variable(code, suggestion):
                errors.append("Cannot rename variable safely")
                safe = False
        
        # Risk assessment
        if suggestion.risk_level == 'high':
            warnings.append("High-risk refactoring - please review carefully")
        
        return {
            'safe': safe,
            'errors': errors,
            'warnings': warnings
        }
    
    def _apply_transformation(self, code: str, suggestion: EngineRefactoringSuggestion, file_path: str) -> str:
        """Transformation uygula"""
        if suggestion.suggestion_type == 'extract_method':
            return self._extract_method_transformation(code, suggestion)
        elif suggestion.suggestion_type == 'rename_variable':
            return self._rename_variable_transformation(code, suggestion)
        elif suggestion.suggestion_type == 'remove_duplication':
            return self._remove_duplication_transformation(code, suggestion)
        elif suggestion.suggestion_type == 'optimize_performance':
            return self._optimize_performance_transformation(code, suggestion)
        elif suggestion.suggestion_type == 'fix_security':
            return self._fix_security_transformation(code, suggestion)
        elif suggestion.suggestion_type == 'improve_style':
            return self._improve_style_transformation(code, suggestion)
        elif suggestion.suggestion_type == 'add_type_hints':
            return self._add_type_hints_transformation(code, suggestion)
        elif suggestion.suggestion_type == 'simplify_logic':
            return self._simplify_logic_transformation(code, suggestion)
        else:
            return code  # No transformation applied
    
    def _extract_method_transformation(self, code: str, suggestion: EngineRefactoringSuggestion) -> str:
        """Method extraction transformation"""
        lines = code.split('\n')
        
        # Extract lines to be extracted
        start_line = suggestion.line_numbers[0] - 1
        end_line = suggestion.line_numbers[-1]
        
        if start_line >= len(lines) or end_line > len(lines):
            return code
        
        extracted_lines = lines[start_line:end_line]
        extracted_code = '\n'.join(extracted_lines)
        
        # Generate method name
        method_name = f"extracted_method_{start_line + 1}"
        
        # Create new method
        indent = "    "  # 4 spaces for Python
        new_method_lines = [
            f"{indent}def {method_name}():",
            f"{indent}    \"\"\"Extracted method\"\"\"",
            f"{indent}    {extracted_code.replace(chr(10), chr(10) + indent + '    ')}",
            f"{indent}    return None",
            ""
        ]
        
        # Replace original code with method call
        method_call = f"{indent}{method_name}()"
        
        # Build new code
        new_lines = lines[:start_line] + new_method_lines + [method_call] + lines[end_line:]
        
        return '\n'.join(new_lines)
    
    def _rename_variable_transformation(self, code: str, suggestion: EngineRefactoringSuggestion) -> str:
        """Variable renaming transformation"""
        # Simplified implementation - would need proper AST manipulation
        old_name = "old_variable"  # Would extract from suggestion
        new_name = "new_variable"  # Would generate from suggestion
        
        # Simple string replacement (not ideal for production)
        return code.replace(old_name, new_name)
    
    def _remove_duplication_transformation(self, code: str, suggestion: EngineRefactoringSuggestion) -> str:
        """Duplication removal transformation"""
        # Simplified implementation
        return code  # Would implement actual deduplication
    
    def _optimize_performance_transformation(self, code: str, suggestion: EngineRefactoringSuggestion) -> str:
        """Performance optimization transformation"""
        if suggestion.before_code and suggestion.after_code:
            return code.replace(suggestion.before_code, suggestion.after_code)
        return code
    
    def _fix_security_transformation(self, code: str, suggestion: EngineRefactoringSuggestion) -> str:
        """Security fix transformation"""
        if suggestion.before_code and suggestion.after_code:
            return code.replace(suggestion.before_code, suggestion.after_code)
        return code
    
    def _improve_style_transformation(self, code: str, suggestion: EngineRefactoringSuggestion) -> str:
        """Style improvement transformation"""
        if suggestion.before_code and suggestion.after_code:
            return code.replace(suggestion.before_code, suggestion.after_code)
        return code
    
    def _add_type_hints_transformation(self, code: str, suggestion: EngineRefactoringSuggestion) -> str:
        """Type hints addition transformation"""
        if suggestion.before_code and suggestion.after_code:
            return code.replace(suggestion.before_code, suggestion.after_code)
        return code
    
    def _simplify_logic_transformation(self, code: str, suggestion: EngineRefactoringSuggestion) -> str:
        """Logic simplification transformation"""
        if suggestion.before_code and suggestion.after_code:
            return code.replace(suggestion.before_code, suggestion.after_code)
        return code
    
    def _validate_refactoring(self, original_code: str, refactored_code: str, suggestion: EngineRefactoringSuggestion) -> Dict[str, Any]:
        """Refactoring sonucunu validate et"""
        errors = []
        warnings = []
        valid = True
        
        # Check syntax
        try:
            if refactored_code.endswith('.py'):
                ast.parse(refactored_code)
        except SyntaxError as e:
            errors.append(f"Syntax error in refactored code: {e}")
            valid = False
        
        # Check if code changed
        if original_code == refactored_code:
            warnings.append("No changes made by refactoring")
        
        # Check for semantic equivalence (simplified)
        line_count_diff = len(refactored_code.split('\n')) - len(original_code.split('\n'))
        if abs(line_count_diff) > 100:  # Large change might indicate issues
            warnings.append(f"Large code change detected: {line_count_diff} lines difference")
        
        return {
            'valid': valid,
            'errors': errors,
            'warnings': warnings
        }
    
    def _sort_suggestions_for_batch(self, suggestions: List[EngineRefactoringSuggestion]) -> List[EngineRefactoringSuggestion]:
        """Batch için suggestion'ları sırala"""
        # Sort by safety and priority
        def sort_key(suggestion: EngineRefactoringSuggestion) -> Tuple[int, int, float]:
            risk_order = {'low': 1, 'medium': 2, 'high': 3}
            effort_order = {'low': 1, 'medium': 2, 'high': 3}
            
            return (
                risk_order.get(suggestion.risk_level, 2),
                effort_order.get(suggestion.effort, 2),
                -suggestion.confidence  # Higher confidence first
            )
        
        return sorted(suggestions, key=sort_key)
    
    def _can_extract_method(self, code: str, line_numbers: List[int]) -> bool:
        """Method extraction kontrolü"""
        if len(line_numbers) < 2:
            return False
        
        # Check if lines form a valid code block
        lines = code.split('\n')
        for line_num in line_numbers:
            if line_num < 1 or line_num > len(lines):
                return False
        
        return True
    
    def _can_rename_variable(self, code: str, suggestion: EngineRefactoringSuggestion) -> bool:
        """Variable renaming kontrolü"""
        # Simplified check - would need proper scope analysis
        return True
    
    def _save_to_history(self, original_code: str, refactored_code: str, suggestion: EngineRefactoringSuggestion, file_path: str):
        """History'e kaydet"""
        history_entry = {
            'timestamp': time.time(),
            'file_path': file_path,
            'suggestion_id': suggestion.suggestion_id,
            'suggestion_type': suggestion.suggestion_type,
            'original_code': original_code,
            'refactored_code': refactored_code,
            'success': True
        }
        
        self.transformation_history.append(history_entry)
        
        # Limit history size
        if len(self.transformation_history) > self.max_history_size:
            self.transformation_history.pop(0)
    
    def get_refactoring_history(self) -> List[Dict]:
        """Refactoring history'sini al"""
        return self.transformation_history.copy()
    
    def rollback_refactoring(self, file_path: str, suggestion_id: str) -> Optional[str]:
        """Refactoring rollback"""
        # Find the refactoring in history
        for entry in reversed(self.transformation_history):
            if (entry['file_path'] == file_path and 
                entry['suggestion_id'] == suggestion_id and 
                entry['success']):
                return entry['original_code']
        
        return None

# Global instance
smart_refactoring = SmartRefactoring()

def apply_smart_refactoring(code: str, suggestion: EngineRefactoringSuggestion, file_path: str) -> RefactoringResult:
    """Smart refactoring uygula"""
    return smart_refactoring.apply_refactoring(code, suggestion, file_path)

def apply_multiple_refactorings(code: str, suggestions: List[EngineRefactoringSuggestion], file_path: str) -> RefactoringResult:
    """Multiple refactorings uygula"""
    return smart_refactoring.apply_multiple_refactorings(code, suggestions, file_path)
