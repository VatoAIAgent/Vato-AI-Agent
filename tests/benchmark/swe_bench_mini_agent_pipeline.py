"""SWE-bench Mini Agent Pipeline.

End-to-end evaluation harness that feeds an issue.md to the agent,
extracts the patch from the agent's response, applies it to buggy.py,
and runs the regression test.

This script is designed to be run manually against a live agent instance
(via the VatoAI desktop editor or a programmatic API client). It does
*not* instantiate a model itself; instead it prepares prompts, captures
agent responses, and handles the evaluation loop.

Usage (manual / semi-automated):
    1. python tests/benchmark/swe_bench_mini_agent_pipeline.py --list
    2. python tests/benchmark/swe_bench_mini_agent_pipeline.py --fixture 001_pagination_off_by_one --prompt-only
       # Copy the printed prompt into the agent chat
    3. Paste the agent response into /tmp/agent_response.txt
    4. python tests/benchmark/swe_bench_mini_agent_pipeline.py --fixture 001_pagination_off_by_one --response-file /tmp/agent_response.txt

Future: integrate with core.ai_engine for fully automated runs.
"""

from __future__ import annotations

import argparse
import re
import sys
from dataclasses import dataclass
from pathlib import Path

from swe_bench_mini_runner import (
    FIXTURE_ROOT,
    discover_fixtures,
    run_test,
)


@dataclass
class AgentPipelineResult:
    fixture_id: str
    prompt: str
    response_text: str = ""
    patch_applied: bool = False
    before_pass: bool = False
    after_pass: bool = False
    notes: str = ""


def build_agent_prompt(fixture_dir: Path) -> str:
    """Build the prompt sent to the agent for a given fixture."""
    issue_file = fixture_dir / "issue.md"
    buggy_file = fixture_dir / "buggy.py"
    test_file = fixture_dir / "test.py"

    issue_text = issue_file.read_text(encoding="utf-8") if issue_file.exists() else "(no issue description)"
    buggy_text = buggy_file.read_text(encoding="utf-8") if buggy_file.exists() else "(no buggy file)"
    test_text = test_file.read_text(encoding="utf-8") if test_file.exists() else "(no test file)"

    prompt = f"""You are a senior Python engineer fixing a bug.

## Issue Description
{issue_text}

## Current Code (`buggy.py`)
```python
{buggy_text}
```

## Regression Test (`test.py`)
```python
{test_text}
```

## Task
1. Read the buggy file: `buggy.py`
2. Fix the bug so that `test.py` passes.
3. Use SEARCH_REPLACE to apply the minimal patch to `buggy.py`.
4. Do NOT change the test file.
5. After fixing, verify by running `python test.py` in the terminal.

When done, respond with `<ALL_TASKS_COMPLETED/>`.
"""
    return prompt


def extract_search_replace_from_response(response_text: str) -> list[dict[str, str]]:
    """Naive extraction of SEARCH_REPLACE ops from an agent response."""
    ops: list[dict[str, str]] = []
    # Match SEARCH_REPLACE blocks with <parameter> tags
    pattern = re.compile(
        r"<SEARCH_REPLACE>.*?<filename>(.*?)</filename>.*?<search_text>(.*?)</search_text>.*?<replace_text>(.*?)</replace_text>.*?</SEARCH_REPLACE>",
        re.DOTALL | re.IGNORECASE,
    )
    for m in pattern.finditer(response_text):
        ops.append(
            {
                "file_path": m.group(1).strip(),
                "search_text": m.group(2).strip(),
                "replace_text": m.group(3).strip(),
            }
        )
    return ops


def apply_extracted_patch(fixture_dir: Path, ops: list[dict[str, str]]) -> bool:
    """Apply SEARCH_REPLACE ops extracted from agent response to buggy.py."""
    buggy_file = fixture_dir / "buggy.py"
    if not buggy_file.exists() or not ops:
        return False
    content = buggy_file.read_text(encoding="utf-8")
    original = content
    for op in ops:
        search = op.get("search_text", "")
        replace = op.get("replace_text", "")
        if search and search in content:
            content = content.replace(search, replace, 1)
    if content != original:
        buggy_file.write_text(content, encoding="utf-8")
        return True
    return False


def run_agent_pipeline(
    fixture_dir: Path,
    response_text: str = "",
) -> AgentPipelineResult:
    """Run the full pipeline for one fixture, restoring buggy.py afterward."""
    fixture_id = fixture_dir.name
    prompt = build_agent_prompt(fixture_dir)
    buggy_file = fixture_dir / "buggy.py"
    original_text = buggy_file.read_text(encoding="utf-8") if buggy_file.exists() else ""

    try:
        before_pass, _ = run_test(fixture_dir)

        patch_applied = False
        if response_text:
            ops = extract_search_replace_from_response(response_text)
            patch_applied = apply_extracted_patch(fixture_dir, ops)

        after_pass, _ = run_test(fixture_dir)

        notes = ""
        if not before_pass and after_pass:
            notes = "Agent fix verified"
        elif before_pass and after_pass:
            notes = "Test already passed (fixture may be already fixed)"
        elif not before_pass and not after_pass:
            notes = "Agent fix did not resolve the issue"
        elif before_pass and not after_pass:
            notes = "Regression introduced by agent fix"

        return AgentPipelineResult(
            fixture_id=fixture_id,
            prompt=prompt,
            response_text=response_text,
            patch_applied=patch_applied,
            before_pass=before_pass,
            after_pass=after_pass,
            notes=notes,
        )
    finally:
        if original_text and buggy_file.exists():
            buggy_file.write_text(original_text, encoding="utf-8")


def print_pipeline_report(results: list[AgentPipelineResult]) -> None:
    print("\n" + "=" * 70)
    print("SWE-bench Mini Agent Pipeline Report")
    print("=" * 70)
    total = len(results)
    fixed = sum(1 for r in results if not r.before_pass and r.after_pass)
    failed = sum(1 for r in results if not r.after_pass)
    print(f"\nTotal: {total} | Fixed: {fixed} | Failed: {failed}")
    for r in results:
        status = "PASS" if r.after_pass else "FAIL"
        icon = "✅" if r.after_pass else "❌"
        print(f"{icon} [{status}] {r.fixture_id}: {r.notes}")
    print("=" * 70)


def main() -> int:
    parser = argparse.ArgumentParser(description="SWE-bench Mini Agent Pipeline")
    parser.add_argument("--list", action="store_true", help="List available fixtures.")
    parser.add_argument("--fixture", type=str, default=None, help="Run a single fixture by name.")
    parser.add_argument("--prompt-only", action="store_true", help="Print the prompt and exit.")
    parser.add_argument("--response-file", type=str, default=None, help="Path to agent response text file.")
    parser.add_argument("--response-text", type=str, default=None, help="Raw agent response text (inline).")
    args = parser.parse_args()

    fixtures = discover_fixtures()
    if not fixtures:
        print(f"No fixtures found in {FIXTURE_ROOT}")
        return 1

    if args.list:
        for f in fixtures:
            print(f.name)
        return 0

    if args.fixture:
        fixtures = [p for p in fixtures if p.name == args.fixture]
        if not fixtures:
            print(f"Fixture '{args.fixture}' not found.")
            return 1

    if args.prompt_only:
        for fixture_dir in fixtures:
            print("=" * 70)
            print(f"Fixture: {fixture_dir.name}")
            print("=" * 70)
            print(build_agent_prompt(fixture_dir))
        return 0

    response_text = ""
    if args.response_file:
        path = Path(args.response_file)
        if not path.exists():
            print(f"Response file not found: {path}")
            return 1
        response_text = path.read_text(encoding="utf-8")
    elif args.response_text:
        response_text = args.response_text

    results: list[AgentPipelineResult] = []
    for fixture_dir in fixtures:
        result = run_agent_pipeline(fixture_dir, response_text=response_text)
        results.append(result)

    print_pipeline_report(results)
    return 0 if all(r.after_pass for r in results) else 1


if __name__ == "__main__":
    sys.exit(main())
