@echo off
chcp 65001 >nul
setlocal
set "REPO_ROOT=%~dp0"
set "PYTHON=%REPO_ROOT%.venv\Scripts\python.exe"
set "PYTEST=%REPO_ROOT%.venv\Scripts\pytest.exe"

echo ==========================================
echo   Advanced Validation Test Suite
echo ==========================================
echo.

if not exist "%PYTHON%" (
    echo ERROR: Python not found at %PYTHON%
    echo Please run setup first.
    exit /b 1
)

echo [1/5] Unit: Prompt Depth Toggle Tests
echo ------------------------------------------
"%PYTEST%" "%REPO_ROOT%tests\unit\test_prompt_depth_toggle.py" -v
if errorlevel 1 (
    echo FAILED: Prompt depth toggle tests
    exit /b 1
)
echo.

echo [2/5] Unit: Intent Bundle Resolution Tests
echo ------------------------------------------
"%PYTEST%" "%REPO_ROOT%tests\unit\test_intent_bundle_resolution.py" -v
if errorlevel 1 (
    echo FAILED: Intent bundle resolution tests
    exit /b 1
)
echo.

echo [3/5] Smoke: Turkish CDATA Tests
echo ------------------------------------------
"%PYTHON%" "%REPO_ROOT%tests\smoke\turkish_cdata_smoke.py"
if errorlevel 1 (
    echo FAILED: Turkish CDATA smoke tests
    exit /b 1
)
echo.

echo [4/5] Smoke: Mode Boundary Tests
echo ------------------------------------------
"%PYTHON%" "%REPO_ROOT%tests\smoke\mode_boundary_smoke.py"
if errorlevel 1 (
    echo FAILED: Mode boundary smoke tests
    exit /b 1
)
echo.

echo [5/5] Smoke: Audit Metrics Tests
echo ------------------------------------------
"%PYTHON%" "%REPO_ROOT%tests\smoke\audit_metrics_smoke.py"
if errorlevel 1 (
    echo FAILED: Audit metrics smoke tests
    exit /b 1
)
echo.

echo ==========================================
echo   ALL ADVANCED TESTS PASSED
echo ==========================================
endlocal
