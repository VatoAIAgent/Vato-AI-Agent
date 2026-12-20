"""Session memory — compact, lossless action log that survives context trimming."""

from __future__ import annotations

import re
import threading
import time
from typing import Any


class SessionMemory:
    """Collects actions from tool-output messages and produces a dense summary.

    The summary is injected back into the context as a system message so the
    AI never loses track of what has already been done, even when the
    original verbose tool outputs are trimmed away.
    """

    def __init__(self, max_entries: int = 1000):
        self.entries: list[dict[str, Any]] = []
        self.max_entries = max_entries
        self._lock = threading.RLock()

    def add(self, action_type: str, target: str = "", status: str = "", note: str = "") -> None:
        entry = {
            "type": str(action_type),
            "target": str(target)[:200],
            "status": str(status)[:200],
            "note": str(note)[:400],
            "timestamp": time.time(),
        }
        with self._lock:
            # Skip exact duplicate of the most recent entry (common when the same
            # message batch is re-ingested across continuation turns).
            if self.entries and self.entries[-1] == entry:
                return
            self.entries.append(entry)
            if len(self.entries) > self.max_entries:
                self.entries = self.entries[-self.max_entries:]

    def clear(self) -> None:
        with self._lock:
            self.entries.clear()

    @staticmethod
    def _extract_from_messages(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Best-effort parse of chat message list for action entries."""
        entries: list[dict[str, Any]] = []
        for msg in messages:
            content = str((msg or {}).get("content", "") or "")
            if not content:
                continue

            # Skip AI-generated echoes of system tags.
            # Real TERMINAL_RESULT system messages carry a [status] block;
            # prompt examples and echo text do not, so we skip anything that
            # lacks it.
            if (msg or {}).get("role") == "assistant":
                continue

            # WRITE_FILE
            for m in re.finditer(r"✅\s*Written:\s*([^\n]+)", content):
                entries.append({"type": "WRITE_FILE", "target": m.group(1).strip()})

            # READ_FILE_RESULT
            for m in re.finditer(r"\[READ_FILE_RESULT\]\s*([^\n`]+)", content):
                label = m.group(1).strip()
                # Strip trailing :N-M line-range suffix only; preserve Windows drive-letter paths
                path = re.sub(r":\d+-\d+$", "", label)
                range_m = re.search(r"\[Requested lines (\d+)-(\d+) of \d+\]", content)
                note = f"lines {range_m.group(1)}-{range_m.group(2)}" if range_m else "full file"
                entries.append({"type": "READ_FILE", "target": path, "note": note})

            # FILE_NOT_FOUND / SKIPPED
            for m in re.finditer(r"\[(?:FILE_NOT_FOUND|SKIPPED:[^\]]+)\]\s*([^\n]+)", content):
                entries.append({"type": "FAILED_READ", "target": m.group(1).strip()})

            # SEARCH_REPLACE_RESULT
            for m in re.finditer(r"\[SEARCH_REPLACE_RESULT\]\s*([^\n]+)", content):
                entries.append({"type": "SEARCH_REPLACE", "target": m.group(1).strip()})

            # TERMINAL_RESULT — capture the command line / description after the tag.
            # Only accept messages that carry a [status] block (real tool output);
            # prompt examples and instruction text lack it and must be ignored.
            if "[status]" in content:
                for m in re.finditer(r"\[TERMINAL_RESULT\]\s*(.+?)(?=\n\[status\]|\n```|\Z)", content, re.DOTALL):
                    target = m.group(1).strip().replace('\n', ' ')[:200]
                    entries.append({"type": "TERMINAL", "target": target})

            # SYSTEM TOOL FAILURE
            for m in re.finditer(r"\[SYSTEM TOOL FAILURE\](.+?)(?=\[|$)", content, re.DOTALL):
                entries.append({"type": "ERROR", "note": m.group(1).strip()[:200]})

            # TASK_COMPLETED
            for m in re.finditer(r"TASK_COMPLETED\s*#?(\d+)", content):
                entries.append({"type": "TASK_DONE", "target": f"#{m.group(1)}"})

        return entries

    def ingest_messages(self, messages: list[dict[str, Any]]) -> None:
        """Parse a batch of messages and append discovered actions."""
        _extracted = self._extract_from_messages(messages)
        with self._lock:
            for entry in _extracted:
                self.add(
                    entry.get("type", ""),
                    entry.get("target", ""),
                    note=entry.get("note", ""),
                )

    def get_summary(self, max_chars: int = 3000) -> str:
        """Dense, human-readable summary suitable for an AI context message."""
        with self._lock:
            entries = list(self.entries)
        if not entries:
            return ""

        written: set[str] = set()
        read: dict[str, str] = {}
        failed: set[str] = set()
        searched: int = 0
        terminals: list[str] = []
        errors: list[str] = []
        tasks_done: int = 0

        for entry in entries:
            typ = entry.get("type", "")
            tgt = entry.get("target", "")
            if typ == "WRITE_FILE":
                written.add(tgt)
            elif typ == "READ_FILE":
                read.setdefault(tgt, entry.get("note", "full file"))
            elif typ == "FAILED_READ":
                failed.add(tgt)
            elif typ == "SEARCH_REPLACE":
                searched += 1
            elif typ == "TERMINAL":
                terminals.append(tgt)
            elif typ == "ERROR":
                note = entry.get("note", "")
                if note and note not in errors:
                    errors.append(note)
            elif typ == "TASK_DONE":
                tasks_done += 1

        parts: list[str] = []
        if written:
            parts.append(f"- Files written: {', '.join(sorted(written))}")
        if read:
            # Limit to the most recent 5 read files to prevent memory bloat in long sessions
            _recent_reads = dict(list(sorted(read.items()))[-5:])
            read_items = [f"{p} ({r})" for p, r in _recent_reads.items()]
            read_summary = ", ".join(read_items)
            if len(read_summary) > 400:
                read_summary = ", ".join(list(_recent_reads.keys())[:5]) + ", ..."
            parts.append(f"- Files read: {read_summary}")
        if searched:
            parts.append(f"- Search/replace edits: {searched}")
        if terminals:
            t_summary = ", ".join(terminals[:6])
            if len(terminals) > 6:
                t_summary += ", ..."
            parts.append(f"- Terminal commands: {t_summary}")
        if failed:
            parts.append(f"- Files not found: {', '.join(sorted(failed))}")
        if errors:
            parts.append(f"- Errors: {errors[0]}")
        if tasks_done:
            parts.append(f"- Tasks completed: {tasks_done}")

        if not parts:
            return ""

        header = "[SESSION MEMORY — ALREADY COMPLETED. Skip repeating these actions and focus on remaining tasks.]"
        summary = "\n".join([header] + parts)
        return summary[:max_chars]
