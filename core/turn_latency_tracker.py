"""Turn Latency Tracker — lightweight per-turn performance telemetry.

Records the start/end timestamps of each orchestration turn, the number of
tools executed, and the total latency. Writes to a JSONL file in the app
directory so users can analyze trends over time.

Usage (from ui/main_window.py):
    from core.turn_latency_tracker import TurnLatencyTracker

    tracker = TurnLatencyTracker(app_dir="/path/to/app/dir")
    tracker.start_turn(turn_index=1)
    # ... orchestration ...
    tracker.end_turn(tool_count=3)

Analysis:
    python tools/turn_latency_analyzer.py
"""

from __future__ import annotations

import json
import logging
import os
import threading
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any


@dataclass(slots=True)
class TurnLatencyRecord:
    turn_index: int
    start_ts: float
    end_ts: float = 0.0
    latency_ms: float = 0.0
    tool_count: int = 0
    file_op_count: int = 0
    search_replace_count: int = 0
    read_file_count: int = 0
    terminal_count: int = 0
    # New read-only / verification / guard tools
    search_symbol_count: int = 0
    find_references_count: int = 0
    ast_query_count: int = 0
    surprise_detector_count: int = 0
    why_tool_count: int = 0
    proof_tool_count: int = 0
    side_effect_tracker_count: int = 0
    python_sandbox_count: int = 0
    list_files_count: int = 0
    git_status_count: int = 0
    git_diff_count: int = 0
    run_tests_count: int = 0
    session_start_ts: float = 0.0
    start_state: str = ""
    end_state: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class TurnLatencyTracker:
    """Thread-safe turn latency tracker."""

    _FILE_NAME = "turn_latency.jsonl"

    def __init__(self, app_dir: str = "") -> None:
        self._app_dir = app_dir or os.getcwd()
        self._log_path = Path(self._app_dir) / self._FILE_NAME
        self._lock = threading.Lock()
        self._current: TurnLatencyRecord | None = None
        self._recent_writes: list[int] = []  # Phase 2B: file_op + SR per turn
        self._session_start_ts = time.time()

    def start_turn(self, turn_index: int, state: str = "") -> None:
        """Begin tracking a new turn."""
        with self._lock:
            self._current = TurnLatencyRecord(
                turn_index=turn_index,
                start_ts=time.time(),
                session_start_ts=self._session_start_ts,
                start_state=state,
            )

    def end_turn(
        self,
        tool_count: int = 0,
        file_op_count: int = 0,
        search_replace_count: int = 0,
        read_file_count: int = 0,
        terminal_count: int = 0,
        end_state: str = "",
        search_symbol_count: int = 0,
        find_references_count: int = 0,
        ast_query_count: int = 0,
        surprise_detector_count: int = 0,
        why_tool_count: int = 0,
        proof_tool_count: int = 0,
        side_effect_tracker_count: int = 0,
        python_sandbox_count: int = 0,
        list_files_count: int = 0,
        git_status_count: int = 0,
        git_diff_count: int = 0,
        run_tests_count: int = 0,
    ) -> None:
        """Finalize the current turn and append to log."""
        with self._lock:
            if self._current is None:
                return
            rec = self._current
            rec.end_ts = time.time()
            rec.latency_ms = round((rec.end_ts - rec.start_ts) * 1000, 2)
            rec.tool_count = tool_count
            rec.file_op_count = file_op_count
            rec.search_replace_count = search_replace_count
            rec.read_file_count = read_file_count
            rec.terminal_count = terminal_count
            rec.search_symbol_count = search_symbol_count
            rec.find_references_count = find_references_count
            rec.ast_query_count = ast_query_count
            rec.surprise_detector_count = surprise_detector_count
            rec.why_tool_count = why_tool_count
            rec.proof_tool_count = proof_tool_count
            rec.side_effect_tracker_count = side_effect_tracker_count
            rec.python_sandbox_count = python_sandbox_count
            rec.list_files_count = list_files_count
            rec.git_status_count = git_status_count
            rec.git_diff_count = git_diff_count
            rec.run_tests_count = run_tests_count
            rec.session_start_ts = self._session_start_ts
            rec.end_state = end_state
            self._append(rec)
            # Phase 2B: keep in-memory churn history for adaptive timeout
            self._recent_writes.append(file_op_count + search_replace_count)
            if len(self._recent_writes) > 20:
                self._recent_writes = self._recent_writes[-20:]
            self._current = None

    def recent_write_sum(self, last_n: int = 3) -> int:
        """Return total file-op + SR count over the last N completed turns."""
        with self._lock:
            return sum(self._recent_writes[-last_n:])

    def _append(self, rec: TurnLatencyRecord) -> None:
        try:
            with self._log_path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(rec.to_dict(), ensure_ascii=False) + "\n")
        except Exception as e:
            logging.debug(f"TurnLatencyTracker write error: {e}")

    def get_records(self, limit: int | None = 100) -> list[TurnLatencyRecord]:
        """Return recent records (newest first). Use limit=None for all records."""
        records: list[TurnLatencyRecord] = []
        try:
            if not self._log_path.exists():
                return records
            with self._log_path.open("r", encoding="utf-8", errors="replace") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        d = json.loads(line)
                        records.append(TurnLatencyRecord(**d))
                    except Exception:
                        pass
        except Exception as e:
            logging.debug(f"TurnLatencyTracker read error: {e}")
        records.sort(key=lambda r: r.turn_index, reverse=True)
        if limit is None:
            return records
        return records[:limit]

    def get_session_records(self, limit: int = 100) -> list[TurnLatencyRecord]:
        """Return recent records for the current session (newest first)."""
        session_records = [
            r
            for r in self.get_records(limit=None)
            if r.session_start_ts == self._session_start_ts
        ]
        return session_records[:limit]

    def get_summary(self, last_n: int = 10) -> dict[str, Any]:
        """Compute latency summary statistics over the last N turns."""
        records = self.get_session_records(limit=last_n)
        if not records:
            return {"count": 0, "avg_ms": 0.0, "max_ms": 0.0, "min_ms": 0.0}
        latencies = [r.latency_ms for r in records if r.latency_ms >= 0]
        if not latencies:
            return {"count": 0, "avg_ms": 0.0, "max_ms": 0.0, "min_ms": 0.0}
        return {
            "count": len(latencies),
            "avg_ms": round(sum(latencies) / len(latencies), 2),
            "max_ms": round(max(latencies), 2),
            "min_ms": round(min(latencies), 2),
        }

    def clear(self) -> None:
        """Truncate the latency log."""
        try:
            if self._log_path.exists():
                self._log_path.write_text("", encoding="utf-8")
        except Exception as e:
            logging.debug(f"TurnLatencyTracker clear error: {e}")
