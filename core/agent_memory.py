"""
Agent Memory — persistent cross-session SQLite store for discovered symbols,
file locations, and user preferences.

Usage:
    from core.agent_memory import AgentMemory
    mem = AgentMemory(workspace_root="C:/projem")
    mem.remember(file="auth.py", symbol="authenticate_user",
                 description="Login validation at line 15")
    results = mem.recall("authenticate")
    # -> [AgentMemoryRecord(...)]

Scoped per workspace_root so different projects do not collide.
"""

from __future__ import annotations

import logging
import os
import sqlite3
import threading
import time
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True, slots=True)
class AgentMemoryRecord:
    """A single remembered discovery."""
    file_path: str
    symbol: str
    description: str
    line: int = 0
    created_at: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "file_path": self.file_path,
            "symbol": self.symbol,
            "description": self.description,
            "line": self.line,
            "created_at": self.created_at,
        }


class AgentMemory:
    """SQLite-backed persistent memory scoped by workspace root."""

    _DB_NAME = ".vato_index/agent_memory.db"
    _TABLE = "discoveries"

    def __init__(self, workspace_root: str) -> None:
        self.workspace_root = os.path.normpath(workspace_root)
        self._db_path = os.path.join(self.workspace_root, self._DB_NAME)
        self._lock = threading.RLock()
        self._ensure_table()

    # ── Write API ───────────────────────────────────────────────────

    def remember(
        self,
        file: str,
        symbol: str,
        description: str = "",
        line: int = 0,
    ) -> None:
        """Store a discovery. Overwrites existing (file, symbol) pair."""
        self._ensure_table()
        with self._lock:
            try:
                conn = sqlite3.connect(self._db_path)
                conn.execute(
                    f"""
                    INSERT INTO {self._TABLE} (file_path, symbol, description, line, created_at)
                    VALUES (?, ?, ?, ?, ?)
                    ON CONFLICT(file_path, symbol) DO UPDATE SET
                        description=excluded.description,
                        line=excluded.line,
                        created_at=excluded.created_at
                    """,
                    (file, symbol, description, line, time.time()),
                )
                conn.commit()
                conn.close()
            except Exception as e:
                logging.debug(f"AgentMemory remember error: {e}")

    def forget(self, file: str, symbol: str) -> None:
        """Remove a specific discovery."""
        with self._lock:
            try:
                conn = sqlite3.connect(self._db_path)
                conn.execute(
                    f"DELETE FROM {self._TABLE} WHERE file_path=? AND symbol=?",
                    (file, symbol),
                )
                conn.commit()
                conn.close()
            except Exception as e:
                logging.debug(f"AgentMemory forget error: {e}")

    def clear(self) -> None:
        """Clear all memories for this workspace."""
        with self._lock:
            try:
                conn = sqlite3.connect(self._db_path)
                conn.execute(f"DELETE FROM {self._TABLE}")
                conn.commit()
                conn.close()
            except Exception as e:
                logging.debug(f"AgentMemory clear error: {e}")

    # ── Read API ──────────────────────────────────────────────────────

    def recall(self, query: str, limit: int = 5) -> list[AgentMemoryRecord]:
        """Fuzzy recall by symbol name or file path."""
        self._ensure_table()
        q = f"%{query}%"
        with self._lock:
            try:
                conn = sqlite3.connect(self._db_path)
                cursor = conn.execute(
                    f"""
                    SELECT file_path, symbol, description, line, created_at
                    FROM {self._TABLE}
                    WHERE symbol LIKE ? OR file_path LIKE ? OR description LIKE ?
                    ORDER BY created_at DESC
                    LIMIT ?
                    """,
                    (q, q, q, limit),
                )
                rows = cursor.fetchall()
                conn.close()
                return [
                    AgentMemoryRecord(
                        file_path=r[0],
                        symbol=r[1],
                        description=r[2],
                        line=r[3],
                        created_at=r[4],
                    )
                    for r in rows
                ]
            except Exception as e:
                logging.debug(f"AgentMemory recall error: {e}")
                return []

    def get_file_discoveries(self, file_path: str) -> list[AgentMemoryRecord]:
        """Return all remembered symbols for a given file."""
        with self._lock:
            try:
                conn = sqlite3.connect(self._db_path)
                cursor = conn.execute(
                    f"""
                    SELECT file_path, symbol, description, line, created_at
                    FROM {self._TABLE}
                    WHERE file_path = ?
                    ORDER BY line
                    """,
                    (file_path,),
                )
                rows = cursor.fetchall()
                conn.close()
                return [
                    AgentMemoryRecord(
                        file_path=r[0],
                        symbol=r[1],
                        description=r[2],
                        line=r[3],
                        created_at=r[4],
                    )
                    for r in rows
                ]
            except Exception as e:
                logging.debug(f"AgentMemory get_file_discoveries error: {e}")
                return []

    def get_stats(self) -> dict[str, int | str]:
        """Quick stats."""
        with self._lock:
            try:
                conn = sqlite3.connect(self._db_path)
                cursor = conn.execute(f"SELECT COUNT(*) FROM {self._TABLE}")
                count = cursor.fetchone()[0]
                conn.close()
                return {"entries": count, "workspace": self.workspace_root}
            except Exception as e:
                logging.debug(f"AgentMemory stats error: {e}")
                return {"entries": 0, "workspace": self.workspace_root}

    # ── Internal helpers ────────────────────────────────────────────

    def _ensure_table(self) -> None:
        os.makedirs(os.path.dirname(self._db_path), exist_ok=True)
        try:
            conn = sqlite3.connect(self._db_path)
            conn.execute(
                f"""
                CREATE TABLE IF NOT EXISTS {self._TABLE} (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    file_path TEXT NOT NULL,
                    symbol TEXT NOT NULL,
                    description TEXT,
                    line INTEGER DEFAULT 0,
                    created_at REAL DEFAULT 0,
                    UNIQUE(file_path, symbol)
                )
                """
            )
            conn.execute(
                f"CREATE INDEX IF NOT EXISTS idx_symbol ON {self._TABLE}(symbol)"
            )
            conn.execute(
                f"CREATE INDEX IF NOT EXISTS idx_file ON {self._TABLE}(file_path)"
            )
            conn.commit()
            conn.close()
        except Exception as e:
            logging.debug(f"AgentMemory table init error: {e}")
