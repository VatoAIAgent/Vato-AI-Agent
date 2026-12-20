"""
Sprint 1: Error Prediction System
Iteratif gelişim için temel error prediction modülü
"""

import re
import json
import time
from typing import Dict, List, Optional
from dataclasses import dataclass, field
from collections import defaultdict
import logging

@dataclass
class ErrorPattern:
    """Error pattern data structure"""
    pattern_id: str
    error_type: str
    pattern: str
    severity: str
    confidence: float
    prevention_tip: str
    examples: List[str] = field(default_factory=list)
    success_rate: float = 0.0

class ErrorPredictor:
    """Iteratif error prediction system"""
    
    def __init__(self):
        self.patterns: Dict[str, ErrorPattern] = {}
        self.prediction_history: List[Dict] = []
        self.success_tracker: Dict[str, Dict] = defaultdict(lambda: {'predicted': 0, 'correct': 0})
        self.learning_rate = 0.1
        self._initialize_basic_patterns()
    
    def _initialize_basic_patterns(self):
        """Temel error pattern'lerini başlat"""
        # Syntax hataları
        syntax_patterns = [
            ErrorPattern(
                pattern_id="unclosed_bracket",
                error_type="syntax",
                pattern=r"[\[\{\(][^)\]\}]*$",
                severity="medium",
                confidence=0.7,
                prevention_tip="Parantezleri kapatmayı unutmayın",
                examples=["function test(", "if (condition", "let obj = {"]
            ),
            ErrorPattern(
                pattern_id="missing_semicolon",
                error_type="syntax", 
                pattern=r"^[^;]*\n(?!\s*//|\s*\n|\s*\})",
                severity="low",
                confidence=0.6,
                prevention_tip="Satır sonuna noktalı virgül ekleyin",
                examples=["let x = 5", "console.log('hello')", "return true"]
            ),
            ErrorPattern(
                pattern_id="unclosed_string",
                error_type="syntax",
                pattern=r'''(?:^[^"']*["'][^"']*$)|(?:^[^"']*["'][^"']*["'][^"']*["'][^"']*$)''',
                severity="high",
                confidence=0.8,
                prevention_tip="String tırnaklarını kapatın",
                examples=['console.log("hello', 'let text = \'test', "return \"value"]
            ),
            ErrorPattern(
                pattern_id="invalid_assignment",
                error_type="syntax",
                pattern=r"^\s*[a-zA-Z_]\w*\s*[^=]\s*[a-zA-Z_]",
                severity="medium", 
                confidence=0.5,
                prevention_tip="Atama operatörü (=) kullanın",
                examples=["let x 5", "const arr []", "var obj {}"]
            )
        ]
        
        # Logic hataları
        logic_patterns = [
            ErrorPattern(
                pattern_id="infinite_loop",
                error_type="logic",
                pattern=r"for\s*\(\s*let\s+\w+\s*=\s*0\s*;\s*\w+\s*[<>]\s*\d+\s*;\s*\w*\+\+.*\)",
                severity="high",
                confidence=0.6,
                prevention_tip="Loop condition'ını kontrol edin",
                examples=["for(let i=0; i<10; i++)", "while(true)"]
            ),
            ErrorPattern(
                pattern_id="null_reference",
                error_type="logic",
                pattern=r"\w+\.\w+\s*(?!\s*=\s*null\s*\|\|)",
                severity="medium",
                confidence=0.4,
                prevention_tip="Null check ekleyin",
                examples=["obj.method()", "data.value", "user.name"]
            ),
            ErrorPattern(
                pattern_id="async_await_missing",
                error_type="logic",
                pattern=r"await\s+\w+\s*(?!\s*\(\s*\))",
                severity="medium",
                confidence=0.5,
                prevention_tip="Async function içinde kullanın",
                examples=["await fetch", "await data", "await result"]
            )
        ]
        
        # Pattern'leri kaydet
        for pattern in syntax_patterns + logic_patterns:
            self.patterns[pattern.pattern_id] = pattern
    
    def predict_errors(self, code: str, context: Optional[Dict] = None) -> List[Dict]:
        """Kodda potansiyel hataları tahmin et"""
        predictions = []
        lines = code.split('\n')
        
        for line_num, line in enumerate(lines, 1):
            for pattern_id, pattern in self.patterns.items():
                if re.search(pattern.pattern, line):
                    prediction = {
                        'line': line_num,
                        'column': self._find_error_position(line, pattern.pattern),
                        'error_type': pattern.error_type,
                        'severity': pattern.severity,
                        'confidence': pattern.confidence,
                        'message': self._generate_error_message(pattern, line),
                        'prevention_tip': pattern.prevention_tip,
                        'pattern_id': pattern_id
                    }
                    predictions.append(prediction)
        
        # Tahmin geçmişini kaydet
        self.prediction_history.append({
            'timestamp': time.time(),
            'predictions': predictions,
            'code_hash': hash(code)
        })
        
        return predictions

    def predict_code_errors(self, code: str, language: Optional[str] = None) -> List[Dict]:
        """Backward-compatible wrapper for AIEngine."""
        context = {"language": language} if isinstance(language, str) and language else None
        return self.predict_errors(code, context)
    
    def _find_error_position(self, line: str, pattern: str) -> int:
        """Hatanın satırdaki pozisyonunu bul"""
        match = re.search(pattern, line)
        return match.start() if match else 0
    
    def _generate_error_message(self, pattern: ErrorPattern, line: str) -> str:
        """Hata mesajı oluştur"""
        messages = {
            "unclosed_bracket": f"Kapatılmamış parantez: {line.strip()}",
            "missing_semicolon": f"Eksik noktalı virgül: {line.strip()}",
            "unclosed_string": f"Kapatılmamış string: {line.strip()}",
            "invalid_assignment": f"Geçersiz atama: {line.strip()}",
            "infinite_loop": f"Potansiyel sonsuz loop: {line.strip()}",
            "null_reference": f"Null reference riski: {line.strip()}",
            "async_await_missing": f"Async/await kullanım hatası: {line.strip()}"
        }
        
        return messages.get(pattern.pattern_id, f"Potansiyel {pattern.error_type} hatası")
    
    def learn_from_feedback(self, prediction_id: str, was_correct: bool):
        """Gerçek sonuçlardan öğren"""
        if prediction_id in self.success_tracker:
            tracker = self.success_tracker[prediction_id]
            tracker['predicted'] += 1
            if was_correct:
                tracker['correct'] += 1
            
            # Pattern confidence'ını güncelle
            if prediction_id in self.patterns:
                pattern = self.patterns[prediction_id]
                success_rate = tracker['correct'] / tracker['predicted']
                pattern.success_rate = success_rate
                
                # Confidence'ı adaptive olarak güncelle
                if success_rate > 0.8:
                    pattern.confidence = min(pattern.confidence + 0.05, 1.0)
                elif success_rate < 0.3:
                    pattern.confidence = max(pattern.confidence - 0.05, 0.1)
    
    def get_accuracy_metrics(self) -> Dict:
        """Accuracy metriklerini al"""
        total_predictions = sum(tracker['predicted'] for tracker in self.success_tracker.values())
        total_correct = sum(tracker['correct'] for tracker in self.success_tracker.values())
        
        overall_accuracy = total_correct / total_predictions if total_predictions > 0 else 0
        
        # Pattern bazında accuracy
        pattern_accuracies = {}
        for pattern_id, tracker in self.success_tracker.items():
            if tracker['predicted'] > 0:
                pattern_accuracies[pattern_id] = tracker['correct'] / tracker['predicted']
        
        return {
            'overall_accuracy': overall_accuracy,
            'total_predictions': total_predictions,
            'pattern_accuracies': pattern_accuracies,
            'pattern_count': len(self.patterns)
        }
    
    def add_new_pattern(self, error_type: str, pattern: str, severity: str, 
                       prevention_tip: str, examples: Optional[List[str]] = None):
        """Yeni pattern ekle"""
        pattern_id = f"custom_{len(self.patterns)}"
        new_pattern = ErrorPattern(
            pattern_id=pattern_id,
            error_type=error_type,
            pattern=pattern,
            severity=severity,
            confidence=0.5,  # Yeni pattern'ler düşük confidence ile başlar
            prevention_tip=prevention_tip,
            examples=examples or []
        )
        
        self.patterns[pattern_id] = new_pattern
        self.success_tracker[pattern_id] = {'predicted': 0, 'correct': 0}
        
        return pattern_id
    
    def improve_pattern(self, pattern_id: str, new_pattern: Optional[str] = None, 
                       new_confidence: Optional[float] = None):
        """Mevcut pattern'i iyileştir"""
        if pattern_id in self.patterns:
            pattern = self.patterns[pattern_id]
            
            if new_pattern:
                pattern.pattern = new_pattern
            if new_confidence is not None:
                pattern.confidence = max(0.1, min(1.0, new_confidence))
    
    def export_patterns(self) -> str:
        """Pattern'leri dışa aktar"""
        patterns_data = {}
        for pattern_id, pattern in self.patterns.items():
            patterns_data[pattern_id] = {
                'error_type': pattern.error_type,
                'pattern': pattern.pattern,
                'severity': pattern.severity,
                'confidence': pattern.confidence,
                'prevention_tip': pattern.prevention_tip,
                'examples': pattern.examples,
                'success_rate': pattern.success_rate
            }
        
        return json.dumps(patterns_data, indent=2)
    
    def import_patterns(self, patterns_json: str):
        """Pattern'leri içe aktar"""
        try:
            patterns_data = json.loads(patterns_json)
            for pattern_id, pattern_data in patterns_data.items():
                self.patterns[pattern_id] = ErrorPattern(
                    pattern_id=pattern_id,
                    error_type=pattern_data['error_type'],
                    pattern=pattern_data['pattern'],
                    severity=pattern_data['severity'],
                    confidence=pattern_data['confidence'],
                    prevention_tip=pattern_data['prevention_tip'],
                    examples=pattern_data.get('examples', []),
                    success_rate=pattern_data.get('success_rate', 0.0)
                )
                self.success_tracker[pattern_id] = {'predicted': 0, 'correct': 0}
        except Exception as e:
            logging.error(f"Pattern import failed: {e}")

# Global instance
error_predictor = ErrorPredictor()

def predict_code_errors(code: str, context: Optional[Dict] = None) -> List[Dict]:
    """Kod hatalarını tahmin et"""
    return error_predictor.predict_errors(code, context)

def get_error_prediction_accuracy() -> Dict:
    """Error prediction accuracy'sini al"""
    return error_predictor.get_accuracy_metrics()

def learn_from_error_feedback(prediction_id: str, was_correct: bool):
    """Error prediction'dan öğren"""
    error_predictor.learn_from_feedback(prediction_id, was_correct)
