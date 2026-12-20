"""
Audit Logging Module
Tüm güvenlik-relevant olayların kaydedilmesi için
"""

import json
import logging
import time
from datetime import datetime
from typing import Dict, Any, Optional, List
from dataclasses import dataclass, asdict
from pathlib import Path
import threading


@dataclass
class AuditEvent:
    """Audit olayı"""
    timestamp: str
    event_type: str
    actor: str  # "user", "ai", "system"
    action: str
    resource: str
    status: str  # "success", "failure", "blocked"
    details: Dict[str, Any]
    session_id: Optional[str] = None
    request_id: Optional[str] = None
    ip_address: Optional[str] = None
    content_hash: Optional[str] = None
    
    def to_dict(self) -> Dict[str, Any]:
        """Dict'e çevir"""
        return asdict(self)
    
    def to_json(self) -> str:
        """JSON'a çevir"""
        return json.dumps(self.to_dict(), ensure_ascii=False)


class AuditLogger:
    """Audit logger sınıfı"""
    
    def __init__(self, log_dir: str = "audit_logs"):
        self.log_dir = Path(log_dir)
        self.log_dir.mkdir(exist_ok=True)
        
        # Günlük log dosyası
        self.current_date = datetime.now().strftime("%Y-%m-%d")
        self.log_file = self.log_dir / f"audit_{self.current_date}.jsonl"
        
        # Thread safety
        self._lock = threading.Lock()
        
        # Tampon - toplu yazma için
        self._buffer: List[AuditEvent] = []
        self._buffer_size = 10
        self._buffer_timeout = 5  # saniye
        self._last_flush = time.time()
        
        # İstatistikler
        self._stats = {
            'total_events': 0,
            'events_by_type': {},
            'blocked_events': 0
        }
    
    def _get_log_file(self) -> Path:
        """Güncel log dosyasını al (gün değişirse yeni dosya)"""
        current_date = datetime.now().strftime("%Y-%m-%d")
        if current_date != self.current_date:
            self.current_date = current_date
            self.log_file = self.log_dir / f"audit_{self.current_date}.jsonl"
        return self.log_file
    
    def log(self, event, immediate: bool = False):
        """
        Audit olayını logla
        
        Args:
            event: Loglanacak olay (AuditEvent veya string mesaj)
            immediate: Hemen yaz (False ise buffer'da birikir)
        """
        # Eğer string gelirse, AuditEvent'e çevir
        if isinstance(event, str):
            event = AuditEvent(
                timestamp=datetime.now().isoformat(),
                event_type="system_message",
                actor="system",
                action="log",
                resource="log",
                status="success",
                details={'message': event}
            )
        
        with self._lock:
            # İstatistikleri güncelle
            self._stats['total_events'] += 1
            self._stats['events_by_type'][event.event_type] = \
                self._stats['events_by_type'].get(event.event_type, 0) + 1
            
            if event.status == "blocked":
                self._stats['blocked_events'] += 1
            
            # Buffer'a ekle veya hemen yaz
            if immediate:
                self._write_event(event)
            else:
                self._buffer.append(event)
                
                # Buffer dolu veya timeout olduysa flush et
                if (len(self._buffer) >= self._buffer_size or 
                    time.time() - self._last_flush > self._buffer_timeout):
                    self._flush_buffer()
    
    # Alias for backward compatibility
    log_event = log
    
    def _write_event(self, event: AuditEvent):
        """Olayı dosyaya yaz"""
        try:
            log_file = self._get_log_file()
            with open(log_file, 'a', encoding='utf-8') as f:
                f.write(event.to_json() + '\n')
        except Exception as e:
            logging.error(f"[AUDIT] Failed to write audit event: {e}")
    
    def _flush_buffer(self):
        """Buffer'ı dosyaya yaz"""
        if not self._buffer:
            return
        
        try:
            log_file = self._get_log_file()
            with open(log_file, 'a', encoding='utf-8') as f:
                for event in self._buffer:
                    f.write(event.to_json() + '\n')
            
            self._buffer.clear()
            self._last_flush = time.time()
        except Exception as e:
            logging.error(f"[AUDIT] Failed to flush audit buffer: {e}")
    
    def flush(self):
        """Manuel flush"""
        with self._lock:
            self._flush_buffer()
    
    def get_stats(self) -> Dict[str, Any]:
        """İstatistikleri al"""
        with self._lock:
            return self._stats.copy()
    
    def query_logs(self, 
                   start_time: Optional[str] = None,
                   end_time: Optional[str] = None,
                   event_type: Optional[str] = None,
                   actor: Optional[str] = None,
                   status: Optional[str] = None,
                   limit: int = 100) -> List[AuditEvent]:
        """
        Logları sorgula
        
        Args:
            start_time: Başlangıç zamanı (ISO format)
            end_time: Bitiş zamanı (ISO format)
            event_type: Olay tipi filtresi
            actor: Actor filtresi
            status: Status filtresi
            limit: Maksimum sonuç sayısı
        """
        results = []
        
        # Tüm log dosyalarını tara
        log_files = sorted(self.log_dir.glob("audit_*.jsonl"), reverse=True)
        
        for log_file in log_files:
            try:
                with open(log_file, encoding='utf-8') as f:
                    for line in f:
                        if not line.strip():
                            continue
                        
                        try:
                            data = json.loads(line)
                            event = AuditEvent(**data)
                            
                            # Filtrele
                            if start_time and event.timestamp < start_time:
                                continue
                            if end_time and event.timestamp > end_time:
                                continue
                            if event_type and event.event_type != event_type:
                                continue
                            if actor and event.actor != actor:
                                continue
                            if status and event.status != status:
                                continue
                            
                            results.append(event)
                            
                            if len(results) >= limit:
                                return results
                        except Exception:
                            continue
                            
            except Exception as e:
                logging.error(f"[AUDIT] Failed to read log file {log_file}: {e}")
        
        return results
    
    def generate_report(self, days: int = 7) -> Dict[str, Any]:
        """Audit raporu oluştur"""
        # Son N günün loglarını analiz et
        events = self.query_logs(limit=10000)
        
        # İstatistikler
        by_type = {}
        by_actor = {}
        by_status = {}
        blocked_events = []
        
        for event in events:
            by_type[event.event_type] = by_type.get(event.event_type, 0) + 1
            by_actor[event.actor] = by_actor.get(event.actor, 0) + 1
            by_status[event.status] = by_status.get(event.status, 0) + 1
            
            if event.status == "blocked":
                blocked_events.append(event)
        
        return {
            'period_days': days,
            'total_events': len(events),
            'events_by_type': by_type,
            'events_by_actor': by_actor,
            'events_by_status': by_status,
            'blocked_count': len(blocked_events),
            'blocked_details': [
                {
                    'timestamp': e.timestamp,
                    'action': e.action,
                    'resource': e.resource,
                    'details': e.details
                }
                for e in blocked_events[:10]  # Son 10 engellenen
            ]
        }


# Global audit logger instance
_audit_logger = AuditLogger()


def get_audit_logger() -> AuditLogger:
    """Global audit logger instance'ı al"""
    return _audit_logger


# Helper fonksiyonlar

def log_file_access(
    file_path: str,
    action: str,  # "read", "write", "delete"
    actor: str,
    status: str,
    details: Optional[Dict[str, Any]] = None,
    content_hash: Optional[str] = None,
):
    """Dosya erişimini logla"""
    event = AuditEvent(
        timestamp=datetime.now().isoformat(),
        event_type="file_access",
        actor=actor,
        action=action,
        resource=file_path,
        status=status,
        details=details or {},
        content_hash=content_hash,
    )
    _audit_logger.log(event)


def log_terminal_command(
    command: str,
    actor: str,
    status: str,
    output_size: Optional[int] = None,
    execution_time: Optional[float] = None
):
    """Terminal komutunu logla"""
    event = AuditEvent(
        timestamp=datetime.now().isoformat(),
        event_type="terminal_command",
        actor=actor,
        action="execute",
        resource=command[:100],  # İlk 100 karakter
        status=status,
        details={
            'output_size': output_size,
            'execution_time': execution_time
        }
    )
    _audit_logger.log(event)


def log_network_request(
    url: str,
    actor: str,
    status: str,
    response_size: Optional[int] = None,
    error_message: Optional[str] = None
):
    """Network isteğini logla"""
    event = AuditEvent(
        timestamp=datetime.now().isoformat(),
        event_type="network_request",
        actor=actor,
        action="request",
        resource=url[:200],  # İlk 200 karakter
        status=status,
        details={
            'response_size': response_size,
            'error': error_message
        }
    )
    _audit_logger.log(event)


def log_security_event(
    event_type: str,  # "rate_limit", "path_escape", "dangerous_command", "input_sanitization"
    action: str,
    resource: str,
    details: Optional[Dict[str, Any]] = None
):
    """Güvenlik olayını logla"""
    event = AuditEvent(
        timestamp=datetime.now().isoformat(),
        event_type=f"security_{event_type}",
        actor="system",
        action=action,
        resource=resource,
        status="blocked",
        details=details or {}
    )
    _audit_logger.log(event, immediate=True)  # Güvenlik olayları hemen yazılsın


def log_ai_action(
    action: str,  # "tool_call", "file_create", "code_edit"
    details: Dict[str, Any],
    status: str = "success"
):
    """AI aksiyonunu logla"""
    event = AuditEvent(
        timestamp=datetime.now().isoformat(),
        event_type="ai_action",
        actor="ai",
        action=action,
        resource=details.get('file_path', 'unknown'),
        status=status,
        details=details
    )
    _audit_logger.log(event)


# ---------------------------------------------------------------------------
# Forensic-grade file-write audit helpers (moved from file_write_audit.py)
# ---------------------------------------------------------------------------

FILE_WRITE_AUDIT_ACTORS = frozenset({"ai", "user", "system"})

FILE_WRITE_AUDIT_ACTIONS = frozenset(
    {
        "write_file_tool",
        "write_file_recovery",
        "advanced_reasoning_write",
        "search_replace_apply",
        "editor_save",
        "editor_append",
        "auto_fix_write",
        "snapshot_restore_write",
        "debug_dump_write",
    }
)


def _normalize_file_write_actor(actor: str) -> str:
    normalized = str(actor or "").strip().lower()
    if normalized in FILE_WRITE_AUDIT_ACTORS:
        return normalized
    return "system"


def _normalize_file_write_action(action: str) -> str:
    normalized = str(action or "").strip().lower()
    if normalized in FILE_WRITE_AUDIT_ACTIONS:
        return normalized
    return "write_file_tool"


def build_file_write_audit_details(
    write_metadata: Optional[dict[str, Any]] = None,
    *,
    operation_kind: str = "",
    executor: str = "",
    extra_details: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    metadata = write_metadata if isinstance(write_metadata, dict) else {}
    details: dict[str, Any] = {
        "encoding": metadata.get("encoding"),
        "newline_style": metadata.get("newline_style"),
        "atomic": metadata.get("atomic"),
        "backup": metadata.get("backup"),
        "content_length": metadata.get("content_length"),
    }
    if operation_kind:
        details["operation_kind"] = str(operation_kind)
    if executor:
        details["executor"] = str(executor)
    if isinstance(extra_details, dict):
        details.update(extra_details)
    return details


def log_write_file_result(
    *,
    file_path: str,
    write_metadata: Optional[dict[str, Any]],
    success: bool,
    actor: str,
    action: str,
    operation_kind: str = "",
    executor: str = "",
    extra_details: Optional[dict[str, Any]] = None,
) -> None:
    metadata = write_metadata if isinstance(write_metadata, dict) else {}
    details = build_file_write_audit_details(
        metadata,
        operation_kind=operation_kind,
        executor=executor,
        extra_details=extra_details,
    )
    normalized_actor = _normalize_file_write_actor(actor)
    normalized_action = _normalize_file_write_action(action)
    resolved_path = str(metadata.get("resolved_path") or file_path)

    if success:
        log_file_access(
            file_path=resolved_path,
            action=normalized_action,
            actor=normalized_actor,
            status="success",
            details=details,
            content_hash=metadata.get("content_hash"),
        )
        return

    failure_details = {
        **details,
        "error": metadata.get("error") or "WriteFailed",
        "message": metadata.get("message") or f"Failed to write {file_path}",
        "attempted_content_hash": metadata.get("attempted_content_hash"),
    }
    log_file_access(
        file_path=resolved_path,
        action=normalized_action,
        actor=normalized_actor,
        status="failure",
        details=failure_details,
    )
