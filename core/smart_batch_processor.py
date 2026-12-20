"""
Parallel Tool Batch Processor v2
AI Engine ile entegre, paralel tool çalıştırma destekli
"""

import time
import threading
import logging
import os
from typing import List, Dict, Any, Optional, Set
from collections.abc import Callable
from dataclasses import dataclass, field
from enum import Enum
from collections import defaultdict
import uuid

from core.file_write_audit import log_write_file_result


class OperationType(Enum):
    """İşlem tipleri"""
    FILE_READ = "file_read"
    FILE_WRITE = "file_write"
    FILE_DELETE = "file_delete"
    TERMINAL = "terminal"
    WEB_SEARCH = "web_search"
    AI_CALL = "ai_call"


class OperationStatus(Enum):
    """İşlem durumları"""
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


@dataclass
class Operation:
    """Batch işlemi"""
    id: str
    type: OperationType
    priority: int  # 1-10, 1 = highest
    payload: Dict[str, Any]
    status: OperationStatus = OperationStatus.PENDING
    created_at: float = field(default_factory=time.time)
    started_at: Optional[float] = None
    completed_at: Optional[float] = None
    result: Any = None
    error: Optional[str] = None
    dependencies: Set[str] = field(default_factory=set)  # Bağımlı olduğu operation ID'leri
    progress_callback: Optional[Callable[[float], None]] = None


@dataclass
class BatchResult:
    """Batch sonucu"""
    operation_id: str
    success: bool
    result: Any = None
    error: Optional[str] = None
    duration: float = 0.0


class DependencyGraph:
    """İşlem bağımlılık grafı"""
    
    def __init__(self):
        self.operations: Dict[str, Operation] = {}
        self.dependencies: Dict[str, Set[str]] = defaultdict(set)
        self.dependents: Dict[str, Set[str]] = defaultdict(set)
    
    def add_operation(self, op: Operation):
        """İşlem ekle"""
        self.operations[op.id] = op
        for dep_id in op.dependencies:
            self.dependencies[op.id].add(dep_id)
            self.dependents[dep_id].add(op.id)
    
    def get_ready_operations(self) -> List[Operation]:
        """Çalışmaya hazır işlemleri al (bağımlılıkları tamamlanmış)"""
        ready = []
        for op_id, op in self.operations.items():
            if op.status == OperationStatus.PENDING:
                # Tüm bağımlılıklar tamamlandı mı?
                deps_completed = all(
                    dep_id in self.operations and self.operations[dep_id].status == OperationStatus.COMPLETED
                    for dep_id in self.dependencies[op_id]
                )
                if deps_completed:
                    ready.append(op)
        
        # Önceliğe göre sırala
        ready.sort(key=lambda x: x.priority)
        return ready
    
    def get_parallel_groups(self) -> List[List[Operation]]:
        """Paralel çalıştırılabilir grupları al"""
        groups = []
        completed = set()
        remaining = set(self.operations.keys())
        
        while remaining:
            # Bu tur çalıştırılabilir işlemler
            runnable = []
            for op_id in remaining:
                op = self.operations[op_id]
                deps_satisfied = all(
                    dep_id in completed 
                    for dep_id in self.dependencies[op_id]
                )
                if deps_satisfied:
                    runnable.append(op)
            
            if not runnable:
                # Circular dependency veya hata
                logging.error(f"[SECURITY] Dependency resolution failed for: {remaining}")
                break
            
            groups.append(runnable)
            for op in runnable:
                completed.add(op.id)
                remaining.remove(op.id)
        
        return groups


class ParallelToolBatchProcessor:
    """
    Akıllı batch processor
    - Dependency graph ile paralel çalıştırma
    - Semantic grouping
    - Deduplication
    - Progress reporting
    - Cancellation support
    """
    
    def __init__(self, max_workers: Optional[int] = None, root_path: Optional[str] = None):
        try:
            from core.adaptive_config import adaptive_get_int
            _default = adaptive_get_int('batch_max_workers')
        except Exception:
            _default = 4
        self.max_workers = max_workers if max_workers is not None else _default
        self.root_path = os.path.abspath(root_path) if isinstance(root_path, str) and root_path else os.getcwd()
        self.pending_queue: List[Operation] = []
        self.running_operations: Dict[str, Operation] = {}
        self.completed_operations: Dict[str, Operation] = {}
        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._worker_thread: Optional[threading.Thread] = None
        
        # Callbacks
        self.progress_callback: Optional[Callable[[str, float], None]] = None
        self.batch_complete_callback: Optional[Callable[[List[BatchResult]], None]] = None
        
        # Stats
        self.stats = {
            'total_processed': 0,
            'successful': 0,
            'failed': 0,
            'avg_batch_time': 0.0
        }

    def set_workspace_root(self, root_path: str) -> bool:
        try:
            normalized = os.path.abspath(str(root_path or "").strip())
            if not normalized or not os.path.isdir(normalized):
                return False
            self.root_path = normalized
            return True
        except Exception:
            return False
    
    def start(self):
        """Processor'ı başlat"""
        if self._worker_thread is None or not self._worker_thread.is_alive():
            self._stop_event.clear()
            self._worker_thread = threading.Thread(target=self._process_loop, daemon=True)
            self._worker_thread.start()
            logging.info("[SECURITY] ParallelToolBatchProcessor started")
    
    def stop(self):
        """Processor'ı durdur"""
        self._stop_event.set()
        if self._worker_thread:
            self._worker_thread.join(timeout=5.0)
        logging.info("[SECURITY] ParallelToolBatchProcessor stopped")
    
    def submit(self, 
               operation_type: OperationType,
               payload: Dict[str, Any],
               priority: int = 5,
               dependencies: Optional[Set[str]] = None,
               progress_callback: Optional[Callable[[float], None]] = None) -> str:
        """
        İşlem gönder
        
        Returns:
            str: Operation ID
        """
        op_id = str(uuid.uuid4())[:8]
        
        operation = Operation(
            id=op_id,
            type=operation_type,
            priority=priority,
            payload=payload,
            dependencies=dependencies or set(),
            progress_callback=progress_callback
        )
        
        with self._lock:
            self.pending_queue.append(operation)
            # Priority'ye göre sırala
            self.pending_queue.sort(key=lambda x: x.priority)
        
        logging.debug(f"[SECURITY] Operation submitted: {op_id} ({operation_type.value})")
        return op_id
    
    def submit_batch(self, operations: List[Dict[str, Any]]) -> List[str]:
        """
        Toplu işlem gönder
        
        Args:
            operations: [{'type': OperationType, 'payload': {...}, 'priority': 5}, ...]
            
        Returns:
            List[str]: Operation ID'leri
        """
        ids = []
        for op in operations:
            op_id = self.submit(
                operation_type=op['type'],
                payload=op['payload'],
                priority=op.get('priority', 5),
                dependencies=op.get('dependencies')
            )
            ids.append(op_id)
        
        return ids
    
    def cancel(self, operation_id: str) -> bool:
        """
        İşlem iptal et
        
        Returns:
            bool: Başarılı mı
        """
        with self._lock:
            # Pending queue'da mı?
            for i, op in enumerate(self.pending_queue):
                if op.id == operation_id:
                    op.status = OperationStatus.CANCELLED
                    self.pending_queue.pop(i)
                    logging.info(f"[SECURITY] Operation cancelled: {operation_id}")
                    return True
            
            # Running'de mi?
            if operation_id in self.running_operations:
                # Running işlemler hemen durdurulamaz, flag set edilir
                logging.warning(f"[SECURITY] Cannot cancel running operation immediately: {operation_id}")
                return False
        
        return False
    
    def get_status(self, operation_id: str) -> Optional[OperationStatus]:
        """İşlem durumunu al"""
        with self._lock:
            # Pending
            for op in self.pending_queue:
                if op.id == operation_id:
                    return op.status
            
            # Running
            if operation_id in self.running_operations:
                return self.running_operations[operation_id].status
            
            # Completed
            if operation_id in self.completed_operations:
                return self.completed_operations[operation_id].status
        
        return None
    
    def wait_for_completion(self, operation_ids: List[str], timeout: Optional[float] = None) -> Dict[str, BatchResult]:
        """
        İşlemlerin tamamlanmasını bekle
        
        Args:
            operation_ids: Beklenecek operation ID'leri
            timeout: Maksimum bekleme süresi (saniye)
            
        Returns:
            Dict[str, BatchResult]: Sonuçlar
        """
        start_time = time.time()
        results = {}
        
        while len(results) < len(operation_ids):
            # Timeout kontrolü
            if timeout and (time.time() - start_time) > timeout:
                logging.warning(f"[SECURITY] Wait timeout for operations: {operation_ids}")
                break
            
            # Tamamlananları kontrol et
            with self._lock:
                for op_id in operation_ids:
                    if op_id in self.completed_operations and op_id not in results:
                        op = self.completed_operations[op_id]
                        results[op_id] = BatchResult(
                            operation_id=op_id,
                            success=op.status == OperationStatus.COMPLETED,
                            result=op.result,
                            error=op.error,
                            duration=(op.completed_at or 0) - (op.started_at or 0)
                        )
            
            if len(results) < len(operation_ids):
                time.sleep(0.1)
        
        return results
    
    def _process_loop(self):
        """Ana işlem döngüsü"""
        while not self._stop_event.is_set():
            try:
                # Dependency graph oluştur
                graph = self._build_dependency_graph()
                
                # Paralel grupları al
                parallel_groups = graph.get_parallel_groups()
                
                for group in parallel_groups:
                    if self._stop_event.is_set():
                        break
                    
                    # Bu grubu paralel çalıştır
                    self._execute_parallel_group(group)
                
                # Boşta bekle
                if not parallel_groups:
                    time.sleep(0.1)
                    
            except Exception as e:
                logging.error(f"[SECURITY] Batch processing error: {e}")
                time.sleep(0.5)
    
    def _build_dependency_graph(self) -> DependencyGraph:
        """Dependency graph oluştur"""
        graph = DependencyGraph()
        
        with self._lock:
            # Pending queue'daki tüm işlemleri ekle
            for op in self.pending_queue:
                graph.add_operation(op)
        
        return graph
    
    def _execute_parallel_group(self, group: List[Operation]):
        """Paralel grup çalıştır"""
        import concurrent.futures
        
        start_time = time.time()
        
        with concurrent.futures.ThreadPoolExecutor(max_workers=self.max_workers) as executor:
            # Future'ları submit et
            future_to_op = {}
            for op in group:
                with self._lock:
                    op.status = OperationStatus.RUNNING
                    op.started_at = time.time()
                    self.running_operations[op.id] = op
                
                future = executor.submit(self._execute_operation, op)
                future_to_op[future] = op
            
            # Sonuçları bekle
            for future in concurrent.futures.as_completed(future_to_op):
                op = future_to_op[future]
                
                try:
                    result = future.result()
                    op.result = result
                    op.status = OperationStatus.COMPLETED
                    op.completed_at = time.time()
                    self.stats['successful'] += 1
                    
                except Exception as e:
                    op.error = str(e)
                    op.status = OperationStatus.FAILED
                    op.completed_at = time.time()
                    self.stats['failed'] += 1
                    logging.error(f"[SECURITY] Operation failed: {op.id} - {e}")
                
                # Cleanup
                with self._lock:
                    if op.id in self.running_operations:
                        del self.running_operations[op.id]
                    self.completed_operations[op.id] = op
                
                self.stats['total_processed'] += 1
                
                # Progress callback
                if self.progress_callback:
                    progress = self.stats['total_processed'] / (self.stats['total_processed'] + len(self.pending_queue))
                    self.progress_callback(op.id, progress)
        
        batch_time = time.time() - start_time
        self._update_stats(batch_time)
    
    def _execute_operation(self, op: Operation) -> Any:
        """Tek işlem çalıştır"""
        logging.debug(f"[SECURITY] Executing: {op.id} ({op.type.value})")
        
        # İşlem tipine göre handler çağır
        handler = self._get_handler(op.type)
        
        if handler:
            return handler(op.payload)
        else:
            raise ValueError(f"Unknown operation type: {op.type}")
    
    def _get_handler(self, op_type: OperationType) -> Optional[Callable[[Dict[str, Any]], Any]]:
        """İşlem tipine göre handler al"""
        handlers = {
            OperationType.FILE_READ: self._handle_file_read,
            OperationType.FILE_WRITE: self._handle_file_write,
            OperationType.TERMINAL: self._handle_terminal,
        }
        return handlers.get(op_type)
    
    def _handle_file_read(self, payload: Dict[str, Any]) -> Any:
        """Dosya okuma handler'ı"""
        from core.file_manager import FileManager
        
        file_path = payload.get('file_path')
        if not isinstance(file_path, str) or not file_path:
            raise ValueError("Missing file_path for file read operation")
        fm = FileManager(root_path=self.root_path)
        content = fm.read_file(file_path)
        if content is None:
            raise Exception(f"Failed to read file: {file_path}")
        return content
    
    def _handle_file_write(self, payload: Dict[str, Any]) -> Any:
        """Dosya yazma handler'ı"""
        from core.file_manager import FileManager

        file_path = payload.get('file_path')
        content = payload.get('content')
        if not isinstance(file_path, str) or not file_path:
            raise ValueError("Missing file_path for file write operation")
        if not isinstance(content, str):
            raise ValueError("Missing content for file write operation")
        fm = FileManager(root_path=self.root_path)

        write_metadata: Dict[str, Any] = {}
        success = fm.write_file(file_path, content, metadata_out=write_metadata)
        log_write_file_result(
            file_path=file_path,
            write_metadata=write_metadata,
            success=success,
            actor='ai',
            action='write_file_tool',
            operation_kind='batch_tool_write',
            executor='smart_batch_processor',
            extra_details={'tool': 'WRITE_FILE'},
        )
        if not success:
            raise Exception(f"Failed to write file: {file_path}")

        return True

    def _handle_terminal(self, payload: Dict[str, Any]) -> Any:
        """Terminal handler'ı - singleton kullan"""
        from core.parallel_tool_executor import get_terminal
        
        command = payload.get('command')
        working_dir = payload.get('working_directory')
        if not isinstance(command, str) or not command:
            raise ValueError("Missing command for terminal operation")
        working_dir_path = working_dir if isinstance(working_dir, str) and working_dir else "."
        
        # Singleton terminal kullan - working directory ile!
        terminal = get_terminal(working_dir_path)
        
        result = terminal.execute_command(command, timeout=30.0)
        return result
    
    def _update_stats(self, batch_time: float):
        """İstatistikleri güncelle"""
        if self.stats['total_processed'] > 0:
            self.stats['avg_batch_time'] = (
                (self.stats['avg_batch_time'] * (self.stats['total_processed'] - 1) + batch_time)
                / self.stats['total_processed']
            )


# Global instance
_smart_batch_processor: Optional[ParallelToolBatchProcessor] = None


def get_parallel_tool_batch_processor(max_workers: Optional[int] = None, root_path: Optional[str] = None) -> ParallelToolBatchProcessor:
    """Global smart batch processor instance"""
    global _smart_batch_processor
    if _smart_batch_processor is None:
        if max_workers is None:
            try:
                from core.adaptive_config import adaptive_get_int
                max_workers = adaptive_get_int('batch_max_workers')
            except Exception:
                max_workers = 4
        _smart_batch_processor = ParallelToolBatchProcessor(max_workers, root_path=root_path)
        _smart_batch_processor.start()
    elif root_path:
        _smart_batch_processor.set_workspace_root(root_path)
    return _smart_batch_processor
