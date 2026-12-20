@echo off
setlocal

set "ROOT=%~dp0"
set "VATO_ROOT=%ROOT%"

call "%ROOT%bump_version.bat" patch
if errorlevel 1 exit /b %errorlevel%

powershell -NoProfile -ExecutionPolicy Bypass -Command "$ErrorActionPreference='Stop'; $root=$env:VATO_ROOT; $export=Join-Path $root 'export-yedek'; if (!(Test-Path $export)) { New-Item -ItemType Directory -Path $export | Out-Null }; Get-ChildItem -LiteralPath $export -Force -ErrorAction SilentlyContinue | Remove-Item -Recurse -Force -ErrorAction SilentlyContinue; $items=@('build.bat','main.py','requirements.txt','editor_settings.json','VatoAIAgent.spec','assets','core','ui','utils'); foreach($item in $items){ $src=Join-Path $root $item; if (!(Test-Path $src)) { throw ('Missing required item: ' + $item) }; Copy-Item -LiteralPath $src -Destination $export -Recurse -Force }; Push-Location $export; try { .\build.bat } finally { Pop-Location }; $exe=Join-Path $export 'dist\VatoAIAgent\VatoAIAgent.exe'; if (!(Test-Path $exe)) { throw ('EXE not found: ' + $exe) }; Get-Item $exe | Select-Object FullName,Length,LastWriteTime"
if errorlevel 1 exit /b %errorlevel%

exit /b 0

