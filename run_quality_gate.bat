@echo off
setlocal

set "PY=python"
if exist ".venv\Scripts\python.exe" set "PY=.venv\Scripts\python.exe"
set "RUFF=ruff"
if exist ".venv\Scripts\ruff.exe" set "RUFF=.venv\Scripts\ruff.exe"

echo [1/8] Phase 1 critical lint: F821,F811
"%RUFF%" check core ui main.py --select F821,F811
if errorlevel 1 goto :fail

echo [2/8] Phase 2 safe cleanup lint: F401,F541,F841
"%RUFF%" check core ui main.py --select F401,F541,F841
if errorlevel 1 goto :fail

echo [3/8] Bug-risk lint: B904,B023,B008,B007
"%RUFF%" check core ui main.py --select B904,B023,B008,B007
if errorlevel 1 goto :fail

echo [3.5/8] Fast-fail critical security & auth tests
"%PY%" -m unittest tests.unit.test_authorize_tool_calls tests.unit.test_content_security -q
if errorlevel 1 goto :fail

echo [4/8] Regression unit matrix
"%PY%" -m unittest tests.unit.test_orchestration_log_regressions tests.unit.test_project_structure_analyzer_settings tests.unit.test_large_workspace_fixture_script tests.unit.test_settings_controller_context_cache tests.unit.test_settings_schema_cleanup tests.unit.test_todo_marker_parser tests.unit.test_todo_persistence tests.unit.test_completion_turn_state tests.unit.test_task_tracker tests.unit.test_continuation_utils tests.unit.test_orchestration_flow tests.unit.ai_engine.test_intelligent_suggestion_wrapper tests.unit.test_turn_file_backup tests.unit.test_state_machine tests.unit.test_i18n_task_detection tests.unit.test_authorize_tool_calls tests.unit.test_content_security -q
if errorlevel 1 goto :fail

echo [5/8] Smoke signal summary
"%PY%" tests/smoke/orchestration_log_check.py --profile website_builder_manual --tail-lines 400 --summary-only
if errorlevel 1 goto :fail

echo [6/9] Type-check runtime source
"%PY%" -m pyright main.py core ui utils
if errorlevel 1 goto :fail

echo [7/9] Type-check tests ^(informational^)
"%PY%" -m pyright tests
if errorlevel 1 (
    echo Test typing check reported issues. Runtime source gate passed, so continuing.
)

echo [8/9] Performance mode benchmark report
if exist "tools\mode_switch_benchmark.py" (
    "%PY%" tools/mode_switch_benchmark.py --scenario builder --write-report
    if errorlevel 1 goto :fail
) else (
    echo tools\mode_switch_benchmark.py not found; skipping benchmark phase.
)

echo [8.5/9] Audit analytics (informational)
if exist "tools\audit_analyzer.py" (
    "%PY%" tools/audit_analyzer.py --days 7 > logs\audit_report.md 2>nul
    if exist "logs\audit_report.md" (
        echo Audit report written to logs\audit_report.md
    )
) else (
    echo tools\audit_analyzer.py not found; skipping audit phase.
)

echo [9/9] Completed quality gate.
exit /b 0

:fail
echo Quality gate failed with exit code %errorlevel%.
exit /b %errorlevel%
