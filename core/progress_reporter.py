"""
Progress Reporting System
AI işlemleri için ilerleme bildirim sistemi
UI entegrasyonu ve kullanıcı deneyimi için
"""

import time
import threading
from typing import Optional, Dict, Any
from collections.abc import Callable
from dataclasses import dataclass, field
from enum import Enum
import logging


class ProgressStage(Enum):
    """İlerleme aşamaları"""
    INITIALIZING = "initializing"      # Başlatılıyor
    ANALYZING = "analyzing"            # Analiz ediliyor
    PLANNING = "planning"              # Plan oluşturuluyor
    EXECUTING = "executing"            # Çalıştırılıyor
    VERIFYING = "verifying"            # Doğrulanıyor
    COMPLETED = "completed"            # Tamamlandı
    FAILED = "failed"                  # Başarısız


@dataclass
class ProgressState:
    """İlerleme durumu"""
    stage: ProgressStage
    percent: float  # 0.0 - 100.0
    message: str
    details: Dict[str, Any] = field(default_factory=dict)
    eta_seconds: Optional[float] = None  # Estimated time of arrival
    timestamp: float = field(default_factory=time.time)


class ProgressReporter:
    """
    İlerleme bildirim sistemi
    - Stage-based ilerleme
    - ETA hesaplama
    - Callback entegrasyonu
    - Cancel desteği
    """
    
    def __init__(self, 
                 operation_id: str,
                 callback: Optional[Callable[[ProgressState], None]] = None,
                 total_steps: int = 100):
        self.operation_id = operation_id
        self.callback = callback
        self.total_steps = total_steps
        self.current_step = 0
        self.start_time = time.time()
        self._cancelled = False
        self._lock = threading.Lock()
        
        # Stage weights (her aşamanın yüzde ağırlığı)
        self.stage_weights = {
            ProgressStage.INITIALIZING: 5,
            ProgressStage.ANALYZING: 15,
            ProgressStage.PLANNING: 10,
            ProgressStage.EXECUTING: 60,
            ProgressStage.VERIFYING: 10,
            ProgressStage.COMPLETED: 0,
            ProgressStage.FAILED: 0
        }
        
        self.current_state = ProgressState(
            stage=ProgressStage.INITIALIZING,
            percent=0.0,
            message="Initializing..."
        )
    
    def start_stage(self, stage: ProgressStage, message: str, details: Optional[Dict] = None):
        """
        Yeni aşamaya geç
        
        Args:
            stage: Aşama
            message: Kullanıcı mesajı
            details: Ek detaylar
        """
        with self._lock:
            if self._cancelled:
                return
            
            # Önceki aşamaların ağırlıklarını topla
            completed_percent = 0
            for s in ProgressStage:
                if s.value == stage.value:
                    break
                completed_percent += self.stage_weights.get(s, 0)
            
            self.current_state = ProgressState(
                stage=stage,
                percent=completed_percent,
                message=message,
                details=details or {},
                eta_seconds=self._calculate_eta(completed_percent)
            )
            
            self._notify()
    
    def update_progress(self, 
                       stage: ProgressStage,
                       substage_percent: float,  # 0.0 - 100.0 (mevcut aşama içinde)
                       message: str,
                       details: Optional[Dict] = None):
        """
        İlerlemeyi güncelle
        
        Args:
            stage: Mevcut aşama
            substage_percent: Aşama içindeki ilerleme (0-100)
            message: Güncel mesaj
            details: Ek detaylar
        """
        with self._lock:
            if self._cancelled:
                return
            
            # Önceki aşamaların ağırlıklarını topla
            completed_percent = 0
            for s in ProgressStage:
                if s.value == stage.value:
                    break
                completed_percent += self.stage_weights.get(s, 0)
            
            # Mevcut aşamanın katkısını ekle
            current_stage_weight = self.stage_weights.get(stage, 0)
            current_contribution = (substage_percent / 100.0) * current_stage_weight
            
            total_percent = completed_percent + current_contribution
            
            self.current_state = ProgressState(
                stage=stage,
                percent=min(total_percent, 99.0),  # 100% sadece completed'da
                message=message,
                details=details or {},
                eta_seconds=self._calculate_eta(total_percent)
            )
            
            self._notify()
    
    def complete(self, success: bool = True, message: Optional[str] = None, 
                 result: Any = None):
        """
        İşlemi tamamla
        
        Args:
            success: Başarılı mı
            message: Son mesaj
            result: Sonuç verisi
        """
        with self._lock:
            stage = ProgressStage.COMPLETED if success else ProgressStage.FAILED
            
            self.current_state = ProgressState(
                stage=stage,
                percent=100.0,
                message=message or ("Completed successfully" if success else "Failed"),
                details={"result": result, "success": success, "duration": time.time() - self.start_time}
            )
            
            self._notify()
    
    def cancel(self) -> bool:
        """
        İşlemi iptal et
        
        Returns:
            bool: Başarılı mı
        """
        with self._lock:
            if self._cancelled:
                return False
            
            self._cancelled = True
            self.current_state = ProgressState(
                stage=ProgressStage.FAILED,
                percent=self.current_state.percent,
                message="Cancelled by user",
                details={"cancelled": True}
            )
            
            self._notify()
            logging.info(f"[SECURITY] Operation cancelled: {self.operation_id}")
            return True
    
    def is_cancelled(self) -> bool:
        """İptal edildi mi?"""
        with self._lock:
            return self._cancelled
    
    def _calculate_eta(self, current_percent: float) -> Optional[float]:
        """
        Kalan süreyi hesapla (ETA)
        
        Args:
            current_percent: Mevcut yüzde
            
        Returns:
            Optional[float]: Tahmini kalan saniye
        """
        if current_percent <= 0 or current_percent >= 100:
            return None
        
        elapsed = time.time() - self.start_time
        if elapsed < 1:  # Henüz yeterli veri yok
            return None
        
        # Linear estimation
        total_estimated = elapsed / (current_percent / 100.0)
        remaining = total_estimated - elapsed
        
        return max(0, remaining)
    
    def _notify(self):
        """Callback'i çağır"""
        if self.callback:
            try:
                self.callback(self.current_state)
            except Exception as e:
                logging.debug(f"[SECURITY] Progress callback error: {e}")
    
    def get_state(self) -> ProgressState:
        """Mevcut durumu al"""
        with self._lock:
            return ProgressState(
                stage=self.current_state.stage,
                percent=self.current_state.percent,
                message=self.current_state.message,
                details=self.current_state.details.copy(),
                eta_seconds=self.current_state.eta_seconds
            )


class AIOperationTracker:
    """
    AI operasyon takipçisi
    Birden fazla paralel işlemi takip etme
    """
    
    def __init__(self):
        self.operations: Dict[str, ProgressReporter] = {}
        self._lock = threading.Lock()
        self.global_callback: Optional[Callable[[str, ProgressState], None]] = None
    
    def set_global_callback(self, callback: Callable[[str, ProgressState], None]):
        """Global ilerleme callback'i ayarla"""
        self.global_callback = callback
    
    def start_operation(self, 
                       operation_id: str,
                       total_steps: int = 100,
                       initial_stage: ProgressStage = ProgressStage.INITIALIZING,
                       message: str = "Starting...") -> ProgressReporter:
        """
        Yeni operasyon başlat
        
        Args:
            operation_id: Operasyon ID
            total_steps: Toplam adım sayısı
            initial_stage: Başlangıç aşaması
            message: Başlangıç mesajı
            
        Returns:
            ProgressReporter: Reporter instance
        """
        with self._lock:
            # Global callback wrapper
            def callback(state: ProgressState):
                if self.global_callback:
                    self.global_callback(operation_id, state)
            
            reporter = ProgressReporter(operation_id, callback, total_steps)
            reporter.start_stage(initial_stage, message)
            
            self.operations[operation_id] = reporter
            
            logging.info(f"[SECURITY] Operation started: {operation_id}")
            return reporter
    
    def get_operation(self, operation_id: str) -> Optional[ProgressReporter]:
        """Operasyon reporter'ı al"""
        with self._lock:
            return self.operations.get(operation_id)
    
    def complete_operation(self, operation_id: str, success: bool = True, 
                        message: Optional[str] = None):
        """Operasyonu tamamla"""
        with self._lock:
            if operation_id in self.operations:
                reporter = self.operations[operation_id]
                reporter.complete(success, message)
                
                # Cleanup after some time (optional)
                # del self.operations[operation_id]
    
    def cancel_operation(self, operation_id: str) -> bool:
        """Operasyonu iptal et"""
        with self._lock:
            if operation_id in self.operations:
                return self.operations[operation_id].cancel()
            return False
    
    def get_all_states(self) -> Dict[str, ProgressState]:
        """Tüm operasyonların durumlarını al"""
        with self._lock:
            return {
                op_id: reporter.get_state()
                for op_id, reporter in self.operations.items()
            }
    
    def cleanup_completed(self, max_age: float = 300.0):
        """
        Tamamlanmış operasyonları temizle
        
        Args:
            max_age: Maksimum yaş (saniye) - bu süreden eski completed'ları sil
        """
        current_time = time.time()
        
        with self._lock:
            to_remove = []
            for op_id, reporter in self.operations.items():
                state = reporter.get_state()
                if state.stage in [ProgressStage.COMPLETED, ProgressStage.FAILED]:
                    age = current_time - state.timestamp
                    if age > max_age:
                        to_remove.append(op_id)
            
            for op_id in to_remove:
                del self.operations[op_id]
                logging.debug(f"[SECURITY] Cleaned up operation: {op_id}")


# Global tracker instance
_ai_tracker = None


def get_ai_tracker() -> AIOperationTracker:
    """Global AI operation tracker instance"""
    global _ai_tracker
    if _ai_tracker is None:
        _ai_tracker = AIOperationTracker()
    return _ai_tracker


# UI entegrasyonu için helper fonksiyonlar

def format_progress_for_ui(state: ProgressState) -> Dict[str, Any]:
    """
    ProgressState'i UI formatına çevir
    
    Returns:
        Dict: UI-friendly format
    """
    eta_str = None
    if state.eta_seconds:
        if state.eta_seconds < 60:
            eta_str = f"{int(state.eta_seconds)}s"
        else:
            eta_str = f"{int(state.eta_seconds / 60)}m {int(state.eta_seconds % 60)}s"
    
    return {
        "stage": state.stage.value,
        "percent": round(state.percent, 1),
        "message": state.message,
        "eta": eta_str,
        "details": state.details
    }


def create_simple_progress_callback(update_chat_func: Callable[[str], None]) -> Callable[[ProgressState], None]:
    """
    Basit progress callback oluştur (chat update için)
    
    Args:
        update_chat_func: Chat'i güncelleyen fonksiyon
        
    Returns:
        Callable: Progress callback
    """
    def callback(state: ProgressState):
        ui_data = format_progress_for_ui(state)
        
        # İkon seç
        icon = "⏳"
        if state.stage == ProgressStage.COMPLETED:
            icon = "✅"
        elif state.stage == ProgressStage.FAILED:
            icon = "❌"
        elif state.stage == ProgressStage.EXECUTING:
            icon = "⚙️"
        
        # Mesaj oluştur
        message = f"{icon} {state.message} ({state.percent:.0f}%)"
        if ui_data['eta']:
            message += f" - ETA: {ui_data['eta']}"
        
        # Chat'i güncelle
        update_chat_func(message + "\n")
    
    return callback
