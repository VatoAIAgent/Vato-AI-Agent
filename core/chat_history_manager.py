"""
ChatHistoryManager — streaming-aware chat message management.

Encapsulates chat message list, automatic pruning, and
streaming chunk merging so that UI and history stay in sync.
"""

import threading
import time
from typing import Any, Dict


class ChatHistoryManager(list):
    """
    A list subclass that manages chat messages with:
    - Automatic pruning when max size exceeded
    - Streaming chunk merging into the last assistant message
    """

    MAX_MESSAGES = 1000
    PRUNE_KEEP = 800

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._lock = threading.RLock()

    def append(self, msg: Dict[str, Any]) -> None:
        """Append a message and prune if needed."""
        with self._lock:
            super().append(msg)
            self._prune_if_needed()

    def _prune_if_needed(self) -> None:
        """Keep only the last PRUNE_KEEP messages if we exceed MAX."""
        with self._lock:
            if len(self) > self.MAX_MESSAGES:
                self[:] = self[-self.PRUNE_KEEP:]

    def append_streaming_chunk(self, text: str, role: str = "assistant") -> None:
        """
        Append a streaming chunk. If the last message has the same role,
        merge the text into it instead of creating a new message.
        """
        with self._lock:
            # Guard: empty chunks must not leak into chat_messages (can create
            # blank assistant entries that break downstream merge logic)
            if not text:
                return
            if self and self[-1].get("role") == role:
                self[-1]["content"] = (self[-1].get("content") or "") + text
            else:
                super().append({
                    "role": role,
                    "content": text,
                    "timestamp": time.time(),
                })

    def get_last_assistant_content(self) -> str:
        """Return the content of the most recent assistant message, or empty."""
        with self._lock:
            for msg in reversed(self):
                if msg.get("role") == "assistant":
                    return msg.get("content", "")
            return ""
