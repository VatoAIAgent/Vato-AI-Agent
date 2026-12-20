"""Session snapshot — persist the agent's full mental state across restarts.

Beyond plain chat history, this captures TurnMemory, DependencyGraph,
ValidationRepairEngine state, TODO lifecycle, and file-change generations
so the model does not "forget" what it did 30 turns ago after a restart.
"""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import Any, Dict, List, Optional

SNAPSHOT_VERSION = 1
SNAPSHOT_FILENAME = "session_snapshot.json"


@dataclass
class SessionSnapshot:
    chat_messages: List[dict] = field(default_factory=list)
    todo_state: Optional[dict] = None
    turn_memory: Optional[dict] = None
    dependency_graph: Optional[dict] = None
    validation_repair_state: Optional[dict] = None
    adaptive_orchestrator: Optional[dict] = None
    file_generation_map: Dict[str, int] = field(default_factory=dict)
    timestamp: str = field(default_factory=lambda: datetime.utcnow().isoformat())
    version: int = SNAPSHOT_VERSION

    def to_json(self) -> str:
        return json.dumps(asdict(self), ensure_ascii=False, indent=2, default=str)

    @classmethod
    def from_json(cls, text: str) -> "SessionSnapshot":
        data = json.loads(text)
        return cls(
            chat_messages=data.get("chat_messages", []),
            todo_state=data.get("todo_state"),
            turn_memory=data.get("turn_memory"),
            dependency_graph=data.get("dependency_graph"),
            validation_repair_state=data.get("validation_repair_state"),
            adaptive_orchestrator=data.get("adaptive_orchestrator"),
            file_generation_map=data.get("file_generation_map", {}),
            timestamp=data.get("timestamp", datetime.utcnow().isoformat()),
            version=data.get("version", SNAPSHOT_VERSION),
        )

    def is_newer_than(self, other_timestamp: str) -> bool:
        try:
            self_dt = datetime.fromisoformat(self.timestamp)
            other_dt = datetime.fromisoformat(other_timestamp)
            return self_dt > other_dt
        except Exception:
            return True


def save_snapshot(
    snapshot_path: str,
    chat_messages: List[dict],
    todo_state: Optional[dict] = None,
    turn_memory: Optional[Any] = None,
    dependency_graph: Optional[Any] = None,
    validation_repair_engine: Optional[Any] = None,
    adaptive_orchestrator: Optional[Any] = None,
    file_generation_map: Optional[Dict[str, int]] = None,
) -> bool:
    """Serialize agent state to snapshot file. Returns True on success."""
    try:
        snapshot = SessionSnapshot(
            chat_messages=list(chat_messages),
            todo_state=todo_state,
            turn_memory=_safe_serialize(turn_memory, "to_dict"),
            dependency_graph=_safe_serialize(dependency_graph, "to_dict"),
            validation_repair_state=_safe_serialize(validation_repair_engine, "to_dict"),
            adaptive_orchestrator=_safe_serialize(adaptive_orchestrator, "to_dict"),
            file_generation_map=dict(file_generation_map or {}),
        )
        os.makedirs(os.path.dirname(snapshot_path) or ".", exist_ok=True)
        with open(snapshot_path, "w", encoding="utf-8") as f:
            f.write(snapshot.to_json())
        return True
    except Exception as e:
        import logging
        logging.debug(f"[session_snapshot] save failed: {e}")
        return False


def load_snapshot(snapshot_path: str) -> Optional[SessionSnapshot]:
    """Deserialize agent state from snapshot file. Returns None on failure."""
    try:
        if not os.path.exists(snapshot_path):
            return None
        with open(snapshot_path, encoding="utf-8") as f:
            return SessionSnapshot.from_json(f.read())
    except Exception as e:
        import logging
        logging.debug(f"[session_snapshot] load failed: {e}")
        return None


def _safe_serialize(obj: Any, method_name: str) -> Any:
    """Call obj.method_name() if available, else fallback to __dict__."""
    if obj is None:
        return None
    try:
        method = getattr(obj, method_name, None)
        if callable(method):
            result = method()
            if isinstance(result, dict):
                return result
    except Exception:
        pass
    try:
        d = vars(obj)
        if isinstance(d, dict):
            return d
    except Exception:
        pass
    return None
