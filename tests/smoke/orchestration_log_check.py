from __future__ import annotations

import argparse
import re
from dataclasses import dataclass
from pathlib import Path
from typing import TypedDict


@dataclass(frozen=True)
class Signal:
    key: str
    pattern: str
    description: str


class SignalData(TypedDict):
    signal: Signal
    count: int
    matches: list[str]


SIGNALS = [
    Signal("intent_create", r"Detected intent: create", "Create intent detected"),
    Signal("ai_response_started", r"AI response started", "Model started responding"),
    Signal("atomic_execution_started", r"_execute_atomic_file_operations START", "Atomic orchestration execution started"),
    Signal("placeholder_followup", r"GAP 4:", "Placeholder continuation followup triggered"),
    Signal("blocked_placeholder_read", r"READ_FILE blocked during placeholder continuation", "Execution-level placeholder READ_FILE block triggered"),
    Signal("completion_gate_blocked", r"Ignoring ALL_TASKS_COMPLETED because blockers remain", "Shared completion gate blocked premature finish"),
    Signal("tasktracker_completion_ignored", r"TaskTracker completion ignored; placeholders remain", "TaskTracker all-completed callback was rejected by shared gate"),
    Signal("gap4_circuit_breaker", r"Gap4 giving up after \d+ consecutive blank turns", "Gap4 circuit breaker stopped an empty-loop continuation"),
    Signal("gap4_continuation_error", r"Gap 4 continuation error:", "Gap4 continuation raised an exception"),
    Signal("path_traversal_blocked", r"Path traversal blocked", "Security path traversal block triggered"),
    Signal("task_completion_processing_error", r"Error processing task completions", "Task completion processing raised an error"),
    Signal("raw_script_warning", r"Potential prompt injection detected: raw script tag in prompt", "Raw script tag sanitizer warning occurred"),
    Signal("write_file_blocked", r"WRITE_FILE engellendi|WRITE_FILE blocked", "Write validation block triggered"),
    Signal("gap4_placeholder_skip", r"Gap4 mode - search placeholder uyumlu değil, skipping", "Gap4 placeholder guard skipped invalid search/replace"),
    Signal("all_tasks_completed", r"ALL TASKS COMPLETED|Found ALL_TASKS_COMPLETED|TaskTracker: completion accepted", "Completion success signal observed"),
    # New prompt-protocol signals
    Signal("search_replace_success", r"File updated \(SR\):", "SEARCH_REPLACE succeeded"),
    Signal("search_replace_miss", r"search text not found", "SEARCH_REPLACE anchor missed"),
    Signal("preflight_hint", r"\[preflight\] SEARCH_REPLACE anchor missing", "Pre-flight anchor hint injected"),
    Signal("ptve_intervention", r"\[ptve\] Score=\d+, proactive hint injected", "PTVE proactive hint injected"),
    Signal("anchor_recovery", r"Anchor recovery: scheduling", "Anchor miss recovery triggered"),
    Signal("memory_bridge_reread", r"Memory bridge: re-reading", "Continuation re-read of previously written file"),
    Signal("strategic_pause", r"Strategic pause detected", "Model signaled continuation in next turn"),
    Signal("proactive_expansion", r"Proactive expansion: created", "Model created unrequested companion file"),
    Signal("debug_hypothesis", r"Debug hypothesis: formed", "Model formulated a debug hypothesis"),
    Signal("defensive_guard", r"Defensive guard: added", "Model added input-validation guards"),
]

PROFILE_RULES = {
    "website_builder_manual": {
        "required": {
            "intent_create": 1,
            "ai_response_started": 1,
            "atomic_execution_started": 1,
        },
        "forbidden": {
            "gap4_circuit_breaker": 0,
            "gap4_continuation_error": 0,
            "path_traversal_blocked": 0,
            "task_completion_processing_error": 0,
        },
        "warnings": {
            "blocked_placeholder_read": "Model attempted a blocked READ_FILE during placeholder continuation.",
            "completion_gate_blocked": "Completion was attempted before blockers cleared.",
            "tasktracker_completion_ignored": "TaskTracker completion callback fired before placeholders were cleared.",
            "raw_script_warning": "Sanitizer still emitted raw script tag warnings during this window.",
        },
    }
    ,
    "social_web_js_selector_block": {
        "required": {
            "write_file_blocked": 1,
            "gap4_placeholder_skip": 1,
            "placeholder_followup": 1,
        },
        "forbidden": {
            "gap4_circuit_breaker": 0,
            "gap4_continuation_error": 0,
            "task_completion_processing_error": 0,
        },
        "warnings": {
            "completion_gate_blocked": "Completion gate blocked a premature finalize attempt.",
            "tasktracker_completion_ignored": "TaskTracker completion callback was ignored due to remaining blockers.",
        },
    },
    # New prompt-protocol smoke profiles
    "anchor_engineering_stress": {
        "required": {
            "ai_response_started": 1,
            "search_replace_success": 1,
        },
        "forbidden": {
            "search_replace_miss": 2,  # More than 1 miss without recovery = regression
            "gap4_circuit_breaker": 0,
        },
        "warnings": {
            "search_replace_miss": "Anchor missed once is OK if recovery follows; more than 1 means anchor engineering failed.",
        },
    },
    "memory_bridge_continuation": {
        "required": {
            "ai_response_started": 2,  # At least 2 turns
            "memory_bridge_reread": 1,
        },
        "forbidden": {
            "gap4_circuit_breaker": 0,
            "task_completion_processing_error": 0,
        },
        "warnings": {},
    },
    "proactive_intent_expansion": {
        "required": {
            "ai_response_started": 1,
            "write_file_blocked": 0,  # Must not be blocked
        },
        "forbidden": {
            "path_traversal_blocked": 0,
        },
        "warnings": {
            "proactive_expansion": "Model created files beyond explicit request. Verify they were unambiguous and low-risk.",
        },
    },
    "debug_hypothesis_driven": {
        "required": {
            "ai_response_started": 1,
        },
        "forbidden": {
            "gap4_circuit_breaker": 0,
            "task_completion_processing_error": 0,
        },
        "warnings": {
            "debug_hypothesis": "Model should form a hypothesis before fixing. If count is 0, the debug protocol may have been skipped.",
        },
    },
    "defensive_programming_edge_case": {
        "required": {
            "ai_response_started": 1,
        },
        "forbidden": {
            "path_traversal_blocked": 0,
            "task_completion_processing_error": 0,
        },
        "warnings": {
            "defensive_guard": "If count is 0, model may have skipped input-validation guards.",
        },
    },
    "strategic_pause_budget": {
        "required": {
            "ai_response_started": 2,  # Should span at least 2 turns
            "all_tasks_completed": 1,
        },
        "forbidden": {
            "gap4_circuit_breaker": 0,
            "task_completion_processing_error": 0,
        },
        "warnings": {
            "strategic_pause": "If count is 0, model may have truncated mid-task without announcing continuation.",
        },
    },
}


def parse_args() -> argparse.Namespace:
    repo_root = Path(__file__).resolve().parents[2]
    default_log = repo_root / "logs" / "app.log"
    parser = argparse.ArgumentParser(description="Check orchestration smoke signals in app.log")
    parser.add_argument("--log", default=str(default_log), help="Path to log file")
    parser.add_argument("--tail-lines", type=int, default=400, help="Only analyze the last N lines of the log")
    parser.add_argument("--profile", default="website_builder_manual", choices=sorted(PROFILE_RULES.keys()), help="Validation profile")
    parser.add_argument("--summary-only", action="store_true", help="Print signal summary without enforcing the selected profile")
    parser.add_argument("--show-matches", action="store_true", help="Print matching lines for failing/warning signals")
    return parser.parse_args()


def read_log_lines(log_path: Path, tail_lines: int) -> list[str]:
    text = log_path.read_text(encoding="utf-8", errors="replace")
    lines = text.splitlines()
    if tail_lines > 0:
        return lines[-tail_lines:]
    return lines


def collect_signal_data(lines: list[str]) -> dict[str, SignalData]:
    data: dict[str, SignalData] = {}
    for signal in SIGNALS:
        matches = [line for line in lines if re.search(signal.pattern, line)]
        data[signal.key] = {
            "signal": signal,
            "count": len(matches),
            "matches": matches,
        }
    return data


def print_summary(signal_data: dict[str, SignalData], profile: str) -> None:
    print(f"Profile: {profile}")
    print("Signal summary:")
    for signal in SIGNALS:
        count = int(signal_data[signal.key]["count"])
        print(f"- {signal.key}: {count} | {signal.description}")


def evaluate_profile(signal_data: dict[str, SignalData], profile: str, show_matches: bool) -> int:
    rules = PROFILE_RULES[profile]
    failures: list[str] = []
    warnings: list[str] = []

    for key, minimum in rules.get("required", {}).items():
        count = int(signal_data[key]["count"])
        if count < minimum:
            failures.append(f"Missing required signal '{key}' (expected >= {minimum}, got {count})")

    for key, maximum in rules.get("forbidden", {}).items():
        count = int(signal_data[key]["count"])
        if count > maximum:
            failures.append(f"Forbidden signal '{key}' occurred {count} time(s)")

    for key, warning_text in rules.get("warnings", {}).items():
        count = int(signal_data[key]["count"])
        if count > 0:
            warnings.append(f"{warning_text} Count={count}")

    if warnings:
        print("Warnings:")
        for item in warnings:
            print(f"- {item}")

    if failures:
        print("Failures:")
        for item in failures:
            print(f"- {item}")
        if show_matches:
            print("Relevant log lines:")
            for key in list(rules.get("forbidden", {}).keys()) + list(rules.get("required", {}).keys()) + list(rules.get("warnings", {}).keys()):
                matches = signal_data[key]["matches"]
                if not matches:
                    continue
                print(f"[{key}]")
                for line in matches:
                    print(line)
        return 1

    print("Result: PASS")
    return 0


def main() -> int:
    args = parse_args()
    log_path = Path(args.log)
    if not log_path.exists():
        print(f"Log file not found: {log_path}")
        return 2

    lines = read_log_lines(log_path, args.tail_lines)
    signal_data = collect_signal_data(lines)
    print_summary(signal_data, args.profile)

    if args.summary_only:
        return 0
    return evaluate_profile(signal_data, args.profile, args.show_matches)


if __name__ == "__main__":
    raise SystemExit(main())
