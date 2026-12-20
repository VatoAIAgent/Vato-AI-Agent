"""
Smoke test: Audit log analytics sanity check.
Validates that audit_analyzer can parse existing audit logs and
produce meaningful metrics without crashing.
"""

import sys
import os
import subprocess

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

AUDIT_LOG_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "audit_logs")
ANALYZER_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "tools", "audit_analyzer.py")


def test_audit_log_dir_exists():
    """audit_logs directory should exist."""
    assert os.path.isdir(AUDIT_LOG_DIR), f"audit_logs directory not found at {AUDIT_LOG_DIR}"


def test_audit_analyzer_script_exists():
    """audit_analyzer.py should exist."""
    assert os.path.isfile(ANALYZER_PATH), f"audit_analyzer.py not found at {ANALYZER_PATH}"


def test_audit_analyzer_runs_without_error():
    """audit_analyzer.py should run without raising an exception."""
    python_exe = sys.executable
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    result = subprocess.run(
        [python_exe, ANALYZER_PATH],
        capture_output=True,
        text=True,
        timeout=30,
        env=env,
    )
    assert result.returncode == 0, f"audit_analyzer failed: {result.stderr}"
    assert "Summary" in result.stdout or "Audit Analysis" in result.stdout or len(result.stdout) > 0


def test_audit_logs_have_entries():
    """At least one .jsonl file should exist with content."""
    jsonl_files = [f for f in os.listdir(AUDIT_LOG_DIR) if f.endswith(".jsonl")]
    assert len(jsonl_files) > 0, "No .jsonl files found in audit_logs"
    total_lines = 0
    for f in jsonl_files:
        path = os.path.join(AUDIT_LOG_DIR, f)
        with open(path, "r", encoding="utf-8") as fh:
            for _ in fh:
                total_lines += 1
    assert total_lines > 0, "Audit log files exist but are empty"


def test_compact_bundle_size_under_threshold():
    """Compact main_system bundle should be under 21K for performance."""
    from core.prompt_manager import PromptManager
    pm = PromptManager(load_saved_config=False)
    content = pm.build_runtime_prompt_content("main_system")
    assert content is not None
    assert len(content) < 21000, f"Bundle size {len(content)} exceeds 21K threshold"


def run_all():
    print("=== Audit Metrics Smoke Tests ===")
    test_audit_log_dir_exists()
    print("[PASS] audit_logs directory exists")
    test_audit_analyzer_script_exists()
    print("[PASS] audit_analyzer.py exists")
    test_audit_logs_have_entries()
    print("[PASS] audit logs have entries")
    test_audit_analyzer_runs_without_error()
    print("[PASS] audit_analyzer runs without error")
    test_compact_bundle_size_under_threshold()
    print("[PASS] compact bundle size under 21K threshold")
    print("=== All audit metrics smoke tests PASSED ===")


if __name__ == "__main__":
    run_all()
