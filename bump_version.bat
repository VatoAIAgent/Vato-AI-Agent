@echo off
setlocal

set "PY=python"
if exist ".venv\Scripts\python.exe" set "PY=.venv\Scripts\python.exe"
if "%PY%"=="python" if exist "..\.venv\Scripts\python.exe" set "PY=..\.venv\Scripts\python.exe"

set "TARGET_FILE=core\update_checker.py"
if not exist "%TARGET_FILE%" (
  echo ERROR: %TARGET_FILE% not found.
  exit /b 1
)

set "MODE=%~1"
if "%MODE%"=="" set "MODE=patch"

set "SCRIPT=tools\bump_version.py"
if not exist "%SCRIPT%" (
  echo ERROR: %SCRIPT% not found.
  exit /b 1
)

"%PY%" -B "%SCRIPT%" "%MODE%"
if errorlevel 1 exit /b %errorlevel%

exit /b 0
