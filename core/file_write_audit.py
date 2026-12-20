"""Backward-compat shim: canonical implementations moved to core.audit_logger."""

from core.audit_logger import (
    FILE_WRITE_AUDIT_ACTORS,
    FILE_WRITE_AUDIT_ACTIONS,
    _normalize_file_write_actor,
    _normalize_file_write_action,
    build_file_write_audit_details,
    log_write_file_result,
)

__all__ = [
    "FILE_WRITE_AUDIT_ACTORS",
    "FILE_WRITE_AUDIT_ACTIONS",
    "_normalize_file_write_actor",
    "_normalize_file_write_action",
    "build_file_write_audit_details",
    "log_write_file_result",
]
