"""
Optimized AI Engine with all performance improvements.
"""

import asyncio
import time
from typing import List, Dict, Any
from collections.abc import AsyncGenerator
from datetime import timedelta
import logging
from core.ai_engine import AIEngine
from core.websocket_stream import WebSocketStreamManager
from core.response_cache import ResponseCache, SmartCache
from core.batch_processor import SmartBatchProcessor
from core.performance_monitor import get_monitor, track_performance, ResponseTimeTracker

class OptimizedAIEngine(AIEngine):
    """Tüm optimizasyonları birleştiren AI Engine"""
    
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        
        # WebSocket manager
        self.websocket_manager = WebSocketStreamManager(self)
        
        # Response cache
        self.response_cache = ResponseCache(max_size=50, ttl_hours=2)
        self.smart_cache = SmartCache()
        
        # Batch processor
        self.batch_processor = SmartBatchProcessor(self, batch_size=5, batch_timeout=0.5)
        self.batch_processor.start()
        
        # Performance monitor
        self.monitor = get_monitor()
        self.response_tracker = ResponseTimeTracker(self.monitor)
        
        # Optimizasyon flag'leri
        self.use_websocket = False
        self.use_batch = True
        self.use_cache = True
        
        # Metrics
        self.optimization_metrics = {
            "cache_hits": 0,
            "cache_misses": 0,
            "batch_processed": 0,
            "websocket_used": 0,
            "direct_used": 0
        }
        
        logging.info("Optimized AI Engine initialized")

    @staticmethod
    def _extract_stream_content(chunk: Any) -> str:
        if isinstance(chunk, dict):
            message = chunk.get("message")
            if isinstance(message, dict):
                content = message.get("content")
                if isinstance(content, str):
                    return content
            return ""
        if isinstance(chunk, str):
            return chunk
        return ""

    def _cache_response_if_possible(self, messages: List[Dict], response: Any, is_continuation: bool) -> None:
        if not self.use_cache or not isinstance(response, str) or not response:
            return
        self.response_cache.put(messages, response, is_continuation)
        self.smart_cache.learn_pattern(messages, response)

    def _stream_cached_response(self, cached_response: str):
        yield {"message": {"content": cached_response}}
        yield {"done": True, "done_reason": "cache"}

    def _wrap_stream_response(self, stream_result, messages: List[Dict], is_continuation: bool, request_id: str):
        full_response = ""
        try:
            for chunk in stream_result:
                full_response += self._extract_stream_content(chunk)
                yield chunk
            self._cache_response_if_possible(messages, full_response, is_continuation)
            self.response_tracker.end_request(request_id, success=True)
        except Exception as e:
            self.response_tracker.end_request(request_id, success=False)
            logging.error(f"Optimized stream chat error: {e}")
            err_text = str(e)
            yield {
                "message": {"content": f"Error: {err_text}"},
                "error": err_text,
                "done": True,
                "done_reason": "error",
            }

    @track_performance("ai_chat")
    def chat(self, messages, options=None, stream=False, is_continuation=False):
        """Use the optimized engine on the main synchronous chat path used by the UI."""
        request_id = f"req_{int(time.time() * 1000)}"
        self.response_tracker.start_request(request_id)

        try:
            if self.use_cache:
                cached_response = self.response_cache.get(messages, is_continuation)
                if cached_response:
                    self.optimization_metrics["cache_hits"] += 1
                    logging.info(f"Cache hit for request: {request_id}")
                    self.response_tracker.end_request(request_id, success=True)
                    if stream:
                        return self._stream_cached_response(cached_response)
                    return cached_response

                self.optimization_metrics["cache_misses"] += 1

            self.optimization_metrics["direct_used"] += 1
            result = super().chat(
                messages,
                options=options,
                stream=stream,
                is_continuation=is_continuation,
            )

            if stream:
                return self._wrap_stream_response(result, messages, is_continuation, request_id)

            self._cache_response_if_possible(messages, result, is_continuation)
            self.response_tracker.end_request(request_id, success=True)
            return result
        except Exception:
            self.response_tracker.end_request(request_id, success=False)
            raise
    
    @track_performance("ai_chat")
    async def optimized_chat(self, messages: List[Dict], is_continuation: bool = False,
                           use_stream: bool = True) -> AsyncGenerator[Any, None]:
        """Optimize edilmiş chat method"""
        request_id = f"req_{int(time.time() * 1000)}"
        self.response_tracker.start_request(request_id)
        
        try:
            # 1. Cache kontrolü
            if self.use_cache:
                cached_response = self.response_cache.get(messages, is_continuation)
                if cached_response:
                    self.optimization_metrics["cache_hits"] += 1
                    logging.info(f"Cache hit for request: {request_id}")
                    yield cached_response
                    return
                
                self.optimization_metrics["cache_misses"] += 1
            
            # 2. WebSocket kullanımı
            if self.use_websocket and use_stream:
                try:
                    self.optimization_metrics["websocket_used"] += 1
                    
                    async for chunk in self.websocket_manager.stream_chat(messages, is_continuation):
                        yield chunk
                    
                    self.response_tracker.end_request(request_id, success=True)
                    return
                    
                except Exception as e:
                    logging.warning(f"WebSocket failed, falling back to direct: {e}")
                    self.use_websocket = False
            
            # 3. Direct call (fallback)
            self.optimization_metrics["direct_used"] += 1
            
            if use_stream:
                response = super().chat(messages, stream=True, is_continuation=is_continuation)
                full_response = ""
                
                for chunk in response:
                    chunk_text = self._extract_stream_content(chunk)
                    if chunk_text:
                        full_response += chunk_text
                        yield chunk_text
                
                # Cache'e kaydet
                self._cache_response_if_possible(messages, full_response, is_continuation)
            else:
                full_response = super().chat(messages, stream=False, is_continuation=is_continuation)
                yield str(full_response)
                
                # Cache'e kaydet
                self._cache_response_if_possible(messages, full_response, is_continuation)
            
            self.response_tracker.end_request(request_id, success=True)
            
        except Exception as e:
            self.response_tracker.end_request(request_id, success=False)
            logging.error(f"Optimized chat error: {e}")
            yield f"Error: {str(e)}"
    
    def chat_with_callback(self, messages: List[Dict], callback, is_continuation: bool = False):
        """Callback ile chat (batch processing için)"""
        request_id = self.batch_processor.add_smart_request(
            messages, callback, is_continuation=is_continuation
        )
        return request_id
    
    def get_optimization_stats(self) -> Dict[str, Any]:
        """Optimizasyon istatistiklerini döndür"""
        cache_stats = self.response_cache.get_stats()
        batch_stats = self.batch_processor.get_metrics()
        system_health = self.monitor.get_system_health()
        
        return {
            "cache": cache_stats,
            "batch": batch_stats,
            "system_health": system_health,
            "optimization_metrics": self.optimization_metrics,
            "websocket_enabled": self.use_websocket,
            "batch_enabled": self.use_batch,
            "cache_enabled": self.use_cache
        }
    
    def optimize_settings(self):
        """Dinamik optimizasyon ayarları"""
        stats = self.get_optimization_stats()
        
        # Cache hit rate'e göre ayar
        if stats["cache"]["hit_rate_percent"] > 70:
            # Cache iyi çalışıyor, TTL'ı artır
            self.response_cache.ttl = timedelta(hours=4)
        elif stats["cache"]["hit_rate_percent"] < 30:
            # Cache kötü çalışıyor, TTL'ı azalt
            self.response_cache.ttl = timedelta(hours=1)
        
        # Batch efficiency'e göre ayar
        if stats["batch"]["batch_efficiency"] > 0.8:
            self.batch_processor.optimize_batch_size()
        
        # System health'e göre ayar
        if stats["system_health"]["health_score"] < 70:
            # Sistem yavaş, WebSocket'i kapat
            if self.use_websocket:
                self.use_websocket = False
                logging.info("WebSocket disabled due to low system health")
        elif stats["system_health"]["health_score"] > 90:
            # Sistem iyi, WebSocket'i aç
            if not self.use_websocket:
                self.use_websocket = True
                logging.info("WebSocket enabled due to good system health")
        
        logging.info("Optimization settings updated")
    
    def enable_websocket(self, enabled: bool):
        """WebSocket'i etkinleştir/devre dışı bırak"""
        self.use_websocket = enabled
        logging.info(f"WebSocket {'enabled' if enabled else 'disabled'}")
    
    def enable_batch(self, enabled: bool):
        """Batch processing'i etkinleştir/devre dışı bırak"""
        self.use_batch = enabled
        logging.info(f"Batch processing {'enabled' if enabled else 'disabled'}")
    
    def enable_cache(self, enabled: bool):
        """Cache'i etkinleştir/devre dışı bırak"""
        self.use_cache = enabled
        logging.info(f"Cache {'enabled' if enabled else 'disabled'}")
    
    def clear_all_caches(self):
        """Tüm cache'leri temizle"""
        self.response_cache.clear()
        self.websocket_manager.response_cache.clear()
        self.batch_processor.clear_queue()
        logging.info("All caches cleared")
    
    def get_performance_report(self) -> Dict[str, Any]:
        """Detaylı performans raporu"""
        return {
            "ai_engine": self.get_optimization_stats(),
            "performance": self.monitor.get_performance_report(),
            "system": self.monitor.get_system_health()
        }
    
    def shutdown(self):
        """Optimized AI Engine'i shutdown et"""
        logging.info("Shutting down Optimized AI Engine...")
        
        # Batch processor'ı durdur
        self.batch_processor.stop()
        
        # WebSocket bağlantısını kapat
        asyncio.create_task(self.websocket_manager.disconnect())
        
        # Monitoring'i durdur
        self.monitor.stop_monitoring()
        
        logging.info("Optimized AI Engine shutdown complete")

# Factory function
def create_optimized_engine(*args, **kwargs) -> OptimizedAIEngine:
    """Optimized AI Engine oluştur"""
    engine = OptimizedAIEngine(*args, **kwargs)
    
    # Başlangıç optimizasyonları
    engine.optimize_settings()
    
    return engine
