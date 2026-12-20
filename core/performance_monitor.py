"""
Performance monitoring system for AI operations.
"""

import time
import threading
import psutil
import statistics
from typing import Dict, Any, Optional
from dataclasses import dataclass, field
from datetime import datetime, timedelta
import logging
from collections import deque

@dataclass
class PerformanceMetric:
    """Performance metric"""
    name: str
    value: float
    timestamp: datetime
    unit: str = "ms"
    metadata: Dict[str, Any] = field(default_factory=dict)

class PerformanceMonitor:
    """Performance monitoring system"""
    
    def __init__(self, max_history: Optional[int] = None):
        # Adaptive defaults
        try:
            from core.adaptive_config import adaptive_get_int
            _default_history = adaptive_get_int('max_performance_history')
        except Exception:
            _default_history = 1000
        
        self.max_history = max_history if max_history is not None else _default_history
        self.metrics: Dict[str, deque] = {}
        self.start_time = datetime.now()
        self.alerts: list[Dict[str, Any]] = []
        self._last_alert_times: Dict[str, datetime] = {}
        
        # Load thresholds from settings if available
        try:
            from core.settings_manager import get_settings
            settings = get_settings()
            self.thresholds: Dict[str, float] = {
                "response_time": settings.response_time_threshold,
                "memory_usage": settings.memory_threshold,
                "cpu_usage": settings.cpu_threshold,
                "error_rate": settings.error_rate_threshold
            }
            self.check_interval = settings.performance_check_interval
        except Exception:
            # Fallback defaults
            self.thresholds = {
                "response_time": 2000,  # 2s
                "memory_usage": 85,      # 85%
                "cpu_usage": 90,        # 90%
                "error_rate": 5          # 5%
            }
            self.check_interval = 5
        
        self.is_monitoring = False
        self.monitor_thread: Optional[threading.Thread] = None
        
    def start_monitoring(self):
        """Start monitoring"""
        if not self.is_monitoring:
            self.is_monitoring = True
            self.monitor_thread = threading.Thread(target=self._monitor_loop, daemon=True)
            self.monitor_thread.start()
            logging.info("Performance monitoring started")
    
    def stop_monitoring(self):
        """Stop monitoring"""
        self.is_monitoring = False
        if self.monitor_thread:
            self.monitor_thread.join(timeout=1.0)
        logging.info("Performance monitoring stopped")
    
    def record_metric(self, name: str, value: float, unit: str = "ms", **metadata):
        """Record metric"""
        metric = PerformanceMetric(
            name=name,
            value=value,
            timestamp=datetime.now(),
            unit=unit,
            metadata=metadata
        )
        
        if name not in self.metrics:
            self.metrics[name] = deque(maxlen=self.max_history)
        
        self.metrics[name].append(metric)
        
        # Alert kontrolü
        self._check_thresholds(metric)
    
    def _monitor_loop(self):
        """Monitoring loop"""
        while self.is_monitoring:
            try:
                # System metrics
                self._record_system_metrics()
                
                # Memory cleanup
                self._cleanup_old_metrics()
                
                time.sleep(self.check_interval)  # Configurable interval
                
            except Exception as e:
                logging.error(f"Monitoring loop error: {e}")
                time.sleep(1)
    
    def _record_system_metrics(self):
        """Record system metrics"""
        # CPU usage - interval=0 non-blocking
        cpu_percent = psutil.cpu_percent(interval=0)
        self.record_metric("cpu_usage", cpu_percent, "%")
        
        # Memory usage
        memory = psutil.virtual_memory()
        self.record_metric("memory_usage", memory.percent, "%")
        self.record_metric("memory_available", memory.available / (1024**3), "GB")
        
        # Process metrics
        process = psutil.Process()
        self.record_metric("process_memory", process.memory_info().rss / (1024**2), "MB")
        self.record_metric("process_cpu", process.cpu_percent(), "%")
    
    def _cleanup_old_metrics(self):
        """Eski metrikleri temizle"""
        cutoff_time = datetime.now() - timedelta(hours=1)
        
        for _name, metric_deque in self.metrics.items():
            # 1 saatten eski metrikleri sil
            while metric_deque and metric_deque[0].timestamp < cutoff_time:
                metric_deque.popleft()
    
    def _check_thresholds(self, metric: PerformanceMetric):
        """Threshold kontrolü ve alert (deduplicated: aynı metrik için 30s aralık)"""
        if metric.name in self.thresholds:
            threshold = self.thresholds[metric.name]
            
            if metric.value > threshold:
                now = datetime.now()
                last_alert = self._last_alert_times.get(metric.name)
                if last_alert and (now - last_alert) < timedelta(seconds=30):
                    return
                self._last_alert_times[metric.name] = now
                alert = {
                    "timestamp": now,
                    "metric": metric.name,
                    "value": metric.value,
                    "threshold": threshold,
                    "severity": "high" if metric.value > threshold * 1.5 else "medium"
                }
                self.alerts.append(alert)
                
                # Alert log'u
                logging.warning(f"Performance alert: {metric.name} = {metric.value} (threshold: {threshold})")
    
    def get_metric_stats(self, name: str, minutes: int = 10) -> Optional[Dict[str, float]]:
        """Metrik istatistiklerini döndür"""
        if name not in self.metrics:
            return None
        
        cutoff_time = datetime.now() - timedelta(minutes=minutes)
        recent_metrics = [
            m.value for m in self.metrics[name] 
            if m.timestamp >= cutoff_time
        ]
        
        if not recent_metrics:
            return None
        
        return {
            "count": len(recent_metrics),
            "min": min(recent_metrics),
            "max": max(recent_metrics),
            "avg": statistics.mean(recent_metrics),
            "median": statistics.median(recent_metrics),
            "std": statistics.stdev(recent_metrics) if len(recent_metrics) > 1 else 0
        }
    
    def get_system_health(self) -> Dict[str, Any]:
        """Sistem sağlığını döndür"""
        uptime = datetime.now() - self.start_time
        
        # Son 5 dakikalık metrikler
        cpu_stats = self.get_metric_stats("cpu_usage", 5)
        memory_stats = self.get_metric_stats("memory_usage", 5)
        
        health_score = 100
        
        # CPU kontrolü
        if cpu_stats and cpu_stats["avg"] > 80:
            health_score -= 20
        elif cpu_stats and cpu_stats["avg"] > 60:
            health_score -= 10
        
        # Memory kontrolü
        if memory_stats and memory_stats["avg"] > 85:
            health_score -= 20
        elif memory_stats and memory_stats["avg"] > 65:
            health_score -= 10
        
        # Alert kontrolü
        recent_alerts = [
            a for a in self.alerts 
            if a["timestamp"] > datetime.now() - timedelta(minutes=10)
        ]
        
        if len(recent_alerts) > 5:
            health_score -= 15
        elif len(recent_alerts) > 2:
            health_score -= 5
        
        return {
            "health_score": max(0, health_score),
            "uptime_seconds": int(uptime.total_seconds()),
            "total_metrics": sum(len(deque) for deque in self.metrics.values()),
            "recent_alerts": len(recent_alerts),
            "cpu_usage": cpu_stats["avg"] if cpu_stats else 0,
            "memory_usage": memory_stats["avg"] if memory_stats else 0
        }
    
    def get_performance_report(self) -> Dict[str, Any]:
        """Performans raporu"""
        report = {
            "uptime": str(datetime.now() - self.start_time),
            "total_metrics": sum(len(deque) for deque in self.metrics.values()),
            "active_alerts": len([a for a in self.alerts if a["timestamp"] > datetime.now() - timedelta(minutes=10)]),
            "metrics_summary": {}
        }
        
        # Her metrik için özet
        for metric_name in self.metrics:
            stats = self.get_metric_stats(metric_name, 30)  # Son 30 dakika
            if stats:
                report["metrics_summary"][metric_name] = {
                    "avg": round(stats["avg"], 2),
                    "min": round(stats["min"], 2),
                    "max": round(stats["max"], 2),
                    "count": stats["count"]
                }
        
        return report
    
    def clear_metrics(self):
        """Tüm metrikleri temizle"""
        self.metrics.clear()
        self.alerts.clear()
        logging.info("All metrics cleared")
    
    def set_threshold(self, metric_name: str, threshold: float):
        """Threshold ayarla"""
        self.thresholds[metric_name] = threshold
        logging.info(f"Threshold set: {metric_name} = {threshold}")

class ResponseTimeTracker:
    """Response time tracker"""
    
    def __init__(self, monitor: PerformanceMonitor):
        self.monitor = monitor
        self.active_requests: Dict[str, float] = {}
    
    def start_request(self, request_id: str):
        """Request'i başlat"""
        self.active_requests[request_id] = time.time()
    
    def end_request(self, request_id: str, success: bool = True):
        """Request'i bitir"""
        if request_id in self.active_requests:
            duration = (time.time() - self.active_requests[request_id]) * 1000  # ms
            
            self.monitor.record_metric(
                "response_time", 
                duration, 
                "ms",
                request_id=request_id,
                success=success
            )
            
            del self.active_requests[request_id]
            
            return duration
        return None
    
    def cleanup_stale_requests(self):
        """Eski request'leri temizle"""
        current_time = time.time()
        stale_requests = [
            req_id for req_id, start_time in self.active_requests.items()
            if current_time - start_time > 300  # 5 dakika
        ]
        
        for req_id in stale_requests:
            del self.active_requests[req_id]
            logging.warning(f"Cleaned up stale request: {req_id}")

# Global monitor instance
_global_monitor: Optional[PerformanceMonitor] = None

def get_monitor() -> PerformanceMonitor:
    """Global monitor instance'ı döndür"""
    global _global_monitor
    if _global_monitor is None:
        _global_monitor = PerformanceMonitor()
        _global_monitor.start_monitoring()
    return _global_monitor

# ResponseTimeTracker'ı PerformanceMonitor'a ekle
setattr(PerformanceMonitor, "ResponseTimeTracker", ResponseTimeTracker)

def track_performance(metric_name: str):
    """Performance tracking decorator"""
    def decorator(func):
        def wrapper(*args, **kwargs):
            start_time = time.time()
            success = False
            try:
                result = func(*args, **kwargs)
                success = True
                return result
            except Exception as e:
                success = False
                raise e
            finally:
                duration = (time.time() - start_time) * 1000
                get_monitor().record_metric(
                    metric_name, 
                    duration, 
                    "ms",
                    function=func.__name__,
                    success=success
                )
        return wrapper
    return decorator
