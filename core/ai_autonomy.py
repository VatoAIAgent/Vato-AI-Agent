"""
AI Autonomy System - Yapay Zeka İnsiyatif Yönetim Sistemi
AI'ın kendi kararlar almasını sağlayan gelişmiş otonom sistem
"""

from __future__ import annotations

import ast
from dataclasses import dataclass
from enum import Enum

class AutonomyLevel(Enum):
    """AI otonomi seviyeleri"""
    MINIMAL = "minimal"      # Sadece temel işlemler
    BALANCED = "balanced"    # Dengeli kararlar
    FULL = "full"            # Tam otonomi

class TestStrategy(Enum):
    """Test stratejisi türleri"""
    UNIT = "unit"                    # Unit test
    INTEGRATION = "integration"      # Integration test
    E2E = "e2e"                      # End-to-end test
    NONE = "none"                    # Test yok

class ReviewDepth(Enum):
    """Kod inceleme derinliği"""
    QUICK = "quick"          # Hızlı göz at
    STANDARD = "standard"    # Standart review
    DEEP = "deep"            # Derinlemesine

class OptimizationLevel(Enum):
    """Optimizasyon seviyesi"""
    NONE = "none"            # Optimizasyon yok
    BASIC = "basic"          # Temel optimizasyon
    AGGRESSIVE = "aggressive" # Agresif optimizasyon

class SecurityLevel(Enum):
    """Güvenlik kontrol seviyesi"""
    BASIC = "basic"          # Temel kontrol
    STANDARD = "standard"    # Standart audit
    STRICT = "strict"        # Sıkı audit

@dataclass
class AutonomyDecision:
    """AI otonomi kararı"""
    action: str
    confidence: float
    reason: str
    parameters: dict[str, object]

class AIAutonomyManager:
    """
    AI Otonomi Yönetim Sistemi
    AI'ın kendi kararlar almasını sağlar
    """
    
    def __init__(self, settings=None):
        self.settings = settings
        self.confidence_history = []
        self.decision_log = []

    def log_decision(self, decision: AutonomyDecision) -> None:
        """Kararı hafızaya alır ve geçmişi bounded tutar."""
        self.confidence_history.append(decision.confidence)
        self.decision_log.append({
            "action": decision.action,
            "confidence": decision.confidence,
            "reason": decision.reason,
            "parameters": dict(decision.parameters),
        })
        if len(self.confidence_history) > 200:
            self.confidence_history = self.confidence_history[-100:]
        if len(self.decision_log) > 200:
            self.decision_log = self.decision_log[-100:]
        
    # 1. AUTO-FIX: Kendi Kendine Düzeltme
    def should_auto_fix(self, error_type: str, error_severity: str, 
                       fix_complexity: str) -> AutonomyDecision:
        """
        AI hata düzeltme kararı verir
        
        Args:
            error_type: Hata türü (syntax, logic, runtime)
            error_severity: Şiddet (low, medium, high, critical)
            fix_complexity: Düzeltme karmaşıklığı (simple, moderate, complex)
        
        Returns:
            AutonomyDecision: AI'ın kararı
        """
        confidence = 0.0
        reason = ""
        should_fix = False
        
        # Basit syntax hataları → %95+ emin, otomatik düzelt
        if error_type == "syntax" and fix_complexity == "simple":
            confidence = 0.95
            reason = "Basit syntax hatası, otomatik düzeltilebilir"
            should_fix = True
            
        # Orta şiddetli logic hataları → %70 emin, kullanıcıya sormadan düzelt
        elif error_type == "logic" and error_severity in ["low", "medium"]:
            confidence = 0.75
            reason = "Orta seviye logic hatası, AI düzeltebilir"
            should_fix = True
            
        # Karmaşık hatalar → %50, kullanıcıya sor
        elif fix_complexity == "complex":
            confidence = 0.50
            reason = "Karmaşık hata, kullanıcı onayı gerekebilir"
            should_fix = False
            
        # Critical hatalar → %30, asla otomatik düzeltme
        elif error_severity == "critical":
            confidence = 0.30
            reason = "Kritik hata, AI otomatik düzeltmemeli"
            should_fix = False
        
        else:
            confidence = 0.60
            reason = "Standart düzeltme prosedürü"
            should_fix = True
        
        return AutonomyDecision(
            action="auto_fix" if should_fix else "ask_user",
            confidence=confidence,
            reason=reason,
            parameters={"error_type": error_type, "severity": error_severity}
        )
    
    # 2. TEST STRATEJİSİ SEÇİMİ
    def select_test_strategy(self, code_complexity: int, 
                            function_count: int,
                            has_external_deps: bool) -> AutonomyDecision:
        """
        AI hangi test stratejisini kullanacağına karar verir
        
        Args:
            code_complexity: Kod karmaşıklığı (1-10)
            function_count: Fonksiyon sayısı
            has_external_deps: Dış bağımlılık var mı
        """
        # Basit fonksiyonlar → Unit test yeterli
        if function_count <= 3 and code_complexity <= 3:
            return AutonomyDecision(
                action=TestStrategy.UNIT.value,
                confidence=0.90,
                reason="Basit fonksiyonlar için unit test yeterli",
                parameters={"coverage_target": 80}
            )
        
        # Database/API çağrıları var → Integration test
        elif has_external_deps:
            return AutonomyDecision(
                action=TestStrategy.INTEGRATION.value,
                confidence=0.85,
                reason="Dış bağımlılıklar var, integration test gerekli",
                parameters={"mock_external": True}
            )
        
        # Karmaşık user flow → E2E test
        elif code_complexity >= 7 and function_count >= 10:
            return AutonomyDecision(
                action=TestStrategy.E2E.value,
                confidence=0.80,
                reason="Karmaşık akış, E2E test gerekli",
                parameters={"scenario_count": 3}
            )
        
        else:
            return AutonomyDecision(
                action=TestStrategy.UNIT.value,
                confidence=0.75,
                reason="Varsayılan olarak unit test",
                parameters={"coverage_target": 70}
            )
    
    # 3. KOD İNCELEME DERİNLİĞİ
    def determine_review_depth(self, change_size: int, 
                              is_critical_file: bool,
                              author_experience: str) -> AutonomyDecision:
        """
        AI kod inceleme derinliğine karar verir
        
        Args:
            change_size: Değişiklik boyutu (satır)
            is_critical_file: Kritik dosya mı
            author_experience: Yazar deneyimi (junior, mid, senior)
        """
        # Kritik dosya → Derin inceleme
        if is_critical_file:
            return AutonomyDecision(
                action=ReviewDepth.DEEP.value,
                confidence=0.95,
                reason="Kritik dosya, derinlemesine inceleme gerekli",
                parameters={"security_focus": True}
            )
        
        # Junior developer → Standart inceleme
        elif author_experience == "junior":
            return AutonomyDecision(
                action=ReviewDepth.STANDARD.value,
                confidence=0.80,
                reason="Junior kod, dikkatli inceleme",
                parameters={"mentor_mode": True}
            )
        
        # Küçük değişiklik → Hızlı inceleme
        elif change_size <= 10:
            return AutonomyDecision(
                action=ReviewDepth.QUICK.value,
                confidence=0.90,
                reason="Küçük değişiklik, hızlı review yeterli",
                parameters={"auto_approve": True}
            )
        
        else:
            return AutonomyDecision(
                action=ReviewDepth.STANDARD.value,
                confidence=0.75,
                reason="Standart inceleme prosedürü",
                parameters={}
            )
    
    # 4. REFACTORING ZAMANLAMASI
    def should_refactor_now(self, technical_debt_score: float,
                           code_smell_count: int,
                           current_sprint_phase: str) -> AutonomyDecision:
        """
        AI refactoring zamanlamasına karar verir
        
        Args:
            technical_debt_score: Teknik borç skoru (0-100)
            code_smell_count: Kod smell sayısı
            current_sprint_phase: Sprint fazı (planning, development, testing, deployment)
        """
        # Yüksek teknik borç → Hemen refactor
        if technical_debt_score >= 70:
            return AutonomyDecision(
                action="refactor_now",
                confidence=0.90,
                reason="Yüksek teknik borç, acil refactor gerekli",
                parameters={"priority": "high", "scope": "targeted"}
            )
        
        # Development fazı ve code smell var → Boy Scout Rule
        elif current_sprint_phase == "development" and code_smell_count >= 3:
            return AutonomyDecision(
                action="boy_scout_refactor",
                confidence=0.85,
                reason="Gitmeden önce ortalığı temizle",
                parameters={"max_time": 15}  # 15 dakika sınırı
            )
        
        # Testing fazı → Refactor ertele
        elif current_sprint_phase == "testing":
            return AutonomyDecision(
                action="defer_refactor",
                confidence=0.80,
                reason="Test fazında refactor riskli, sonraya ertele",
                parameters={"todo_item": f"Refactor: {code_smell_count} code smells"}
            )
        
        else:
            return AutonomyDecision(
                action="minor_cleanup",
                confidence=0.70,
                reason="Küçük temizlik yeterli",
                parameters={}
            )
    
    # 5. DOKÜMANTASYON ÜRETİMİ
    def determine_doc_level(self, is_public_api: bool,
                           function_complexity: int,
                           has_examples: bool) -> AutonomyDecision:
        """
        AI dokümantasyon seviyesine karar verir
        
        Args:
            is_public_api: Public API mi
            function_complexity: Fonksiyon karmaşıklığı
            has_examples: Örnek var mı
        """
        # Public API → Detaylı docstring
        if is_public_api:
            return AutonomyDecision(
                action="detailed_docstring",
                confidence=0.95,
                reason="Public API, detaylı dokümantasyon gerekli",
                parameters={
                    "include_params": True,
                    "include_returns": True,
                    "include_examples": not has_examples,
                    "include_raises": True
                }
            )
        
        # Karmaşık private fonksiyon → Moderate docstring
        elif function_complexity >= 5:
            return AutonomyDecision(
                action="moderate_docstring",
                confidence=0.80,
                reason="Karmaşık fonksiyon, açıklama gerekli",
                parameters={
                    "include_params": True,
                    "include_returns": True,
                    "include_examples": False,
                    "include_raises": False
                }
            )
        
        # Basit private → Minimal yorum
        else:
            return AutonomyDecision(
                action="minimal_comment",
                confidence=0.85,
                reason="Basit fonksiyon, minimal dokümantasyon yeterli",
                parameters={"one_liner": True}
            )
    
    # 6. BAĞIMLILIK/IMPORT YÖNETİMİ
    def analyze_imports(self, code: str, file_path: str) -> AutonomyDecision:
        """
        AI import yönetimine karar verir
        
        Args:
            code: Kod içeriği
            file_path: Dosya yolu
        """
        try:
            tree = ast.parse(code)
            imports = [node for node in ast.walk(tree) if isinstance(node, (ast.Import, ast.ImportFrom))]
            
            # Gereksiz import tespiti
            used_names = set()
            for node in ast.walk(tree):
                if isinstance(node, ast.Name):
                    used_names.add(node.id)
            
            unused_imports = []
            for imp in imports:
                if isinstance(imp, ast.Import):
                    for alias in imp.names:
                        if alias.asname:
                            if alias.asname not in used_names:
                                unused_imports.append(alias.asname)
                        elif alias.name not in used_names:
                            unused_imports.append(alias.name)
            
            if unused_imports:
                return AutonomyDecision(
                    action="clean_imports",
                    confidence=0.90,
                    reason=f"{len(unused_imports)} kullanılmayan import tespit edildi",
                    parameters={"unused_imports": unused_imports, "auto_remove": True}
                )
            
            # Eksik import tespiti (basit)
            undefined_names = used_names - set(self._get_builtin_names())
            if undefined_names:
                return AutonomyDecision(
                    action="check_missing_imports",
                    confidence=0.70,
                    reason="Potansiyel eksik importlar tespit edildi",
                    parameters={"undefined_names": list(undefined_names)}
                )
            
            return AutonomyDecision(
                action="no_action",
                confidence=0.95,
                reason="Importlar düzgün",
                parameters={}
            )
            
        except Exception as e:
            return AutonomyDecision(
                action="error",
                confidence=0.0,
                reason=f"Import analizi hatası: {e}",
                parameters={}
            )
    
    def _get_builtin_names(self) -> set[str]:
        """Built-in isimleri döndürür"""
        import builtins
        return set(dir(builtins)) | {"os", "sys", "json", "re", "logging", "typing"}
    
    # 7. PERFORMANS OPTİMİZASYON SEVİYESİ
    def select_optimization_level(self, performance_critical: bool,
                                  current_complexity: int,
                                  user_preference: str) -> AutonomyDecision:
        """
        AI optimizasyon seviyesine karar verir
        
        Args:
            performance_critical: Performans kritik mi
            current_complexity: Mevcut karmaşıklık
            user_preference: Kullanıcı tercihi (fast, balanced, optimized)
        """
        # Kullanıcı hızlı sonuç istiyor → Optimizasyon yok
        if user_preference == "fast":
            return AutonomyDecision(
                action=OptimizationLevel.NONE.value,
                confidence=0.95,
                reason="Kullanıcı hızlı sonuç istiyor, optimizasyon atlanıyor",
                parameters={}
            )
        
        # Performans kritik → Agresif optimizasyon
        elif performance_critical:
            return AutonomyDecision(
                action=OptimizationLevel.AGGRESSIVE.value,
                confidence=0.85,
                reason="Performans kritik, agresif optimizasyon gerekli",
                parameters={"cache_results": True, "parallelize": True}
            )
        
        # Dengeli → Temel optimizasyon
        elif user_preference == "balanced":
            return AutonomyDecision(
                action=OptimizationLevel.BASIC.value,
                confidence=0.80,
                reason="Dengeli optimizasyon",
                parameters={"loop_unrolling": True, "dead_code_elimination": True}
            )
        
        else:
            return AutonomyDecision(
                action=OptimizationLevel.NONE.value,
                confidence=0.75,
                reason="Varsayılan: optimizasyon yok",
                parameters={}
            )
    
    # 8. GÜVENLİK KONTROLÜ DERİNLİĞİ
    def determine_security_level(self, handles_user_input: bool,
                                has_network_ops: bool,
                                file_operations: bool) -> AutonomyDecision:
        """
        AI güvenlik audit seviyesine karar verir
        
        Args:
            handles_user_input: Kullanıcı inputu var mı
            has_network_ops: Network operasyonu var mı
            file_operations: Dosya işlemi var mı
        """
        risk_score = 0
        if handles_user_input:
            risk_score += 40
        if has_network_ops:
            risk_score += 30
        if file_operations:
            risk_score += 30
        
        # Yüksek risk → Sıkı audit
        if risk_score >= 70:
            return AutonomyDecision(
                action=SecurityLevel.STRICT.value,
                confidence=0.95,
                reason="Yüksek riskli kod, sıkı güvenlik auditi gerekli",
                parameters={
                    "check_injection": True,
                    "check_xss": True,
                    "check_path_traversal": True,
                    "check_ssrf": True
                }
            )
        
        # Orta risk → Standart audit
        elif risk_score >= 40:
            return AutonomyDecision(
                action=SecurityLevel.STANDARD.value,
                confidence=0.85,
                reason="Orta risk, standart güvenlik kontrolü",
                parameters={
                    "check_injection": handles_user_input,
                    "check_path_traversal": file_operations
                }
            )
        
        # Düşük risk → Temel kontrol
        else:
            return AutonomyDecision(
                action=SecurityLevel.BASIC.value,
                confidence=0.90,
                reason="Düşük risk, temel kontrol yeterli",
                parameters={"check_common_vulnerabilities": True}
            )
    
    # 9. BAĞLAM YÖNETİMİ (CONTEXT)
    def select_context_files(self, main_file: str, 
                            all_files: list[str],
                            max_context_size: int = 10) -> AutonomyDecision:
        """
        AI hangi dosyaları analiz edeceğine karar verir
        
        Args:
            main_file: Ana dosya
            all_files: Tüm dosyalar
            max_context_size: Maksimum bağlam boyutu
        """
        # Dosya ilişkilerini analiz et (basit heuristic)
        related_files = []
        main_name = main_file.replace('.py', '')
        
        for file in all_files:
            if file == main_file:
                continue
            
            file_name = file.replace('.py', '')
            
            # İsim benzerliği
            if main_name in file_name or file_name in main_name:
                related_files.append(file)
            
            # Test dosyası
            elif 'test' in file_name and main_name.replace('_', '') in file_name.replace('_', ''):
                related_files.append(file)
            
            # Config/Utils
            elif any(x in file_name for x in ['config', 'utils', 'common', 'constants']):
                related_files.append(file)
        
        # Sınırla
        selected = related_files[:max_context_size]
        
        return AutonomyDecision(
            action="select_context",
            confidence=0.80,
            reason=f"{len(selected)} ilgili dosya seçildi",
            parameters={
                "selected_files": selected,
                "main_file": main_file,
                "total_files": len(all_files)
            }
        )
    
    # 10. GÜVEN EŞİĞİ (CONFIDENCE THRESHOLD)
    def evaluate_confidence(self, confidence_score: float,
                         action_type: str,
                         impact_level: str) -> AutonomyDecision:
        """
        AI güven skoruna göre karar verir
        
        Args:
            confidence_score: Güven skoru (0-1)
            action_type: Aksiyon tipi
            impact_level: Etki seviyesi (low, medium, high, critical)
        """
        # %90+ → Direkt uygula
        if confidence_score >= 0.90:
            return AutonomyDecision(
                action="auto_execute",
                confidence=confidence_score,
                reason="Yüksek güven, direkt uygulanıyor",
                parameters={"skip_confirmation": True}
            )
        
        # %70-90 → Uygula ama logla
        elif confidence_score >= 0.70:
            return AutonomyDecision(
                action="execute_with_log",
                confidence=confidence_score,
                reason="İyi güven, uygulanıyor ve loglanıyor",
                parameters={"log_level": "info"}
            )
        
        # %50-70 → Kullanıcıya öner
        elif confidence_score >= 0.50:
            return AutonomyDecision(
                action="suggest_to_user",
                confidence=confidence_score,
                reason="Orta güven, kullanıcıya öneriliyor",
                parameters={"show_preview": True}
            )
        
        # %50 altı → Reddet
        else:
            return AutonomyDecision(
                    action="reject",
                    confidence=confidence_score,
                    reason="Düşük güven, otomatik işlem uygulanmadı",
                    parameters={
                        "require_confirmation": True,
                    }
            )

# Global instance
_autonomy_manager = None


def get_autonomy_manager(settings=None):
    """Global autonomy manager instance"""
    global _autonomy_manager
    if _autonomy_manager is None:
        _autonomy_manager = AIAutonomyManager(settings)
    return _autonomy_manager


def reset_autonomy_manager():
    global _autonomy_manager
    _autonomy_manager = None
