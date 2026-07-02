@echo off
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
  py -3 -m venv .venv
  if errorlevel 1 goto :fail
)

call ".venv\Scripts\python.exe" -m pip install --upgrade pip setuptools wheel
if errorlevel 1 goto :fail

call ".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto :fail

call ".venv\Scripts\python.exe" update_legends.py
if errorlevel 1 goto :fail

REM Change input filename to whatever *_processed.json you drop at root
call ".venv\Scripts\python.exe" analyze.py --input "WhiteCustard_processed_data.json" --output "artifacts.json"
if errorlevel 1 goto :fail

call ".venv\Scripts\python.exe" reportgen\render.py --input "..\artifacts.json" --output "..\report.pdf"
if errorlevel 1 goto :fail

echo.
echo ✅ Done. report.pdf created at the root.
pause
exit /b 0

:fail
echo.
echo ❌ Failed with errorlevel %errorlevel%.
pause
exit /b %errorlevel%
