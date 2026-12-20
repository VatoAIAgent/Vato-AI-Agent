@echo off
setlocal

set "PY=python"
if exist ".venv\Scripts\python.exe" set "PY=.venv\Scripts\python.exe"

echo [1/2] Running orchestration regression unit suite...
"%PY%" -m unittest tests.unit.test_orchestration_log_regressions tests.unit.test_project_structure_analyzer_settings tests.unit.test_large_workspace_fixture_script tests.unit.test_settings_controller_context_cache tests.unit.test_settings_schema_cleanup tests.unit.test_todo_marker_parser tests.unit.test_task_tracker tests.unit.ai_engine.test_intelligent_suggestion_wrapper tests.unit.test_orchestration_policy tests.unit.test_audit_logger -q
if errorlevel 1 goto :fail

echo [2/2] Running orchestration smoke signal summary...
"%PY%" tests/smoke/orchestration_log_check.py --profile website_builder_manual --tail-lines 400 --summary-only
if errorlevel 1 goto :fail
"%PY%" tests/smoke/orchestration_log_check.py --profile social_web_js_selector_block --tail-lines 400 --summary-only
if errorlevel 1 goto :fail

echo.
echo [Optional] New prompt-protocol smoke summaries (informational only):
"%PY%" tests/smoke/orchestration_log_check.py --profile anchor_engineering_stress --tail-lines 400 --summary-only
"%PY%" tests/smoke/orchestration_log_check.py --profile memory_bridge_continuation --tail-lines 400 --summary-only
"%PY%" tests/smoke/orchestration_log_check.py --profile proactive_intent_expansion --tail-lines 400 --summary-only
"%PY%" tests/smoke/orchestration_log_check.py --profile debug_hypothesis_driven --tail-lines 400 --summary-only
"%PY%" tests/smoke/orchestration_log_check.py --profile defensive_programming_edge_case --tail-lines 400 --summary-only
"%PY%" tests/smoke/orchestration_log_check.py --profile strategic_pause_budget --tail-lines 400 --summary-only

echo All regression smoke checks completed.
exit /b 0

:fail
echo Regression smoke checks failed with exit code %errorlevel%.
exit /b %errorlevel%
