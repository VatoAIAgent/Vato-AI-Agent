"""Task lifecycle state machine for deterministic orchestration.

Provides explicit phase tracking per TODO task so the system -- not the
model -- knows whether a task has genuinely advanced.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from enum import Enum, auto
from typing import Any, Set


class TaskPhase(Enum):
    """Finite-state lifecycle for a single TODO task."""

    PENDING = auto()
    READ_REQUIRED = auto()
    CONTENT_SEEN = auto()
    ACTION_REQUIRED = auto()
    ACTION_DONE = auto()
    VERIFICATION_REQUIRED = auto()
    VERIFIED = auto()
    COMPLETED = auto()
    FAILED = auto()          # terminal: max retry exceeded
    BLOCKED = auto()         # intent policy or safety gate


@dataclass
class TaskLifecycle:
    """Mutable state attached to every task in a TODO list."""

    phase: TaskPhase = TaskPhase.PENDING
    required_reads: Set[str] = field(default_factory=set)
    reads_done: Set[str] = field(default_factory=set)
    required_tool: str = ""          # READ_FILE | SEARCH_REPLACE | WRITE_FILE | TERMINAL
    verification_command: str = ""
    verification_status: str = ""    # pending | running | passed | failed | timeout
    attempts: int = 0               # retry counter for this task
    max_attempts: int = 3
    _has_seen_mutation: bool = False  # Phase 2 guard: set when a real SEARCH_REPLACE/WRITE_FILE succeeds

    # ------------------------------------------------------------------
    # Convenience helpers
    # ------------------------------------------------------------------

    def can_complete(self) -> bool:
        """Return True if all objective preconditions are met."""
        if self.phase in (TaskPhase.COMPLETED, TaskPhase.FAILED, TaskPhase.BLOCKED):
            return True
        if self.phase == TaskPhase.READ_REQUIRED and self.required_reads and not self.reads_done.issuperset(self.required_reads):
            return False
        if self.phase == TaskPhase.VERIFICATION_REQUIRED and self.verification_status not in ("passed", ""):
            return False
        if self.phase == TaskPhase.ACTION_REQUIRED:
            return False
        return True

    def transition_to(self, new_phase: TaskPhase) -> None:
        """Advance the phase, with idempotency for terminal states."""
        if self.phase in (TaskPhase.COMPLETED, TaskPhase.FAILED, TaskPhase.BLOCKED):
            return
        self.phase = new_phase

    def mark_read_done(self, file_path: str) -> bool:
        """Record a successful read. Return True if the read satisfied a required read."""
        import os as _os
        normalized = str(file_path or "").strip().lower()
        basename = _os.path.basename(normalized)
        if normalized:
            self.reads_done.add(normalized)
        if basename and basename != normalized:
            self.reads_done.add(basename)
        if self.phase == TaskPhase.READ_REQUIRED and self.required_reads.issubset(self.reads_done):
            self.phase = TaskPhase.CONTENT_SEEN
            return True
        return False

    def mark_action_done(self) -> None:
        """Record that an edit/create operation succeeded."""
        self._has_seen_mutation = True
        if self.phase == TaskPhase.ACTION_REQUIRED:
            self.phase = TaskPhase.ACTION_DONE

    def mark_verification_result(self, status: str) -> None:
        """Record terminal/verification result."""
        self.verification_status = str(status or "").strip().lower()
        if self.verification_status == "passed":
            if self.phase == TaskPhase.VERIFICATION_REQUIRED:
                self.phase = TaskPhase.VERIFIED
        elif self.verification_status == "failed":
            self.attempts += 1
            if self.attempts >= self.max_attempts:
                self.phase = TaskPhase.FAILED

    def mark_completed(self) -> bool:
        """Try to complete. Return True if allowed."""
        if self.can_complete():
            self.phase = TaskPhase.COMPLETED
            return True
        return False

    def to_dict(self) -> dict[str, Any]:
        """Serialize for JSON persistence."""
        return {
            "phase": self.phase.name,
            "required_reads": sorted(self.required_reads),
            "reads_done": sorted(self.reads_done),
            "required_tool": self.required_tool,
            "verification_command": self.verification_command,
            "verification_status": self.verification_status,
            "attempts": self.attempts,
            "max_attempts": self.max_attempts,
            "_has_seen_mutation": self._has_seen_mutation,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> TaskLifecycle:
        """Deserialize from JSON."""
        lifecycle = cls()
        phase_name = str(data.get("phase", "PENDING")).upper()
        try:
            lifecycle.phase = TaskPhase[phase_name]
        except KeyError:
            lifecycle.phase = TaskPhase.PENDING
        lifecycle.required_reads = set(data.get("required_reads", []) or [])
        lifecycle.reads_done = set(data.get("reads_done", []) or [])
        lifecycle.required_tool = str(data.get("required_tool", "") or "")
        lifecycle.verification_command = str(data.get("verification_command", "") or "")
        lifecycle.verification_status = str(data.get("verification_status", "") or "")
        lifecycle.attempts = int(data.get("attempts", 0) or 0)
        lifecycle.max_attempts = int(data.get("max_attempts", 3) or 3)
        lifecycle._has_seen_mutation = bool(data.get("_has_seen_mutation", False))
        return lifecycle


# ------------------------------------------------------------------------------
# Standalone helpers for the orchestration layer
# ------------------------------------------------------------------------------

def lifecycle_from_task_text(task_text: str) -> TaskLifecycle:
    """Infer an initial lifecycle from natural-language task description.

    Uses the existing i18n keyword registry so detection is language-aware.
    """
    from core.i18n_task_keywords import detect_task_language, task_text_matches_category

    text = str(task_text or "").strip().lower()
    lifecycle = TaskLifecycle()
    if not text:
        return lifecycle

    # Fold Turkish diacritics for matching
    folded = text.translate(
        str.maketrans({
            "ç": "c", "Ç": "c",
            "ğ": "g", "Ğ": "g",
            "ı": "i", "İ": "i",
            "ö": "o", "Ö": "o",
            "ş": "s", "Ş": "s",
            "ü": "u", "Ü": "u",
        })
    )

    lang = detect_task_language(folded)

    has_read = task_text_matches_category(folded, lang, "read")
    has_verify = task_text_matches_category(folded, lang, "verify")
    has_edit = task_text_matches_category(folded, lang, "edit")
    has_create = task_text_matches_category(folded, lang, "create")
    has_terminal = task_text_matches_category(folded, lang, "terminal")

    # Meta-task detection: rule-enforcement / policy / constraint tasks that
    # do not target a specific file should NOT block completion with ACTION_REQUIRED.
    # Keywords are intentionally multi-word and specific to avoid false positives
    # on normal edit tasks (e.g., "only fix this bug" must NOT match).
    _meta_task_keywords = [
        "enforce rule", "enforce policy", "enforce no", "enforce the",
        "rule enforcement", "policy enforcement",
        "only new files allowed", "only new file allowed",
        "only write new files", "only create new files",
        "do not write", "never write", "no-write", "no write",
        "no-json", "no json write", "no json",
        "json write yasak", "json yazılamaz",
        "hiçbir json dosyası yazılamaz", "hiçbir dosya yazılamaz",
        "yasak", "kural", "sadece yeni dosya", "sadece yeni dosyalar",
        "yalnızca yeni dosya", "yalnızca yeni dosyalar",
        "sadece dosya oluştur", "yalnızca dosya oluştur",
        "restrict to", "constraint: no",
    ]
    _fold = str.maketrans({
        "ç": "c", "Ç": "c",
        "ğ": "g", "Ğ": "g",
        "ı": "i", "İ": "i",
        "ö": "o", "Ö": "o",
        "ş": "s", "Ş": "s",
        "ü": "u", "Ü": "u",
    })
    is_meta_task = any(kw.translate(_fold) in folded for kw in _meta_task_keywords)
    # If a concrete file target is present, it is likely a real file task
    # despite containing a meta-keyword (e.g., "enforce rule in config.json").
    has_file_target = bool(
        re.search(
            r'\b\w+\.\w{1,6}\b|\b(?:Makefile|Dockerfile|README|\.gitignore|\.env)\b',
            text,
            re.IGNORECASE,
        )
    )
    # P1: create/generate/edit/update/modify/set + explicit file path strongly
    # overrides meta-task classification so concrete file tasks are never misclassified.
    _has_concrete_action_verb = (
        has_create
        or has_edit
        or "generate" in folded
        or "update" in folded
        or "modify" in folded
        or "set" in folded
    )
    has_explicit_file_target = _has_concrete_action_verb and bool(
        re.search(
            r'\b\w+\.(?:json|md|py|txt|yml|yaml|toml|ini|cfg|bat|sh|ps1|js|ts|html|css|csv|xml|sql|log)\b',
            text,
            re.IGNORECASE,
        )
    )
    if has_explicit_file_target:
        is_meta_task = False

    # Phase 6A: action-verb override — concrete edit/create verbs win over meta classification
    if is_meta_task and not has_file_target and not has_edit and not has_create:
        lifecycle.phase = TaskPhase.PENDING
        return lifecycle

    # Structural fallback: tasks with no file target AND no concrete action
    # verb are almost certainly meta-tasks, even without meta keywords.
    has_any_concrete_action = has_read or has_verify or has_edit or has_create or has_terminal
    if not has_file_target and not has_any_concrete_action:
        lifecycle.phase = TaskPhase.PENDING
        return lifecycle

    # Determine required tool
    if has_read or (has_verify and not has_edit and not has_create):
        lifecycle.required_tool = "READ_FILE"
    elif has_terminal:
        lifecycle.required_tool = "TERMINAL"
    elif has_create:
        lifecycle.required_tool = "WRITE_FILE"
    elif has_edit:
        lifecycle.required_tool = "SEARCH_REPLACE"

    # Determine initial phase
    if has_read or (has_verify and not has_edit and not has_create):
        lifecycle.phase = TaskPhase.READ_REQUIRED
    elif has_edit or has_create:
        lifecycle.phase = TaskPhase.ACTION_REQUIRED
    elif has_terminal:
        lifecycle.phase = TaskPhase.VERIFICATION_REQUIRED
    else:
        lifecycle.phase = TaskPhase.PENDING

    return lifecycle
