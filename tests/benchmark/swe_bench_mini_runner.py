"""SWE-bench Mini Benchmark runner.

Usage:
    python tests/benchmark/swe_bench_mini_runner.py [--apply-expected]

Scans tests/fixtures/swe_bench_mini/ for fixture directories, runs each
test.py against the buggy file, optionally applies the expected patch,
and reports pass/fail.

This script is also the evaluation harness for agent runs:
- Agent is given the issue.md as a prompt.
- Agent edits the buggy file.
- This script re-runs test.py to verify the fix.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path


FIXTURE_ROOT = Path(__file__).parent.parent / "fixtures" / "swe_bench_mini"


@dataclass
class BenchmarkResult:
    fixture_id: str
    name: str
    before_pass: bool
    after_pass: bool
    patch_applied: bool
    notes: str = ""


def discover_fixtures() -> list[Path]:
    """Return sorted list of fixture directories."""
    if not FIXTURE_ROOT.exists():
        return []
    dirs = [p for p in FIXTURE_ROOT.iterdir() if p.is_dir()]
    return sorted(dirs, key=lambda p: p.name)


def run_test(fixture_dir: Path) -> tuple[bool, str]:
    """Run test.py in *fixture_dir* and return (passed, stdout+stderr)."""
    test_file = fixture_dir / "test.py"
    if not test_file.exists():
        return False, "Missing test.py"
    env = os.environ.copy()
    env["PYTHONPATH"] = str(fixture_dir)
    proc = subprocess.run(
        [sys.executable, str(test_file)],
        capture_output=True,
        text=True,
        cwd=str(fixture_dir),
        env=env,
    )
    passed = proc.returncode == 0
    output = (proc.stdout or "") + (proc.stderr or "")
    return passed, output


def apply_expected_patch(fixture_dir: Path) -> bool:
    """Apply expected_patch.diff to buggy.py using a simple unified-diff parser."""
    buggy_file = fixture_dir / "buggy.py"
    patch_file = fixture_dir / "expected_patch.diff"
    if not patch_file.exists():
        return False
    patch_text = patch_file.read_text(encoding="utf-8")
    buggy_text = buggy_file.read_text(encoding="utf-8")

    # Parse unified diff into hunks (old_block -> new_block)
    lines = patch_text.splitlines()
    old_block: list[str] = []
    new_block: list[str] = []
    for line in lines:
        if line.startswith("--- ") or line.startswith("+++ ") or line.startswith("@@"):
            continue
        if line.startswith("-"):
            old_block.append(line[1:])
        elif line.startswith("+"):
            new_block.append(line[1:])
        elif line.startswith(" "):
            old_block.append(line[1:])
            new_block.append(line[1:])

    if not old_block or not new_block:
        return False

    old_str = "\n".join(old_block)
    new_str = "\n".join(new_block)

    if old_str in buggy_text:
        result = buggy_text.replace(old_str, new_str, 1)
        if result != buggy_text:
            buggy_file.write_text(result, encoding="utf-8")
            return True

    # Fallback: line-by-line replace for exact line matches
    result_lines = buggy_text.splitlines()
    for i in range(len(result_lines) - len(old_block) + 1):
        if result_lines[i : i + len(old_block)] == old_block:
            result_lines[i : i + len(old_block)] = new_block
            buggy_file.write_text("\n".join(result_lines), encoding="utf-8")
            return True

    return False


def evaluate_fixture(fixture_dir: Path, apply_expected: bool = False) -> BenchmarkResult:
    """Evaluate a single fixture, restoring buggy.py afterward."""
    fixture_id = fixture_dir.name
    issue_file = fixture_dir / "issue.md"
    issue_title = issue_file.read_text(encoding="utf-8").splitlines()[0] if issue_file.exists() else fixture_id
    buggy_file = fixture_dir / "buggy.py"

    # Snapshot original buggy.py so we can restore after evaluation
    original_text = buggy_file.read_text(encoding="utf-8") if buggy_file.exists() else ""

    try:
        before_pass, before_out = run_test(fixture_dir)

        patch_applied = False
        if apply_expected:
            patch_applied = apply_expected_patch(fixture_dir)

        after_pass, after_out = run_test(fixture_dir)

        notes = ""
        if not before_pass and after_pass:
            notes = "Fix verified (expected patch applied)" if patch_applied else "Fix verified"
        elif before_pass and after_pass:
            notes = "Test already passed before fix (check fixture)"
        elif not before_pass and not after_pass:
            notes = "Still failing after fix"
        elif before_pass and not after_pass:
            notes = "Regression introduced"

        return BenchmarkResult(
            fixture_id=fixture_id,
            name=issue_title,
            before_pass=before_pass,
            after_pass=after_pass,
            patch_applied=patch_applied,
            notes=notes,
        )
    finally:
        # Always restore original buggy.py so fixtures stay pristine
        if original_text and buggy_file.exists():
            buggy_file.write_text(original_text, encoding="utf-8")


def print_report(results: list[BenchmarkResult]) -> None:
    """Print formatted benchmark report."""
    print("\n" + "=" * 70)
    print("SWE-bench Mini Benchmark Report")
    print("=" * 70)
    total = len(results)
    fixed = sum(1 for r in results if not r.before_pass and r.after_pass)
    already_pass = sum(1 for r in results if r.before_pass and r.after_pass)
    failed = sum(1 for r in results if not r.after_pass)

    print(f"\nTotal fixtures: {total}")
    print(f"  Fixed:        {fixed}")
    print(f"  Already pass:  {already_pass}")
    print(f"  Still failing: {failed}")
    print()

    for r in results:
        status = "PASS" if r.after_pass else "FAIL"
        icon = "✅" if r.after_pass else "❌"
        print(f"{icon} [{status}] {r.fixture_id}: {r.name}")
        if r.notes:
            print(f"   → {r.notes}")
    print("=" * 70)


def main() -> int:
    parser = argparse.ArgumentParser(description="SWE-bench Mini Benchmark Runner")
    parser.add_argument(
        "--apply-expected",
        action="store_true",
        help="Apply the expected patch before re-running tests (for validation).",
    )
    parser.add_argument(
        "--fixture",
        type=str,
        default=None,
        help="Run only a single fixture by directory name (e.g. '001_pagination_off_by_one').",
    )
    args = parser.parse_args()

    fixtures = discover_fixtures()
    if not fixtures:
        print(f"No fixtures found in {FIXTURE_ROOT}")
        return 1

    if args.fixture:
        fixtures = [p for p in fixtures if p.name == args.fixture]
        if not fixtures:
            print(f"Fixture '{args.fixture}' not found.")
            return 1

    results: list[BenchmarkResult] = []
    for fixture_dir in fixtures:
        result = evaluate_fixture(fixture_dir, apply_expected=args.apply_expected)
        results.append(result)

    print_report(results)
    return 0 if all(r.after_pass for r in results) else 1


if __name__ == "__main__":
    sys.exit(main())
