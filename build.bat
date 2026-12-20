@echo off
setlocal

set "PY=python"
if exist ".venv\Scripts\python.exe" set "PY=.venv\Scripts\python.exe"
if "%PY%"=="python" if exist "..\.venv\Scripts\python.exe" set "PY=..\.venv\Scripts\python.exe"

set "APP_COMPANY=Vato"
set "APP_PRODUCT=Vato AI Agent"
set "APP_DESCRIPTION=Vato AI Agent"
set "APP_INTERNAL_NAME=VatoAIAgent"
set "APP_ORIGINAL_FILENAME=VatoAIAgent.exe"
set "APP_VERSION="

for /f "tokens=2 delims==" %%V in ('findstr /r /c:"^[ ]*CURRENT_VERSION[ ]*=" core\update_checker.py') do set "APP_VERSION=%%V"
set "APP_VERSION=%APP_VERSION: =%"
set "APP_VERSION=%APP_VERSION:"=%"
if not defined APP_VERSION set "APP_VERSION=0.0.0"
if /i "%APP_VERSION%"=="0.0.0" echo WARN: APP_VERSION could not be read from core/update_checker.py. Falling back to 0.0.0

set "APP_VERSION_FILE=%TEMP%\VatoAIAgent_version_info.txt"
set "SIGN_ENABLED=0"
set "SIGNTOOL=signtool"
set "SIGN_TIMESTAMP_URL=http://timestamp.digicert.com"

echo Using APP_VERSION=%APP_VERSION%
echo Building exe with PyInstaller...

"%PY%" -c "import os; from pathlib import Path; v=os.environ.get('APP_VERSION','0.0.0'); parts=[p for p in v.split('.') if p!='']; nums=[int(p) if p.isdigit() else 0 for p in parts]; nums=(nums+[0,0,0])[:3]; fv=(nums[0],nums[1],nums[2],0); company=os.environ.get('APP_COMPANY',''); product=os.environ.get('APP_PRODUCT',''); desc=os.environ.get('APP_DESCRIPTION',product); internal=os.environ.get('APP_INTERNAL_NAME',''); orig=os.environ.get('APP_ORIGINAL_FILENAME',''); out=os.environ.get('APP_VERSION_FILE','version_info.txt'); content=f'''# UTF-8\nVSVersionInfo(\n  ffi=FixedFileInfo(\n    filevers={fv},\n    prodvers={fv},\n    mask=0x3f,\n    flags=0x0,\n    OS=0x40004,\n    fileType=0x1,\n    subtype=0x0,\n    date=(0, 0)\n    ),\n  kids=[\n    StringFileInfo(\n      [StringTable(\n        '040904B0',\n        [StringStruct('CompanyName', {company!r}),\n        StringStruct('FileDescription', {desc!r}),\n        StringStruct('FileVersion', {v!r}),\n        StringStruct('InternalName', {internal!r}),\n        StringStruct('OriginalFilename', {orig!r}),\n        StringStruct('ProductName', {product!r}),\n        StringStruct('ProductVersion', {v!r})])]),\n    VarFileInfo([VarStruct('Translation', [1033, 1200])])\n  ]\n)\n'''; Path(out).write_text(content, encoding='utf-8')"
if errorlevel 1 goto :fail

"%PY%" -m PyInstaller --noconfirm --clean --windowed --onedir --noupx --name VatoAIAgent --icon=assets/icon.ico --version-file "%APP_VERSION_FILE%" --add-data "assets/icon.ico;assets" --add-data "assets/notification2.mp3;assets" --exclude-module darkdetect._mac_detect --exclude-module watchdog.observers.fsevents main.py
if errorlevel 1 goto :fail

if /i "%SIGN_ENABLED%"=="1" (
    call :sign_tree "dist\VatoAIAgent"
)

echo Build complete! Exe is in dist folder.
exit /b 0

:fail
echo Build failed with exit code %errorlevel%.
exit /b %errorlevel%

:sign
set "FILE_TO_SIGN=%~1"
if not defined FILE_TO_SIGN exit /b 0
if not exist "%FILE_TO_SIGN%" exit /b 0

if defined SIGN_PFX (
    if defined SIGN_PFX_PASS (
        "%SIGNTOOL%" sign /f "%SIGN_PFX%" /p "%SIGN_PFX_PASS%" /fd SHA256 /tr "%SIGN_TIMESTAMP_URL%" /td SHA256 "%FILE_TO_SIGN%"
        exit /b %errorlevel%
    )
    "%SIGNTOOL%" sign /f "%SIGN_PFX%" /fd SHA256 /tr "%SIGN_TIMESTAMP_URL%" /td SHA256 "%FILE_TO_SIGN%"
    exit /b %errorlevel%
)

if defined SIGN_SUBJECT (
    "%SIGNTOOL%" sign /n "%SIGN_SUBJECT%" /fd SHA256 /tr "%SIGN_TIMESTAMP_URL%" /td SHA256 "%FILE_TO_SIGN%"
    exit /b %errorlevel%
)

exit /b 0

:sign_tree
set "SIGN_ROOT=%~1"
if not defined SIGN_ROOT exit /b 0
if not exist "%SIGN_ROOT%" exit /b 0

for /r "%SIGN_ROOT%" %%F in (*.dll) do (
    call :sign "%%~fF"
    if errorlevel 1 exit /b %errorlevel%
)
for /r "%SIGN_ROOT%" %%F in (*.exe) do (
    call :sign "%%~fF"
    if errorlevel 1 exit /b %errorlevel%
)

exit /b 0
