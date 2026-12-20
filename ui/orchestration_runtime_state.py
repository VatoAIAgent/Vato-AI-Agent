from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from ui.completion_turn_state import CompletionTurnState


@dataclass
class TurnRuntimeState:
    verification_generation: int = 0
    verification_status: str = ""
    verification_command: str = ""
    accepted_no_change_task_completions: int = 0
    completion_signal_presync_active: bool = False
    completion_state: CompletionTurnState = field(default_factory=CompletionTurnState)

    def reset_verification(self) -> None:
        self.verification_generation = 0
        self.verification_status = ""
        self.verification_command = ""

    def reset_completion_tracking(self) -> None:
        self.accepted_no_change_task_completions = 0
        self.completion_signal_presync_active = False


@dataclass
class FollowupState:
    is_system: bool = False
    followup_type: str | None = None
    continuation_reason: str = ""
    locked_target_file: str = ""
    carried_read_files: list[str] = field(default_factory=list)
    carried_read_ranges: list[dict[str, Any]] = field(default_factory=list)

    def clear(self) -> None:
        self.is_system = False
        self.followup_type = None
        self.continuation_reason = ""
        self.locked_target_file = ""
        self.carried_read_files = []
        self.carried_read_ranges = []

    def __getitem__(self, key: str) -> Any:
        if key == 'is_system':
            return self.is_system
        if key == 'type':
            return self.followup_type
        if key == 'continuation_reason':
            return self.continuation_reason
        if key == 'locked_target_file':
            return self.locked_target_file
        if key == 'carried_read_files':
            return self.carried_read_files
        if key == 'carried_read_ranges':
            return self.carried_read_ranges
        raise KeyError(key)

    def __setitem__(self, key: str, value: Any) -> None:
        if key == 'is_system':
            self.is_system = bool(value)
            return
        if key == 'type':
            self.followup_type = value
            return
        if key == 'continuation_reason':
            self.continuation_reason = str(value or '')
            return
        if key == 'locked_target_file':
            self.locked_target_file = str(value or '').strip().lower()
            return
        if key == 'carried_read_files':
            self.carried_read_files = list(value or [])
            return
        if key == 'carried_read_ranges':
            self.carried_read_ranges = list(value or [])
            return
        raise KeyError(key)

    def get(self, key: str, default: Any = None) -> Any:
        try:
            return self[key]
        except KeyError:
            return default


@dataclass
class ValidationRepairState:
    repair_attempts: int = 0
    last_issue_signature: str = ""
    last_blocker_count: int = 0
    last_completed_generation: int = 0
    search_replace_failure_counts: dict[str, int] = field(default_factory=dict)
    rewrite_target: str = ""
    repair_combo_key: str = ""
    repair_combo_repeats: int = 0
    read_only_turns: int = 0
    read_files_seen: set[str] = field(default_factory=set)
    last_read_block_reason: str = ""
    read_block_recovery_attempts: int = 0

    def reset(self) -> None:
        self.repair_attempts = 0
        self.last_issue_signature = ""
        self.last_blocker_count = 0
        self.last_completed_generation = 0
        self.search_replace_failure_counts = {}
        self.rewrite_target = ""
        self.repair_combo_key = ""
        self.repair_combo_repeats = 0
        self.read_only_turns = 0
        self.read_files_seen = set()
        self.last_read_block_reason = ""
        self.read_block_recovery_attempts = 0


def sync_followup_state(host: Any, followup_state: FollowupState | None = None) -> FollowupState:
    state = followup_state if isinstance(followup_state, FollowupState) else ensure_followup_state(host)
    host_state = object.__getattribute__(host, '__dict__')
    host_state['_followup_state'] = state
    host_state['_current_is_system_followup'] = state.is_system
    host_state['_current_followup_type'] = state.followup_type
    host_state['_current_continuation_reason'] = state.continuation_reason
    host_state['_followup_locked_target_file'] = state.locked_target_file
    return state


def sync_turn_runtime_state(host: Any, turn_state: TurnRuntimeState | None = None) -> TurnRuntimeState:
    state = turn_state if isinstance(turn_state, TurnRuntimeState) else ensure_turn_runtime_state(host)
    host_state = object.__getattribute__(host, '__dict__')
    host_state['_turn_runtime_state'] = state
    host_state['_last_verification_generation'] = state.verification_generation
    host_state['_last_verification_status'] = state.verification_status
    host_state['_last_verification_command'] = state.verification_command
    host_state['_accepted_no_change_task_completions'] = state.accepted_no_change_task_completions
    host_state['_completion_signal_presync_active'] = state.completion_signal_presync_active
    host_state['_completion_turn_state'] = state.completion_state
    return state


def ensure_turn_runtime_state(host: Any) -> TurnRuntimeState:
    host_state = object.__getattribute__(host, '__dict__')
    existing = host_state.get('_turn_runtime_state')
    raw_completion_state = host_state.get('_completion_turn_state')
    completion_state = raw_completion_state if isinstance(raw_completion_state, CompletionTurnState) else CompletionTurnState()

    if isinstance(existing, TurnRuntimeState):
        if existing.completion_state is not completion_state:
            existing.completion_state = completion_state
            return sync_turn_runtime_state(host, existing)
        return existing

    turn_state = TurnRuntimeState(
        verification_generation=int(host_state.get('_last_verification_generation', 0) or 0),
        verification_status=str(host_state.get('_last_verification_status', '') or ''),
        verification_command=str(host_state.get('_last_verification_command', '') or ''),
        accepted_no_change_task_completions=int(host_state.get('_accepted_no_change_task_completions', 0) or 0),
        completion_signal_presync_active=bool(host_state.get('_completion_signal_presync_active', False)),
        completion_state=completion_state,
    )
    return sync_turn_runtime_state(host, turn_state)


def reset_turn_runtime_state(host: Any, *, reset_completion: bool = False) -> TurnRuntimeState:
    turn_state = ensure_turn_runtime_state(host)
    # Verification state intentionally survives across turns so that
    # pending verification results can gate task completions in later turns.
    # It is reset only when file changes happen (generation bump) or
    # on explicit full-session reset.
    turn_state.reset_completion_tracking()
    if reset_completion:
        turn_state.completion_state.reset_for_new_user_turn()
    return sync_turn_runtime_state(host, turn_state)


def reset_turn_completion_tracking(host: Any) -> TurnRuntimeState:
    turn_state = ensure_turn_runtime_state(host)
    turn_state.reset_completion_tracking()
    return sync_turn_runtime_state(host, turn_state)


def add_accepted_no_change_task_completions(host: Any, amount: int) -> int:
    turn_state = ensure_turn_runtime_state(host)
    turn_state.accepted_no_change_task_completions = max(
        0,
        int(turn_state.accepted_no_change_task_completions or 0) + int(amount or 0),
    )
    sync_turn_runtime_state(host, turn_state)
    return turn_state.accepted_no_change_task_completions


def set_completion_signal_presync_active(host: Any, active: bool) -> bool:
    turn_state = ensure_turn_runtime_state(host)
    turn_state.completion_signal_presync_active = bool(active)
    sync_turn_runtime_state(host, turn_state)
    return turn_state.completion_signal_presync_active


def set_verification_state(
    host: Any,
    *,
    status: str,
    command: str | None = None,
    generation: int | None = None,
) -> TurnRuntimeState:
    turn_state = ensure_turn_runtime_state(host)
    turn_state.verification_status = str(status or '')
    if command is not None:
        turn_state.verification_command = str(command or '')
    if generation is not None:
        turn_state.verification_generation = int(generation or 0)
    return sync_turn_runtime_state(host, turn_state)


def ensure_followup_state(host: Any) -> FollowupState:
    host_state = object.__getattribute__(host, '__dict__')
    existing = host_state.get('_followup_state')
    if isinstance(existing, FollowupState):
        return existing

    if isinstance(existing, dict):
        followup_state = FollowupState(
            is_system=bool(existing.get('is_system', False)),
            followup_type=existing.get('type'),
            continuation_reason=str(existing.get('continuation_reason', '') or ''),
            locked_target_file=str(existing.get('locked_target_file', '') or '').strip().lower(),
            carried_read_files=[
                str(path)
                for path in (existing.get('carried_read_files', []) or [])
                if str(path or '').strip()
            ],
            carried_read_ranges=[
                dict(entry)
                for entry in (existing.get('carried_read_ranges', []) or [])
                if isinstance(entry, dict)
            ],
        )
    else:
        followup_state = FollowupState(
            is_system=bool(host_state.get('_current_is_system_followup', False)),
            followup_type=host_state.get('_current_followup_type'),
            continuation_reason=str(host_state.get('_current_continuation_reason', '') or ''),
            locked_target_file=str(host_state.get('_followup_locked_target_file', '') or '').strip().lower(),
        )

    return sync_followup_state(host, followup_state)


def sync_validation_repair_state(
    host: Any,
    validation_state: ValidationRepairState | None = None,
) -> ValidationRepairState:
    state = validation_state if isinstance(validation_state, ValidationRepairState) else ensure_validation_repair_state(host)
    host_state = object.__getattribute__(host, '__dict__')
    host_state['_validation_repair_state'] = state
    host_state['_validation_repair_attempts'] = state.repair_attempts
    host_state['_last_validation_issue_signature'] = state.last_issue_signature
    host_state['_last_validation_blocker_count'] = state.last_blocker_count
    host_state['_last_validation_completed_generation'] = state.last_completed_generation
    host_state['_validation_sr_failure_counts'] = dict(state.search_replace_failure_counts)
    host_state['_last_validation_rewrite_target'] = state.rewrite_target
    host_state['_last_validation_repair_combo'] = state.repair_combo_key
    host_state['_validation_repair_combo_repeats'] = state.repair_combo_repeats
    host_state['_validation_read_only_turns'] = state.read_only_turns
    host_state['_validation_read_files_seen'] = set(state.read_files_seen)
    host_state['_last_validation_read_block_reason'] = state.last_read_block_reason
    host_state['_validation_read_block_recovery_attempts'] = state.read_block_recovery_attempts
    return state


def ensure_validation_repair_state(host: Any) -> ValidationRepairState:
    host_state = object.__getattribute__(host, '__dict__')
    existing = host_state.get('_validation_repair_state')
    if isinstance(existing, ValidationRepairState):
        return existing

    validation_state = ValidationRepairState(
        repair_attempts=int(host_state.get('_validation_repair_attempts', 0) or 0),
        last_issue_signature=str(host_state.get('_last_validation_issue_signature', '') or ''),
        last_blocker_count=int(host_state.get('_last_validation_blocker_count', 0) or 0),
        last_completed_generation=int(host_state.get('_last_validation_completed_generation', 0) or 0),
        search_replace_failure_counts=dict(host_state.get('_validation_sr_failure_counts', {}) or {}),
        rewrite_target=str(host_state.get('_last_validation_rewrite_target', '') or '').strip().lower(),
        repair_combo_key=str(host_state.get('_last_validation_repair_combo', '') or ''),
        repair_combo_repeats=int(host_state.get('_validation_repair_combo_repeats', 0) or 0),
        read_only_turns=int(host_state.get('_validation_read_only_turns', 0) or 0),
        read_files_seen={
            str(path)
            for path in (host_state.get('_validation_read_files_seen', set()) or set())
            if str(path or '').strip()
        },
        last_read_block_reason=str(host_state.get('_last_validation_read_block_reason', '') or ''),
        read_block_recovery_attempts=int(host_state.get('_validation_read_block_recovery_attempts', 0) or 0),
    )
    return sync_validation_repair_state(host, validation_state)


def reset_validation_repair_state(host: Any, completed_generation: int = 0) -> ValidationRepairState:
    validation_state = ensure_validation_repair_state(host)
    validation_state.reset()
    validation_state.last_completed_generation = int(completed_generation or 0)
    return sync_validation_repair_state(host, validation_state)


def reset_validation_read_state(
    host: Any,
    *,
    block_reason: str = "",
    keep_recovery_attempts: bool = False,
) -> ValidationRepairState:
    validation_state = ensure_validation_repair_state(host)
    validation_state.read_only_turns = 0
    validation_state.read_files_seen = set()
    validation_state.last_read_block_reason = str(block_reason or '')
    if not keep_recovery_attempts:
        validation_state.read_block_recovery_attempts = 0
    return sync_validation_repair_state(host, validation_state)


def set_validation_read_block_reason(host: Any, reason: str) -> str:
    validation_state = ensure_validation_repair_state(host)
    validation_state.last_read_block_reason = str(reason or '')
    sync_validation_repair_state(host, validation_state)
    return validation_state.last_read_block_reason


def increment_validation_read_only_turns(host: Any) -> int:
    validation_state = ensure_validation_repair_state(host)
    validation_state.read_only_turns = int(validation_state.read_only_turns or 0) + 1
    sync_validation_repair_state(host, validation_state)
    return validation_state.read_only_turns


def increment_validation_read_block_recovery_attempts(host: Any) -> int:
    validation_state = ensure_validation_repair_state(host)
    validation_state.read_block_recovery_attempts = int(validation_state.read_block_recovery_attempts or 0) + 1
    sync_validation_repair_state(host, validation_state)
    return validation_state.read_block_recovery_attempts


def set_validation_rewrite_target(host: Any, file_path: str) -> str:
    normalized = str(file_path or '').strip().lower()
    validation_state = ensure_validation_repair_state(host)
    validation_state.rewrite_target = normalized
    sync_validation_repair_state(host, validation_state)
    return normalized
