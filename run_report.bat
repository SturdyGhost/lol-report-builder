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

REM Auto-pick the first *_processed_data.json in this folder
set "INPUT_FILE="
for %%F in ("*_processed_data.json") do (
  set "INPUT_FILE=%%~nxF"
  goto :got_input
)

echo.
echo ❌ No input found. Please place a file ending with _processed_data.json in this folder.
pause
exit /b 1

:got_input
echo Using input: %INPUT_FILE%

call ".venv\Scripts\python.exe" reportgen\analyze.py --input "%INPUT_FILE%" --output "artifacts.json"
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
