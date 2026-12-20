"""
Batch processing system for optimizing multiple AI requests.
"""

import time
import threading
from typing import List, Dict, Any, Optional
from collections.abc import Callable
from dataclasses import dataclass
from queue import Queue, Empty
from concurrent.futures import ThreadPoolExecutor, as_completed
import logging

@dataclass
class BatchRequest:
    """Batch request verisi"""
    id: str
    messages: List[Dict]
    callback: Callable
    priority: int = 0
    is_continuation: bool = False
    created_at: Optional[float] = None
    
    def __post_init__(self):
        if self.created_at is None:
            self.created_at = time.time()

@dataclass
class BatchResponse:
    """Batch response verisi"""
    request_id: str
    content: str
    success: bool
    error: Optional[str] = None
    processing_time: float = 0

class BatchProcessor:
    """Batch processing sistemi"""
    
    def __init__(self, ai_engine, batch_size: Optional[int] = None, batch_timeout: float = 0.5):
        self.ai_engine = ai_engine
        # Adaptive batch size and workers
        try:
            from core.adaptive_config import adaptive_get_int
            _default_batch = adaptive_get_int('batch_max_workers')
            _default_workers = adaptive_get_int('batch_max_workers')
        except Exception:
            _default_batch, _default_workers = 5, 3
        
        self.batch_size = batch_size if batch_size is not None else _default_batch
        self.batch_timeout = batch_timeout
        self.request_queue = Queue()
        self.is_running = False
        self.batch_thread: Optional[threading.Thread] = None
        self.executor = ThreadPoolExecutor(max_workers=_default_workers)
        
        # Performans metrikleri
        self.metrics: Dict[str, float] = {
            "total_requests": 0.0,
            "batched_requests": 0.0,
            "individual_requests": 0.0,
            "avg_batch_time": 0.0,
            "avg_individual_time": 0.0,
            "batch_efficiency": 0.0
        }
    
    def start(self):
        """Batch processor'ı başlat"""
        if not self.is_running:
            self.is_running = True
            self.batch_thread = threading.Thread(target=self._batch_worker, daemon=True)
            self.batch_thread.start()
            logging.info("Batch processor started")
    
    def stop(self):
        """Batch processor'ı durdur"""
        self.is_running = False
        if self.batch_thread:
            self.batch_thread.join(timeout=1.0)
        self.executor.shutdown(wait=True)
        logging.info("Batch processor stopped")
    
    def add_request(self, request: BatchRequest):
        """Yeni request ekle"""
        self.request_queue.put(request)
        self.metrics["total_requests"] += 1
        logging.debug(f"Request added to queue: {request.id}")
    
    def _batch_worker(self):
        """Batch worker thread"""
        while self.is_running:
            try:
                # Request'leri topla
                batch = self._collect_batch()
                if batch:
                    self._process_batch(batch)
                else:
                    # Batch yoksa kısa bekle
                    time.sleep(0.1)
                    
            except Exception as e:
                logging.debug(f"Batch processing error ignored: {e}")
                logging.error(f"Batch worker error: {e}")
    
    def _collect_batch(self) -> List[BatchRequest]:
        """Batch için request'leri topla"""
        batch = []
        deadline = time.time() + self.batch_timeout
        
        while len(batch) < self.batch_size and time.time() < deadline:
            try:
                # Queue'dan request al
                request = self.request_queue.get(timeout=0.05)
                batch.append(request)
                
                # Yüksek priority request'leri hemen işle
                if request.priority > 5 and len(batch) >= 1:
                    break
                    
            except Empty:
                continue
        
        return batch
    
    def _process_batch(self, batch: List[BatchRequest]):
        """Batch'i işle"""
        start_time = time.time()
        
        try:
            if len(batch) == 1 and batch[0].priority > 5:
                # High priority single request processed directly
                self._process_individual(batch[0])
                self.metrics["individual_requests"] += 1
            else:
                # Process batch
                self._process_batch_requests(batch)
                self.metrics["batched_requests"] += len(batch)
                
        except Exception as e:
            logging.debug(f"Batch processing error ignored: {e}")
            logging.error(f"[SECURITY] Batch processing error: {e}")
            # Process individually on error
            for request in batch:
                self._process_individual(request)
                self.metrics["individual_requests"] += 1
        
        # Update metrics
        batch_time = time.time() - start_time
        self._update_metrics(batch_time, len(batch))
    
    def _process_batch_requests(self, batch: List[BatchRequest]):
        """Batch request'leri paralel işle"""
        futures = {}
        
        # Tüm request'leri submit et
        for request in batch:
            future = self.executor.submit(self._execute_request, request)
            futures[future] = request
        
        # Sonuçları bekle ve callback'leri çağır
        for future in as_completed(futures):
            request = futures[future]
            try:
                response = future.result()
                # Callback'i çağır
                if request.callback:
                    request.callback(response)
                    
            except Exception as e:
                logging.debug(f"Batch processing error ignored: {e}")
                # Hata durumunda error callback
                error_response = BatchResponse(
                    request_id=request.id,
                    content="",
                    success=False,
                    error=str(e)
                )
                if request.callback:
                    request.callback(error_response)
    
    def _process_individual(self, request: BatchRequest):
        """Tek request'i işle"""
        try:
            response = self._execute_request(request)
            if request.callback:
                request.callback(response)
                
        except Exception as e:
            error_response = BatchResponse(
                request_id=request.id,
                content="",
                success=False,
                error=str(e)
            )
            if request.callback:
                request.callback(error_response)
    
    @staticmethod
    def _extract_stream_text(chunk: Any) -> str:
        if chunk is None:
            return ""
        if isinstance(chunk, str):
            return chunk
        if isinstance(chunk, dict):
            message = chunk.get("message")
            if isinstance(message, dict):
                content = message.get("content")
                if isinstance(content, str):
                    return content
            content = chunk.get("content")
            return content if isinstance(content, str) else ""
        if isinstance(chunk, (list, tuple)):
            return "".join(str(item) for item in chunk)
        return str(chunk)

    def _execute_request(self, request: BatchRequest) -> BatchResponse:
        """Request'i execute et"""
        start_time = time.time()
        
        try:
            # AI engine üzerinden stream al
            stream = self.ai_engine.chat(
                request.messages, 
                stream=True, 
                is_continuation=request.is_continuation
            )
            
            full_response = ""
            for chunk in stream:
                full_response += self._extract_stream_text(chunk)
            
            processing_time = time.time() - start_time
            
            return BatchResponse(
                request_id=request.id,
                content=full_response,
                success=True,
                processing_time=processing_time
            )
            
        except Exception as e:
            processing_time = time.time() - start_time
            return BatchResponse(
                request_id=request.id,
                content="",
                success=False,
                error=str(e),
                processing_time=processing_time
            )
    
    def _update_metrics(self, batch_time: float, batch_size: int):
        """Performans metriklerini güncelle"""
        total_requests = self.metrics["total_requests"]
        
        # Ortalama batch time
        if self.metrics["batched_requests"] > 0:
            self.metrics["avg_batch_time"] = (
                (self.metrics["avg_batch_time"] * self.metrics["batched_requests"] + batch_time) /
                (self.metrics["batched_requests"] + batch_size)
            )
        else:
            self.metrics["avg_batch_time"] = batch_time
        
        # Batch efficiency
        if batch_size > 1:
            self.metrics["batch_efficiency"] = (
                (self.metrics["batch_efficiency"] * (total_requests - batch_size) + batch_size) /
                total_requests
            )
    
    def get_metrics(self) -> Dict[str, Any]:
        """Performans metriklerini döndür"""
        return self.metrics.copy()
    
    def clear_queue(self):
        """Request queue'sini temizle"""
        while not self.request_queue.empty():
            try:
                self.request_queue.get_nowait()
            except Empty:
                break
        logging.info("[SECURITY] Request queue cleared")

class SmartBatchProcessor(BatchProcessor):
    """Akıllı batch processor - pattern learning"""
    
    def __init__(self, ai_engine, **kwargs):
        super().__init__(ai_engine, **kwargs)
        self.request_patterns = {}  # Request pattern'leri
        self.optimization_history = []  # Optimizasyon geçmişi
    
    def add_smart_request(self, messages: List[Dict], callback: Callable, 
                         priority: int = 0, is_continuation: bool = False):
        """Akıllı request ekle"""
        # Pattern analizi
        pattern = self._analyze_pattern(messages)
        
        request = BatchRequest(
            id=f"req_{int(time.time() * 1000)}",
            messages=messages,
            callback=callback,
            priority=priority,
            is_continuation=is_continuation
        )
        
        # Pattern'e göre priority ayarla
        if pattern == "continuation":
            request.priority = max(request.priority, 8)  # Yüksek priority
        elif pattern == "simple_command":
            request.priority = max(request.priority, 3)  # Orta priority
        
        self.add_request(request)
        return request.id
    
    def _analyze_pattern(self, messages: List[Dict]) -> str:
        """Request pattern'ini analiz et"""
        if not messages:
            return "unknown"
        
        last_message = messages[-1]
        
        if last_message["role"] == "user":
            content = last_message["content"].lower()
            
            # Continuation pattern'leri
            if any(word in content for word in ["continue", "devam", "keep going"]):
                return "continuation"
            
            # Basit komutlar
            elif len(content) < 30 and any(word in content for word in ["create", "write", "make", "add"]):
                return "simple_command"
            
            # Kompleks request'ler
            elif len(content) > 100:
                return "complex_request"
            
            # Debug komutları
            elif any(word in content for word in ["debug", "fix", "error", "help"]):
                return "debug_command"
        
        return "general"
    
    def optimize_batch_size(self):
        """Dinamik batch size optimizasyonu"""
        metrics = self.get_metrics()
        
        # Efficiency'e göre batch size ayarla
        if metrics["batch_efficiency"] > 0.8:
            # İyi efficiency, batch size'ı artır
            self.batch_size = min(self.batch_size + 1, 10)
        elif metrics["batch_efficiency"] < 0.5:
            # Düşük efficiency, batch size'ı azalt
            self.batch_size = max(self.batch_size - 1, 2)
        
        logging.info(f"Batch size optimized to: {self.batch_size}")
        
        # Optimizasyon geçmişine ekle
        self.optimization_history.append({
            "timestamp": time.time(),
            "batch_size": self.batch_size,
            "efficiency": metrics["batch_efficiency"]
        })
        
        # Geçmişi sınırla
        if len(self.optimization_history) > 100:
            self.optimization_history = self.optimization_history[-50:]
