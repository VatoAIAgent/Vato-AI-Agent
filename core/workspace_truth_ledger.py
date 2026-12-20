"""WorkspaceTruthLedger — single source of truth for workspace state.

Tracks:
- Resolved file paths (smart-path cache from Phase 1)
- AI-visible read timestamps per resolved path
- Terminal command outcomes (executed / blocked / empty-output)
- Cache-replay protection window for context truncation

This module is the Phase 3 foundation for the trio-deadlock architecture.
"""

import time
from typing import Dict, Optional, Set, Tuple


class WorkspaceTruthLedger:
    """Centralized workspace state store shared by validator, terminal block,
    and cache-skip subsystems.
    """

    # Replay protection: how many turns a replay message is shielded
    _DEFAULT_REPLAY_TURN_WINDOW = 5

    def __init__(self) -> None:
        # (workspace_root, normalized_request) -> resolved relative path
        self._smart_path_cache: Dict[Tuple[str, str], Optional[str]] = {}

        # normalized_path -> {"turn_index": int, "timestamp": float}
        self._ai_visible_reads: Dict[str, dict] = {}

        # normalized_command -> {"had_output": bool, "exit_code": Optional[int],
        #                        "timestamp": float, "blocked": bool}
        self._terminal_outcomes: Dict[str, dict] = {}

        # normalized_path -> {"expires_turn": int}
        # Used by context_manager to keep replay-protected messages in window.
        self._replay_protection: Dict[str, int] = {}

    # ── Smart-path cache (migrated from Phase 1) ──
    def get_cached_path(self, workspace_root: str, normalized_request: str) -> Optional[str]:
        return self._smart_path_cache.get((workspace_root, normalized_request))

    def set_cached_path(
        self, workspace_root: str, normalized_request: str, resolved: Optional[str]
    ) -> None:
        self._smart_path_cache[(workspace_root, normalized_request)] = resolved

    # ── AI-visible reads ──
    def record_ai_visible_read(self, path: str, turn_index: int) -> None:
        """Called whenever a file's content is injected into the AI's context."""
        norm = self._norm_path(path)
        self._ai_visible_reads[norm] = {
            "turn_index": turn_index,
            "timestamp": time.time(),
        }

    def last_ai_visible_read_turn(self, path: str) -> int:
        """Return the turn index of the last AI-visible read, or 0 if never."""
        entry = self._ai_visible_reads.get(self._norm_path(path))
        return entry["turn_index"] if entry else 0

    # ── Terminal outcomes (complements Phase 2) ──
    def record_terminal_outcome(
        self,
        command: str,
        *,
        had_output: bool,
        exit_code: Optional[int] = None,
        blocked: bool = False,
    ) -> None:
        """Called after a terminal command is finalized or blocked."""
        norm = self._norm_cmd(command)
        self._terminal_outcomes[norm] = {
            "had_output": had_output,
            "exit_code": exit_code,
            "blocked": blocked,
            "timestamp": time.time(),
        }

    def get_terminal_outcome(self, command: str) -> Optional[dict]:
        return self._terminal_outcomes.get(self._norm_cmd(command))

    # ── Cache-replay protection ──
    def protect_replay(self, path: str, current_turn: int) -> None:
        """Mark a replayed path as truncation-protected for N turns."""
        norm = self._norm_path(path)
        self._replay_protection[norm] = (
            current_turn + self._DEFAULT_REPLAY_TURN_WINDOW
        )

    def is_replay_protected(self, path: str, current_turn: int) -> bool:
        """Check whether a path's replay message is still within the protected window."""
        norm = self._norm_path(path)
        expires = self._replay_protection.get(norm, 0)
        return current_turn <= expires

    def get_protected_paths(self, current_turn: int) -> Set[str]:
        """Return all paths whose replay protection has not yet expired."""
        return {
            path
            for path, expires in self._replay_protection.items()
            if current_turn <= expires
        }

    def was_replayed_in_recent_window(
        self, path: str, current_turn: int, turn_window: int = 5
    ) -> bool:
        """Phase 4 helper: was this path replay-protected within the given window?"""
        norm = self._norm_path(path)
        expires = self._replay_protection.get(norm, 0)
        return (expires - self._DEFAULT_REPLAY_TURN_WINDOW) >= (
            current_turn - turn_window
        )

    # ── House-keeping ──
    def prune(self, current_turn: int) -> None:
        """Drop entries whose protection / read state is no longer relevant."""
        # Prune expired replay protections (keep 2 turns grace for safety)
        stale_turn = current_turn - self._DEFAULT_REPLAY_TURN_WINDOW - 2
        self._replay_protection = {
            k: v for k, v in self._replay_protection.items() if v > stale_turn
        }

    # ── Helpers ──
    @staticmethod
    def _norm_path(path: str) -> str:
        return str(path or "").strip().replace("\\", "/").lower().lstrip("/")

    @staticmethod
    def _norm_cmd(cmd: str) -> str:
        return " ".join(str(cmd or "").split()).lower().strip()
