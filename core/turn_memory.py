"""Turn-level typed memory for long-session stability.

Survives aggressive context trimming by keeping structured, queryable
records of writes, reads, tests, errors, and decisions.
"""

from __future__ import annotations

import hashlib
import re
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Set


@dataclass
class FileVersion:
    path: str
    content_hash: str
    timestamp: float
    change_summary: str = ""
    lines_changed: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "path": self.path,
            "content_hash": self.content_hash,
            "timestamp": self.timestamp,
            "change_summary": self.change_summary,
            "lines_changed": self.lines_changed,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> FileVersion:
        return cls(
            path=str(data.get("path", "")),
            content_hash=str(data.get("content_hash", "")),
            timestamp=float(data.get("timestamp", 0) or 0),
            change_summary=str(data.get("change_summary", "")),
            lines_changed=int(data.get("lines_changed", 0) or 0),
        )


@dataclass
class ReadSnapshot:
    path: str
    read_at: float
    start_line: Optional[int] = None
    end_line: Optional[int] = None
    total_lines: int = 0
    excerpt_hash: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "path": self.path,
            "read_at": self.read_at,
            "start_line": self.start_line,
            "end_line": self.end_line,
            "total_lines": self.total_lines,
            "excerpt_hash": self.excerpt_hash,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ReadSnapshot:
        return cls(
            path=str(data.get("path", "")),
            read_at=float(data.get("read_at", 0) or 0),
            start_line=data.get("start_line"),
            end_line=data.get("end_line"),
            total_lines=int(data.get("total_lines", 0) or 0),
            excerpt_hash=str(data.get("excerpt_hash", "")),
        )


@dataclass
class TestResult:
    command: str
    exit_code: int
    summary: str
    passed: bool
    run_at: float
    affected_files: Set[str] = field(default_factory=set)

    def to_dict(self) -> dict[str, Any]:
        return {
            "command": self.command,
            "exit_code": self.exit_code,
            "summary": self.summary,
            "passed": self.passed,
            "run_at": self.run_at,
            "affected_files": sorted(self.affected_files),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> TestResult:
        return cls(
            command=str(data.get("command", "")),
            exit_code=int(data.get("exit_code", 0) or 0),
            summary=str(data.get("summary", "")),
            passed=bool(data.get("passed", False)),
            run_at=float(data.get("run_at", 0) or 0),
            affected_files=set(data.get("affected_files", []) or []),
        )


@dataclass
class ErrorPattern:
    error_type: str
    message_signature: str
    first_seen: float
    count: int = 1
    last_file: str = ""
    last_line: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "error_type": self.error_type,
            "message_signature": self.message_signature,
            "first_seen": self.first_seen,
            "count": self.count,
            "last_file": self.last_file,
            "last_line": self.last_line,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ErrorPattern:
        return cls(
            error_type=str(data.get("error_type", "")),
            message_signature=str(data.get("message_signature", "")),
            first_seen=float(data.get("first_seen", 0) or 0),
            count=int(data.get("count", 1) or 1),
            last_file=str(data.get("last_file", "")),
            last_line=int(data.get("last_line", 0) or 0),
        )


@dataclass
class DecisionLog:
    task_index: int
    decision: str
    reason: str
    timestamp: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "task_index": self.task_index,
            "decision": self.decision,
            "reason": self.reason,
            "timestamp": self.timestamp,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> DecisionLog:
        return cls(
            task_index=int(data.get("task_index", 0) or 0),
            decision=str(data.get("decision", "")),
            reason=str(data.get("reason", "")),
            timestamp=float(data.get("timestamp", 0) or 0),
        )


class TurnMemory:
    """Structured, queryable memory for a single AI session."""

    def __init__(self) -> None:
        self.files_written: Dict[str, List[FileVersion]] = {}
        self.files_read: Dict[str, List[ReadSnapshot]] = {}
        self.tests_run: List[TestResult] = []
        self.errors_seen: List[ErrorPattern] = []
        self.decisions: List[DecisionLog] = []
        self._lock = threading.RLock()

    # ------------------------------------------------------------------
    # Remember
    # ------------------------------------------------------------------

    def remember_write(self, path: str, content: str, summary: str = "") -> None:
        """Record a file write or edit."""
        versions = self.files_written.setdefault(path, [])
        versions.append(FileVersion(
            path=path,
            content_hash=hashlib.md5(content.encode()).hexdigest()[:16],
            timestamp=time.time(),
            change_summary=summary,
            lines_changed=content.count("\n"),
        ))
        # Keep last 10 versions per file to prevent unbounded growth
        if len(versions) > 10:
            self.files_written[path] = versions[-10:]

    def remember_read(self, path: str, start: Optional[int], end: Optional[int], total: int) -> None:
        """Record a file read."""
        reads = self.files_read.setdefault(path, [])
        reads.append(ReadSnapshot(
            path=path,
            read_at=time.time(),
            start_line=start,
            end_line=end,
            total_lines=total,
        ))
        # Keep last 5 reads per file
        if len(reads) > 5:
            self.files_read[path] = reads[-5:]

    def remember_test(self, command: str, exit_code: int, summary: str, affected: Set[str] | None = None) -> None:
        """Record a test/verification run."""
        self.tests_run.append(TestResult(
            command=command,
            exit_code=exit_code,
            summary=summary,
            passed=(exit_code == 0),
            run_at=time.time(),
            affected_files=affected or set(),
        ))
        # Keep last 20 test runs
        if len(self.tests_run) > 20:
            self.tests_run = self.tests_run[-20:]

    def remember_error(self, error_type: str, message: str, file: str = "", line: int = 0) -> None:
        """Record an error, deduplicating by normalized signature."""
        sig = re.sub(r"\d+", "#", message)[:80]
        with self._lock:
            for ep in self.errors_seen:
                if ep.error_type == error_type and ep.message_signature == sig:
                    ep.count += 1
                    ep.last_file = file
                    ep.last_line = line
                    return
            self.errors_seen.append(ErrorPattern(
                error_type=error_type,
                message_signature=sig,
                first_seen=time.time(),
                last_file=file,
                last_line=line,
            ))

    def remember_decision(self, task_index: int, decision: str, reason: str) -> None:
        """Record a significant decision for post-hoc analysis."""
        self.decisions.append(DecisionLog(
            task_index=task_index,
            decision=decision,
            reason=reason,
            timestamp=time.time(),
        ))
        if len(self.decisions) > 50:
            self.decisions = self.decisions[-50:]

    # ------------------------------------------------------------------
    # Query
    # ------------------------------------------------------------------

    def query_recurring_errors(self, threshold: int = 2) -> List[ErrorPattern]:
        """Return errors seen at least threshold times."""
        with self._lock:
            return [e for e in self.errors_seen if e.count >= threshold]

    def get_file_history(self, path: str) -> List[FileVersion]:
        """Return version history for a file."""
        return list(self.files_written.get(path, []))

    def get_last_test(self) -> Optional[TestResult]:
        """Return the most recent test result."""
        return self.tests_run[-1] if self.tests_run else None

    # ------------------------------------------------------------------
    # Summary
    # ------------------------------------------------------------------

    def get_summary(self, max_chars: int = 2000) -> str:
        """Dense, human-readable summary suitable for an AI context message."""
        with self._lock:
            parts: List[str] = []
            # Recent writes
            recent_writes = sorted(
                [(p, v[-1]) for p, v in self.files_written.items() if v],
                key=lambda x: x[1].timestamp,
                reverse=True,
            )[:5]
            if recent_writes:
                parts.append("RECENT WRITES:")
                for p, v in recent_writes:
                    ts = time.strftime("%H:%M", time.localtime(v.timestamp))
                    summary = v.change_summary or f"{v.lines_changed} lines"
                    parts.append(f"  {p} ({ts}) — {summary}")
            # Recurring errors
            recurring = self.query_recurring_errors(threshold=2)
            if recurring:
                parts.append("RECURRING ERRORS:")
                for e in recurring[:3]:
                    parts.append(f"  {e.error_type} x{e.count}: {e.message_signature}")
            # Last test result
            if self.tests_run:
                t = self.tests_run[-1]
                status = "PASS" if t.passed else "FAIL"
                ts = time.strftime("%H:%M", time.localtime(t.run_at))
                parts.append(f"LAST TEST: {status} ({t.command[:60]}) at {ts}")
            # Recent reads
            recent_reads = sorted(
                [(p, r[-1]) for p, r in self.files_read.items() if r],
                key=lambda x: x[1].read_at,
                reverse=True,
            )[:3]
            if recent_reads:
                parts.append("RECENT READS:")
                for p, r in recent_reads:
                    ts = time.strftime("%H:%M", time.localtime(r.read_at))
                    parts.append(f"  {p} ({ts})")

        if not parts:
            return ""

        header = "[TURN MEMORY — ALREADY COMPLETED. Skip repeating these actions and focus on remaining tasks.]"
        summary = "\n".join([header] + parts)
        return summary[:max_chars]

    # ------------------------------------------------------------------
    # Serialization
    # ------------------------------------------------------------------

    def to_dict(self) -> dict[str, Any]:
        with self._lock:
            return {
                "files_written": {
                    k: [v.to_dict() for v in vals]
                    for k, vals in self.files_written.items()
                },
                "files_read": {
                    k: [r.to_dict() for r in vals]
                    for k, vals in self.files_read.items()
                },
                "tests_run": [t.to_dict() for t in self.tests_run],
                "errors_seen": [e.to_dict() for e in self.errors_seen],
                "decisions": [d.to_dict() for d in self.decisions],
            }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> TurnMemory:
        mem = cls()
        for k, vals in data.get("files_written", {}).items():
            mem.files_written[k] = [FileVersion.from_dict(v) for v in vals]
        for k, vals in data.get("files_read", {}).items():
            mem.files_read[k] = [ReadSnapshot.from_dict(r) for r in vals]
        mem.tests_run = [TestResult.from_dict(t) for t in data.get("tests_run", [])]
        mem.errors_seen = [ErrorPattern.from_dict(e) for e in data.get("errors_seen", [])]
        mem.decisions = [DecisionLog.from_dict(d) for d in data.get("decisions", [])]
        return mem
