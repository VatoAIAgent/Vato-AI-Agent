"""
Adaptive Configuration Engine
Tüm sayısal parametreleri runtime'da makine kapasitesine göre hesaplar.
Sabit değer yok — her şey ölçülür, hesaplanır, optimize edilir.
"""

import os
import time
import threading
import logging
import statistics
from typing import Dict, Any, Optional, Tuple
from collections.abc import Callable
from dataclasses import dataclass
from collections import deque
from enum import Enum

psutil: Any | None = None
try:
    import psutil as _psutil
    psutil = _psutil
    _HAS_PSUTIL = True
except ImportError:
    _HAS_PSUTIL = False


# ─────────────────────────────────────────────
# 1. PERFORMANCE MODES
# ─────────────────────────────────────────────

class PerformanceMode(Enum):
    SAFE = "safe"
    BALANCED = "balanced"
    AGGRESSIVE = "aggressive"


# Mode multipliers: (CPU mult, MEM mult, IO mult, timeout mult, cache mult)
_MODE_PROFILES = {
    PerformanceMode.SAFE:       (0.25, 0.30, 0.40, 2.0, 0.50),
    PerformanceMode.BALANCED:   (0.50, 0.50, 0.60, 1.0, 1.00),
    PerformanceMode.AGGRESSIVE: (0.80, 0.75, 0.85, 0.5, 1.50),
}


# ─────────────────────────────────────────────
# 2. SYSTEM PROBE — Makine kapasitesini ölç
# ─────────────────────────────────────────────

@dataclass(frozen=True)
class SystemCapacity:
    """Makine kapasitesi — bir kez ölçülür, immutable."""
    total_ram_mb: int
    cpu_count: int
    cpu_freq_mhz: int
    disk_free_mb: int
    is_ssd: bool
    os_name: str

    @staticmethod
    def probe() -> "SystemCapacity":
        if _HAS_PSUTIL and psutil is not None:
            vm = psutil.virtual_memory()
            total_ram = vm.total // (1024 * 1024)
            cpu_count = psutil.cpu_count(logical=True) or 2
            try:
                freq = int(psutil.cpu_freq().current) if psutil.cpu_freq() else 2000
            except Exception:
                freq = 2000
            try:
                disk = psutil.disk_usage(os.getcwd())
                disk_free = disk.free // (1024 * 1024)
            except Exception:
                disk_free = 10000
        else:
            total_ram = 8192
            cpu_count = os.cpu_count() or 2
            freq = 2000
            disk_free = 10000

        # SSD detection heuristic (Windows)
        is_ssd = True  # default assume SSD on modern machines
        os_name = os.name  # 'nt' for Windows, 'posix' for Linux/Mac

        return SystemCapacity(
            total_ram_mb=total_ram,
            cpu_count=cpu_count,
            cpu_freq_mhz=freq,
            disk_free_mb=disk_free,
            is_ssd=is_ssd,
            os_name=os_name,
        )


# ─────────────────────────────────────────────
# 3. RUNTIME METRICS — Anlık yük ölçümü
# ─────────────────────────────────────────────

@dataclass
class RuntimeMetrics:
    """Anlık runtime metrikleri — auto-tuner tarafından güncellenir."""
    cpu_percent: float = 0.0
    memory_percent: float = 0.0
    memory_available_mb: int = 4096
    avg_response_ms: float = 500.0
    error_rate_percent: float = 0.0
    active_threads: int = 1
    open_files: int = 0
    pending_requests: int = 0
    disk_io_busy: float = 0.0


# ─────────────────────────────────────────────
# 4. PARAMETER DEFINITIONS — Adaptif formüller
# ─────────────────────────────────────────────

@dataclass
class ParamBounds:
    """Her parametre için güvenli sınırlar."""
    minimum: float
    maximum: float
    unit: str = ""
    description: str = ""


# Her parametre için: (hesaplama fonksiyonu, sınırlar)
# Fonksiyon signature: (cap: SystemCapacity, rt: RuntimeMetrics, mode: PerformanceMode) -> float

def _calc_max_file_size_mb(cap: SystemCapacity, rt: RuntimeMetrics, mode: PerformanceMode) -> float:
    """RAM'in %5-15'i kadar dosya açılabilir (mode'a göre)."""
    cpu_m, mem_m, io_m, _, _ = _MODE_PROFILES[mode]
    base = cap.total_ram_mb * mem_m * 0.10  # RAM'in %5 (safe) — %7.5 (aggressive)
    # Mevcut bellek kullanımına göre düşür
    pressure = max(0.2, 1.0 - (rt.memory_percent / 100.0))
    return base * pressure

def _calc_chunk_size(cap: SystemCapacity, rt: RuntimeMetrics, mode: PerformanceMode) -> float:
    """mmap eşiği: RAM'e ve I/O türüne göre."""
    _, mem_m, _, _, _ = _MODE_PROFILES[mode]
    base = 1024 * 1024  # 1MB base
    if cap.total_ram_mb >= 16384:
        base = 4 * 1024 * 1024  # 4MB
    elif cap.total_ram_mb >= 8192:
        base = 2 * 1024 * 1024  # 2MB
    scale = 0.7 if not cap.is_ssd else 1.0
    return base * mem_m * scale

def _calc_context_max_tokens(cap: SystemCapacity, rt: RuntimeMetrics, mode: PerformanceMode) -> float:
    """Context window: RAM ve mode'a bağlı. Daha fazla RAM → daha geniş context."""
    _, mem_m, _, _, _ = _MODE_PROFILES[mode]
    # 8GB RAM → 12K token, 16GB → 25K, 32GB → 50K (tavan 128K)
    ram_gb = cap.total_ram_mb / 1024
    base_tokens = min(ram_gb * 1600, 128000)
    # Bellek baskısı altındaysa düşür; eşik %70, floor %50
    pressure = max(0.5, 1.0 - max(0, rt.memory_percent - 70) / 60.0)
    return base_tokens * mem_m * pressure

def _calc_reserve_tokens(cap: SystemCapacity, rt: RuntimeMetrics, mode: PerformanceMode) -> float:
    """Yanıt için ayrılan token = context'in %12-20'si."""
    ctx = _calc_context_max_tokens(cap, rt, mode)
    ratios = {PerformanceMode.SAFE: 0.20, PerformanceMode.BALANCED: 0.15, PerformanceMode.AGGRESSIVE: 0.12}
    return ctx * ratios[mode]

def _calc_ai_max_tokens(cap: SystemCapacity, rt: RuntimeMetrics, mode: PerformanceMode) -> float:
    """AI yanıt token limiti: context'in yarısı kadar."""
    ctx = _calc_context_max_tokens(cap, rt, mode)
    return min(ctx * 0.50, 16384)

def _calc_network_timeout(cap: SystemCapacity, rt: RuntimeMetrics, mode: PerformanceMode) -> float:
    """Timeout: avg response time'ın 3-6 katı, mevcut latency'ye adapte."""
    _, _, _, timeout_m, _ = _MODE_PROFILES[mode]
    base = max(10, rt.avg_response_ms / 1000 * 6)  # avg latency * 6
    return base * timeout_m

def _calc_tool_timeout(cap: SystemCapacity, rt: RuntimeMetrics, mode: PerformanceMode) -> float:
    """Tool execution timeout: CPU frekansına ve mode'a göre."""
    _, _, _, timeout_m, _ = _MODE_PROFILES[mode]
    # Yavaş CPU → daha uzun timeout
    freq_factor = max(0.5, min(2.0, cap.cpu_freq_mhz / 2000))
    base = 30 / freq_factor
    return base * timeout_m

def _calc_batch_workers(cap: SystemCapacity, rt: RuntimeMetrics, mode: PerformanceMode) -> float:
    """Worker sayısı: CPU core sayısının mode'a göre oranı."""
    cpu_m, _, _, _, _ = _MODE_PROFILES[mode]
    base = cap.cpu_count * cpu_m
    # Yük altındaysa azalt
    if rt.cpu_percent > 80:
        base *= 0.5
    return max(1, base)

def _calc_tool_concurrent(cap: SystemCapacity, rt: RuntimeMetrics, mode: PerformanceMode) -> float:
    """Paralel tool sayısı: core sayısının %25-80'i."""
    cpu_m, _, _, _, _ = _MODE_PROFILES[mode]
    base = cap.cpu_count * cpu_m
    if rt.cpu_percent > 70:
        base *= 0.6
    return max(1, base)

def _calc_max_concurrent_ops(cap: SystemCapacity, rt: RuntimeMetrics, mode: PerformanceMode) -> float:
    """Batch concurrent operations: worker sayısının 2-3 katı."""
    workers = _calc_batch_workers(cap, rt, mode)
    mult = {PerformanceMode.SAFE: 1.5, PerformanceMode.BALANCED: 2.5, PerformanceMode.AGGRESSIVE: 3.0}
    return workers * mult[mode]

def _calc_rate_limit_calls(cap: SystemCapacity, rt: RuntimeMetrics, mode: PerformanceMode) -> float:
    """AI çağrı limiti/dk: CPU ve error rate'e göre."""
    base = {PerformanceMode.SAFE: 30, PerformanceMode.BALANCED: 80, PerformanceMode.AGGRESSIVE: 200}[mode]
    # Error rate yüksekse düşür
    if rt.error_rate_percent > 5:
        base *= 0.5
    elif rt.error_rate_percent > 2:
        base *= 0.75
    return base

def _calc_rate_limit_window(cap: SystemCapacity, rt: RuntimeMetrics, mode: PerformanceMode) -> float:
    """Rate limit penceresi (saniye)."""
    return {PerformanceMode.SAFE: 120, PerformanceMode.BALANCED: 60, PerformanceMode.AGGRESSIVE: 30}[mode]

def _calc_cache_size_mb(cap: SystemCapacity, rt: RuntimeMetrics, mode: PerformanceMode) -> float:
    """Cache boyutu: RAM'in %2-5'i."""
    _, _, _, _, cache_m = _MODE_PROFILES[mode]
    base = cap.total_ram_mb * 0.03  # %3
    return base * cache_m

def _calc_response_cache_entries(cap: SystemCapacity, rt: RuntimeMetrics, mode: PerformanceMode) -> float:
    """Response cache entry sayısı: RAM'e göre."""
    _, _, _, _, cache_m = _MODE_PROFILES[mode]
    ram_gb = cap.total_ram_mb / 1024
    base = ram_gb * 10  # GB başına 10 entry
    return base * cache_m

def _calc_cache_ttl_hours(cap: SystemCapacity, rt: RuntimeMetrics, mode: PerformanceMode) -> float:
    """Cache TTL: error rate düşükse uzun, yüksekse kısa."""
    base = {PerformanceMode.SAFE: 1, PerformanceMode.BALANCED: 3, PerformanceMode.AGGRESSIVE: 6}[mode]
    if rt.error_rate_percent > 3:
        base *= 0.5
    return base

def _calc_scanner_cache_max(cap: SystemCapacity, rt: RuntimeMetrics, mode: PerformanceMode) -> float:
    """FastFileScanner LRU cache sayısı: RAM'e göre."""
    _, _, _, _, cache_m = _MODE_PROFILES[mode]
    ram_gb = cap.total_ram_mb / 1024
    return max(5, ram_gb * 3 * cache_m)

def _calc_max_response_chars(cap: SystemCapacity, rt: RuntimeMetrics, mode: PerformanceMode) -> float:
    """AI response karakter limiti: token limitinin ~4 katı."""
    tokens = _calc_ai_max_tokens(cap, rt, mode)
    return tokens * 4

def _calc_max_history_size(cap: SystemCapacity, rt: RuntimeMetrics, mode: PerformanceMode) -> float:
    """Loop detection history: RAM'e göre 5-20."""
    ram_gb = cap.total_ram_mb / 1024
    return min(20, max(5, ram_gb * 1.5))

def _calc_ollama_num_ctx(cap: SystemCapacity, rt: RuntimeMetrics, mode: PerformanceMode) -> float:
    """Ollama context window: RAM ve VRAM'e göre."""
    ram_gb = cap.total_ram_mb / 1024
    base = {PerformanceMode.SAFE: 4096, PerformanceMode.BALANCED: 8192, PerformanceMode.AGGRESSIVE: 16384}[mode]
    # RAM yeterince varsa artır
    if ram_gb >= 32:
        base = min(base * 2, 65536)
    elif ram_gb >= 16:
        base = min(int(base * 1.5), 32768)
    return base

def _calc_ollama_num_predict(cap: SystemCapacity, rt: RuntimeMetrics, mode: PerformanceMode) -> float:
    """Ollama max output tokenları: num_ctx'in yarısı."""
    ctx = _calc_ollama_num_ctx(cap, rt, mode)
    return min(ctx // 2, 16384)

def _calc_ollama_num_thread(cap: SystemCapacity, rt: RuntimeMetrics, mode: PerformanceMode) -> float:
    """Ollama CPU thread sayısı: core sayısının mode oranı."""
    cpu_m, _, _, _, _ = _MODE_PROFILES[mode]
    return max(2, int(cap.cpu_count * cpu_m))

def _calc_terminal_queue_size(cap: SystemCapacity, rt: RuntimeMetrics, mode: PerformanceMode) -> float:
    """Terminal output queue boyutu: RAM'e göre."""
    ram_gb = cap.total_ram_mb / 1024
    return max(500, min(5000, ram_gb * 200))

def _calc_terminal_capture_lines(cap: SystemCapacity, rt: RuntimeMetrics, mode: PerformanceMode) -> float:
    """Terminal max capture lines: RAM ve mode'a göre."""
    ram_gb = cap.total_ram_mb / 1024
    base = {PerformanceMode.SAFE: 300, PerformanceMode.BALANCED: 600, PerformanceMode.AGGRESSIVE: 1500}[mode]
    return min(base, ram_gb * 100)

def _calc_performance_history(cap: SystemCapacity, rt: RuntimeMetrics, mode: PerformanceMode) -> float:
    """Performance metrics history: RAM'e göre."""
    ram_gb = cap.total_ram_mb / 1024
    return max(200, min(5000, ram_gb * 150))

def _calc_websocket_buffer(cap: SystemCapacity, rt: RuntimeMetrics, mode: PerformanceMode) -> float:
    """WebSocket buffer: RAM ve network baskısına göre."""
    ram_gb = cap.total_ram_mb / 1024
    base = {PerformanceMode.SAFE: 4096, PerformanceMode.BALANCED: 8192, PerformanceMode.AGGRESSIVE: 16384}[mode]
    if ram_gb >= 16:
        base = min(base * 2, 65536)
    return base

def _calc_cpu_threshold(cap: SystemCapacity, rt: RuntimeMetrics, mode: PerformanceMode) -> float:
    """CPU uyarı eşiği: mode'a göre."""
    return {PerformanceMode.SAFE: 70, PerformanceMode.BALANCED: 85, PerformanceMode.AGGRESSIVE: 95}[mode]

def _calc_memory_threshold(cap: SystemCapacity, rt: RuntimeMetrics, mode: PerformanceMode) -> float:
    """Memory uyarı eşiği: mode'a göre."""
    return {PerformanceMode.SAFE: 65, PerformanceMode.BALANCED: 80, PerformanceMode.AGGRESSIVE: 92}[mode]

def _calc_response_time_threshold(cap: SystemCapacity, rt: RuntimeMetrics, mode: PerformanceMode) -> float:
    """Response time eşiği: avg response * multiplier."""
    base_ms = max(500, rt.avg_response_ms * 3)
    mult = {PerformanceMode.SAFE: 2.0, PerformanceMode.BALANCED: 1.0, PerformanceMode.AGGRESSIVE: 0.5}[mode]
    return base_ms * mult

def _calc_block_duration(cap: SystemCapacity, rt: RuntimeMetrics, mode: PerformanceMode) -> float:
    """Rate limit block süresi (saniye)."""
    return {PerformanceMode.SAFE: 600, PerformanceMode.BALANCED: 300, PerformanceMode.AGGRESSIVE: 60}[mode]

def _calc_max_retries(cap: SystemCapacity, rt: RuntimeMetrics, mode: PerformanceMode) -> float:
    """AI retry sayısı: error rate'e göre."""
    base = {PerformanceMode.SAFE: 5, PerformanceMode.BALANCED: 3, PerformanceMode.AGGRESSIVE: 2}[mode]
    if rt.error_rate_percent > 10:
        base += 2
    return base

def _calc_retry_backoff(cap: SystemCapacity, rt: RuntimeMetrics, mode: PerformanceMode) -> float:
    """Backoff factor: mode ve latency'ye göre."""
    return {PerformanceMode.SAFE: 2.0, PerformanceMode.BALANCED: 1.5, PerformanceMode.AGGRESSIVE: 1.1}[mode]

def _calc_debounce_delay(cap: SystemCapacity, rt: RuntimeMetrics, mode: PerformanceMode) -> float:
    """File watcher debounce: disk türüne ve CPU yüküne göre."""
    base = 0.3 if cap.is_ssd else 0.8
    if rt.cpu_percent > 70:
        base *= 1.5
    mult = {PerformanceMode.SAFE: 2.0, PerformanceMode.BALANCED: 1.0, PerformanceMode.AGGRESSIVE: 0.5}[mode]
    return base * mult

def _calc_progress_interval(cap: SystemCapacity, rt: RuntimeMetrics, mode: PerformanceMode) -> float:
    """Progress update aralığı (saniye)."""
    return {PerformanceMode.SAFE: 1.0, PerformanceMode.BALANCED: 0.5, PerformanceMode.AGGRESSIVE: 0.2}[mode]

def _calc_completion_cache_size(cap: SystemCapacity, rt: RuntimeMetrics, mode: PerformanceMode) -> float:
    """Completion cache entry sayısı: RAM'e göre."""
    _, _, _, _, cache_m = _MODE_PROFILES[mode]
    ram_gb = cap.total_ram_mb / 1024
    return max(200, min(5000, ram_gb * 100 * cache_m))

def _calc_max_network_connections(cap: SystemCapacity, rt: RuntimeMetrics, mode: PerformanceMode) -> float:
    """Simultaneous network connections."""
    cpu_m, _, _, _, _ = _MODE_PROFILES[mode]
    return max(3, int(cap.cpu_count * cpu_m * 1.5))

def _calc_disk_space_buffer_mb(cap: SystemCapacity, rt: RuntimeMetrics, mode: PerformanceMode) -> float:
    """Minimum boş disk alanı (MB): disk boyutunun %1'i alt sınır 10MB."""
    return max(10, cap.disk_free_mb * 0.01)

def _calc_perf_check_interval(cap: SystemCapacity, rt: RuntimeMetrics, mode: PerformanceMode) -> float:
    """Performance check interval (saniye)."""
    return {PerformanceMode.SAFE: 10, PerformanceMode.BALANCED: 5, PerformanceMode.AGGRESSIVE: 2}[mode]


# ─────────────────────────────────────────────
# 5. PARAMETER REGISTRY
# ─────────────────────────────────────────────

PARAMETER_REGISTRY: Dict[str, Tuple[Callable, ParamBounds]] = {
    # --- File I/O ---
    "max_file_size_mb":         (_calc_max_file_size_mb,        ParamBounds(1, 500, "MB", "Max file size for reading")),
    "chunk_size":               (_calc_chunk_size,              ParamBounds(256*1024, 64*1024*1024, "bytes", "mmap threshold")),
    "disk_space_buffer_mb":     (_calc_disk_space_buffer_mb,    ParamBounds(5, 1000, "MB", "Min free disk space")),
    "scanner_cache_max":        (_calc_scanner_cache_max,       ParamBounds(3, 100, "count", "FastFileScanner LRU cache")),

    # --- AI / LLM ---
    "ai_context_max_tokens":    (_calc_context_max_tokens,      ParamBounds(1024, 128000, "tokens", "Context window size")),
    "ai_context_reserve_tokens":(_calc_reserve_tokens,          ParamBounds(128, 16000, "tokens", "Reserved for response")),
    "ai_max_tokens":            (_calc_ai_max_tokens,           ParamBounds(256, 16384, "tokens", "Max AI response tokens")),
    "max_response_chars":       (_calc_max_response_chars,      ParamBounds(2000, 200000, "chars", "Max AI response chars")),
    "max_history_size":         (_calc_max_history_size,         ParamBounds(3, 30, "count", "Loop detection history")),
    "ollama_num_ctx":           (_calc_ollama_num_ctx,           ParamBounds(2048, 131072, "tokens", "Ollama context window")),
    "ollama_num_predict":       (_calc_ollama_num_predict,       ParamBounds(256, 16384, "tokens", "Ollama max output")),
    "ollama_num_thread":        (_calc_ollama_num_thread,        ParamBounds(1, 64, "threads", "Ollama CPU threads")),

    # --- Concurrency ---
    "batch_max_workers":        (_calc_batch_workers,            ParamBounds(1, 32, "threads", "Batch worker count")),
    "batch_max_concurrent_ops": (_calc_max_concurrent_ops,       ParamBounds(2, 64, "count", "Batch concurrent operations")),
    "tool_max_concurrent":      (_calc_tool_concurrent,          ParamBounds(1, 16, "count", "Parallel tool executions")),
    "max_network_connections":  (_calc_max_network_connections,  ParamBounds(2, 50, "count", "Max network connections")),

    # --- Timeouts ---
    "network_timeout":          (_calc_network_timeout,          ParamBounds(5, 300, "seconds", "Network request timeout")),
    "tool_execution_timeout":   (_calc_tool_timeout,             ParamBounds(5, 120, "seconds", "Tool execution timeout")),
    "block_duration":           (_calc_block_duration,           ParamBounds(30, 1800, "seconds", "Rate limit block duration")),
    "retry_backoff_factor":     (_calc_retry_backoff,            ParamBounds(1.0, 5.0, "factor", "Exponential backoff")),

    # --- Rate Limiting ---
    "ai_rate_limit_calls":      (_calc_rate_limit_calls,         ParamBounds(10, 500, "calls", "AI calls per window")),
    "ai_rate_limit_window":     (_calc_rate_limit_window,        ParamBounds(15, 300, "seconds", "Rate limit window")),
    "ai_max_retries":           (_calc_max_retries,              ParamBounds(1, 10, "count", "Max AI retries")),

    # --- Caching ---
    "max_cache_size":           (_calc_cache_size_mb,            ParamBounds(10, 2048, "MB", "Max cache size")),
    "response_cache_entries":   (_calc_response_cache_entries,   ParamBounds(10, 500, "count", "Response cache entries")),
    "cache_ttl_hours":          (_calc_cache_ttl_hours,          ParamBounds(0.5, 24, "hours", "Cache TTL")),
    "completion_cache_size":    (_calc_completion_cache_size,    ParamBounds(50, 10000, "count", "Completion cache")),

    # --- Monitoring ---
    "cpu_threshold":            (_calc_cpu_threshold,            ParamBounds(50, 99, "%", "CPU alert threshold")),
    "memory_threshold":         (_calc_memory_threshold,         ParamBounds(50, 99, "%", "Memory alert threshold")),
    "response_time_threshold":  (_calc_response_time_threshold,  ParamBounds(200, 30000, "ms", "Response time alert")),
    "performance_check_interval":(_calc_perf_check_interval,    ParamBounds(1, 60, "seconds", "Monitoring interval")),
    "max_performance_history":  (_calc_performance_history,      ParamBounds(100, 10000, "count", "Metrics history")),

    # --- Terminal ---
    "terminal_queue_size":      (_calc_terminal_queue_size,      ParamBounds(100, 10000, "lines", "Output queue capacity")),
    "terminal_capture_lines":   (_calc_terminal_capture_lines,   ParamBounds(100, 5000, "lines", "Max capture lines")),

    # --- UI / Misc ---
    "websocket_buffer_size":    (_calc_websocket_buffer,         ParamBounds(1024, 65536, "bytes", "WebSocket buffer")),
    "debounce_delay":           (_calc_debounce_delay,           ParamBounds(0.1, 3.0, "seconds", "File watcher debounce")),
    "progress_update_interval": (_calc_progress_interval,        ParamBounds(0.1, 5.0, "seconds", "Progress report interval")),
}


# ─────────────────────────────────────────────
# 6. AUTO-TUNER — Runtime feedback loop
# ─────────────────────────────────────────────

class AutoTuner:
    """
    Runtime'da metrikleri izler ve parametreleri otomatik ayarlar.
    Feedback loop: measure → evaluate → adjust → measure ...
    """

    def __init__(self, sample_window: int = 30):
        self._latency_history: deque = deque(maxlen=sample_window)
        self._error_history: deque = deque(maxlen=sample_window)
        self._cpu_history: deque = deque(maxlen=sample_window)
        self._mem_history: deque = deque(maxlen=sample_window)
        self._throughput_history: deque = deque(maxlen=sample_window)
        self._lock = threading.Lock()
        self._adjustments: Dict[str, float] = {}  # param → multiplier (0.5 – 2.0)

    def record_latency(self, ms: float):
        with self._lock:
            self._latency_history.append(ms)

    def record_error(self, is_error: bool):
        with self._lock:
            self._error_history.append(1.0 if is_error else 0.0)

    def record_cpu(self, percent: float):
        with self._lock:
            self._cpu_history.append(percent)

    def record_memory(self, percent: float):
        with self._lock:
            self._mem_history.append(percent)

    def record_throughput(self, ops_per_sec: float):
        with self._lock:
            self._throughput_history.append(ops_per_sec)

    def get_runtime_metrics(self) -> RuntimeMetrics:
        """Collect current metrics from history and psutil."""
        with self._lock:
            avg_latency = statistics.mean(self._latency_history) if self._latency_history else 500.0
            error_rate = (sum(self._error_history) / len(self._error_history) * 100) if self._error_history else 0.0

        cpu_pct = 0.0
        mem_pct = 0.0
        mem_avail = 4096
        open_fds = 0
        if _HAS_PSUTIL and psutil is not None:
            try:
                cpu_pct = psutil.cpu_percent(interval=0)
                # interval=0 non-blocking, ilk çağrıda 0.0 dönebilir — önbelleklenmiş değeri kullan
                if cpu_pct == 0.0 and hasattr(self, '_last_cpu_pct'):
                    cpu_pct = self._last_cpu_pct
                self._last_cpu_pct = cpu_pct
                vm = psutil.virtual_memory()
                mem_pct = vm.percent
                mem_avail = vm.available // (1024 * 1024)
                proc = psutil.Process()
                open_fds = proc.num_handles() if hasattr(proc, 'num_handles') else len(proc.open_files())
            except Exception:
                pass

        return RuntimeMetrics(
            cpu_percent=cpu_pct,
            memory_percent=mem_pct,
            memory_available_mb=mem_avail,
            avg_response_ms=avg_latency,
            error_rate_percent=error_rate,
            active_threads=threading.active_count(),
            open_files=open_fds,
        )

    def evaluate_adjustments(self, rt: RuntimeMetrics) -> Dict[str, float]:
        """
        Metriklere bakarak parametre ayarlama çarpanları üret.
        Returns: {param_name: multiplier} — 1.0 = değişiklik yok
        """
        adj: Dict[str, float] = {}

        # CPU baskısı → worker ve concurrent azalt
        if rt.cpu_percent > 85:
            adj["batch_max_workers"] = 0.6
            adj["tool_max_concurrent"] = 0.6
            adj["ollama_num_thread"] = 0.7
        elif rt.cpu_percent > 70:
            adj["batch_max_workers"] = 0.8
            adj["tool_max_concurrent"] = 0.8

        # Memory baskısı → cache ve context azalt
        if rt.memory_percent > 90:
            adj["ai_context_max_tokens"] = 0.5
            adj["max_cache_size"] = 0.4
            adj["scanner_cache_max"] = 0.5
            adj["response_cache_entries"] = 0.5
            adj["max_file_size_mb"] = 0.5
        elif rt.memory_percent > 75:
            adj["ai_context_max_tokens"] = 0.75
            adj["max_cache_size"] = 0.7

        # High latency → timeout artır, concurrent azalt
        if rt.avg_response_ms > 5000:
            adj["network_timeout"] = 1.5
            adj["tool_execution_timeout"] = 1.5
            adj["ai_rate_limit_calls"] = 0.6
        elif rt.avg_response_ms > 2000:
            adj["network_timeout"] = 1.2

        # High error rate → retry artır, rate limit düşür
        if rt.error_rate_percent > 10:
            adj["ai_max_retries"] = 1.5
            adj["ai_rate_limit_calls"] = 0.5
            adj["block_duration"] = 1.5
        elif rt.error_rate_percent > 5:
            adj["ai_max_retries"] = 1.2
            adj["ai_rate_limit_calls"] = 0.75

        # Low load opportunity → kapasite artır
        if rt.cpu_percent < 30 and rt.memory_percent < 50:
            adj["batch_max_workers"] = 1.3
            adj["tool_max_concurrent"] = 1.3
            adj["ai_context_max_tokens"] = 1.2
            adj["max_cache_size"] = 1.3

        self._adjustments = adj
        return adj

    def get_adjustment(self, param_name: str) -> float:
        """Belirli parametre için ayarlama çarpanını al."""
        return self._adjustments.get(param_name, 1.0)


# ─────────────────────────────────────────────
# 7. ADAPTIVE CONFIG — Ana erişim noktası
# ─────────────────────────────────────────────

class AdaptiveConfig:
    """
    Tekil erişim noktası. Parametreyi iste → hesapla → clamp → döndür.
    
    Kullanım:
        cfg = get_adaptive_config()
        timeout = cfg.get("network_timeout")
        workers = cfg.get_int("batch_max_workers")
    """

    _instance: Optional["AdaptiveConfig"] = None
    _lock = threading.Lock()

    def __init__(self):
        self.capacity = SystemCapacity.probe()
        self.mode = PerformanceMode.BALANCED
        self.tuner = AutoTuner()
        self._override: Dict[str, float] = {}  # kullanıcı override'ları
        self._snapshot: Dict[str, float] = {}
        self._snapshot_time: float = 0
        self._snapshot_ttl: float = 5.0  # saniye — her 5s yeniden hesapla (önceki: 2s)
        logging.info(
            f"[AdaptiveConfig] System: {self.capacity.total_ram_mb}MB RAM, "
            f"{self.capacity.cpu_count} cores @ {self.capacity.cpu_freq_mhz}MHz, "
            f"{self.capacity.disk_free_mb}MB free disk"
        )

    @classmethod
    def instance(cls) -> "AdaptiveConfig":
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = cls()
        return cls._instance

    def set_mode(self, mode: PerformanceMode):
        """Performance mode değiştir — snapshot invalidate olur."""
        if self.mode == mode:
            return
        self.mode = mode
        self._snapshot_time = 0
        logging.info(f"[AdaptiveConfig] Mode changed to {mode.value}")

    def set_override(self, param: str, value: float):
        """Kullanıcı tarafından bir parametreyi sabit tutmak isterse."""
        self._override[param] = value
        self._snapshot_time = 0

    def clear_override(self, param: str):
        if param in self._override:
            del self._override[param]
            self._snapshot_time = 0

    def get(self, param: str) -> float:
        """Parametreyi hesapla ve döndür (cached snapshot kullanır)."""
        now = time.monotonic()
        if now - self._snapshot_time > self._snapshot_ttl:
            self._refresh_snapshot()
        return self._snapshot.get(param, 0)

    def get_int(self, param: str) -> int:
        return int(round(self.get(param)))

    def get_all(self) -> Dict[str, float]:
        """Tüm parametrelerin mevcut hesaplanmış değerlerini döndür."""
        now = time.monotonic()
        if now - self._snapshot_time > self._snapshot_ttl:
            self._refresh_snapshot()
        return dict(self._snapshot)

    def get_bounds(self, param: str) -> Optional[ParamBounds]:
        if param in PARAMETER_REGISTRY:
            return PARAMETER_REGISTRY[param][1]
        return None

    def _refresh_snapshot(self):
        """Tüm parametreleri yeniden hesapla (thread-safe)."""
        if not self._lock.acquire(blocking=False):
            return  # Başka bir thread zaten hesaplıyor
        try:
            rt = self.tuner.get_runtime_metrics()
            self.tuner.evaluate_adjustments(rt)

            snap: Dict[str, float] = {}
            for name, (calc_fn, bounds) in PARAMETER_REGISTRY.items():
                # Kullanıcı override varsa onu kullan
                if name in self._override:
                    snap[name] = max(bounds.minimum, min(bounds.maximum, self._override[name]))
                    continue

                # Formülden hesapla
                raw = calc_fn(self.capacity, rt, self.mode)
                # Auto-tuner ayarlaması uygula
                adjustment = self.tuner.get_adjustment(name)
                adjusted = raw * adjustment
                # Sınırlarla clamp et
                clamped = max(bounds.minimum, min(bounds.maximum, adjusted))
                snap[name] = clamped

            self._snapshot = snap
            self._snapshot_time = time.monotonic()
        finally:
            self._lock.release()

    def explain(self, param: str) -> str:
        """Parametrenin nasıl hesaplandığını açıkla (debug/UI için)."""
        if param not in PARAMETER_REGISTRY:
            return f"Unknown parameter: {param}"

        calc_fn, bounds = PARAMETER_REGISTRY[param]
        rt = self.tuner.get_runtime_metrics()
        raw = calc_fn(self.capacity, rt, self.mode)
        adjustment = self.tuner.get_adjustment(param)
        final = self.get(param)

        return (
            f"Parameter: {param}\n"
            f"  Description: {bounds.description}\n"
            f"  Mode: {self.mode.value}\n"
            f"  System: {self.capacity.total_ram_mb}MB RAM, {self.capacity.cpu_count} cores\n"
            f"  Runtime: CPU {rt.cpu_percent:.0f}%, MEM {rt.memory_percent:.0f}%, "
            f"Latency {rt.avg_response_ms:.0f}ms, Errors {rt.error_rate_percent:.1f}%\n"
            f"  Formula result: {raw:.2f}\n"
            f"  Auto-tuner adjustment: x{adjustment:.2f}\n"
            f"  Bounds: [{bounds.minimum}, {bounds.maximum}] {bounds.unit}\n"
            f"  Final value: {final:.2f} {bounds.unit}\n"
            f"  Override: {'YES — ' + str(self._override[param]) if param in self._override else 'No'}"
        )

    def health_report(self) -> Dict[str, Any]:
        """Sistem sağlık raporu."""
        rt = self.tuner.get_runtime_metrics()
        all_params = self.get_all()
        warnings = []

        if rt.cpu_percent > all_params.get("cpu_threshold", 90):
            warnings.append(f"CPU critical: {rt.cpu_percent:.0f}%")
        if rt.memory_percent > all_params.get("memory_threshold", 80):
            warnings.append(f"Memory critical: {rt.memory_percent:.0f}%")
        if rt.avg_response_ms > all_params.get("response_time_threshold", 2000):
            warnings.append(f"Latency high: {rt.avg_response_ms:.0f}ms")
        if rt.error_rate_percent > 5:
            warnings.append(f"Error rate high: {rt.error_rate_percent:.1f}%")

        return {
            "mode": self.mode.value,
            "system": {
                "ram_mb": self.capacity.total_ram_mb,
                "cpu_cores": self.capacity.cpu_count,
                "cpu_mhz": self.capacity.cpu_freq_mhz,
                "disk_free_mb": self.capacity.disk_free_mb,
            },
            "runtime": {
                "cpu_pct": rt.cpu_percent,
                "mem_pct": rt.memory_percent,
                "avg_latency_ms": rt.avg_response_ms,
                "error_rate_pct": rt.error_rate_percent,
                "active_threads": rt.active_threads,
            },
            "warnings": warnings,
            "parameters": all_params,
        }


# ─────────────────────────────────────────────
# 8. MODULE-LEVEL CONVENIENCE
# ─────────────────────────────────────────────

def get_adaptive_config() -> AdaptiveConfig:
    """Singleton erişim."""
    return AdaptiveConfig.instance()

def adaptive_get(param: str) -> float:
    """Kısayol: adaptive_get('network_timeout') → 42.0"""
    return AdaptiveConfig.instance().get(param)

def adaptive_get_int(param: str) -> int:
    """Kısayol: adaptive_get_int('batch_max_workers') → 4"""
    return AdaptiveConfig.instance().get_int(param)
