@echo off
:: Run the HTML report generator
:: Edit --player to change the player name shown in the report
:: Edit --artifacts / --data to point to a different player's files

.venv\Scripts\python.exe lol_report.py ^
  --artifacts reportgen/artifacts.json ^
  --data reportgen/WhiteCustard_processed_data.json ^
  --legend legend_items.json ^
  --rune-legend legend_runes.json ^
  --out Reports/WhiteCustard.html ^
  --player "WhiteCustard"

if %errorlevel% == 0 (
  echo.
  echo Opening report...
  start "" "Reports\WhiteCustard.html"
) else (
  echo ERROR: Report generation failed.
  pause
)
