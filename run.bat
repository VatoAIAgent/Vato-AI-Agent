@echo off
setlocal

cd /d "%~dp0"

if exist ".venv\Scripts\python.exe" (
    set "PYTHON_EXE=.venv\Scripts\python.exe"
) else (
    set "PYTHON_EXE=python"
)

echo Vato AI Agent baslatiliyor...
echo Kullanilan Python: %PYTHON_EXE%
echo.

"%PYTHON_EXE%" main.py

if errorlevel 1 (
    echo.
    echo Uygulama baslatilamadi.
    echo Gerekirse once su komutu calistirin:
    echo     pip install -r requirements.txt
)

endlocal